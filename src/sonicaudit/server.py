"""Localhost-only HTTP server and REST API powering the `sonicaudit ui` desktop web app."""

from __future__ import annotations

import hmac
import html
import json
import secrets
import socket
import sqlite3
import sys
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from sonicaudit import library, quarantine
from sonicaudit.checks import AuditOptions
from sonicaudit.service import AuditService, inspect_audio_file, pick_native_path

_WEB_DIR = Path(__file__).resolve().parent / "web"
_MAX_BODY_BYTES = 1_048_576  # 1 MB
_CSP_HEADER = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"


def _parse_int_field(body: dict[str, Any], key: str, default: int, lo: int, hi: int) -> int:
	val = body.get(key, default)
	if isinstance(val, bool) or not isinstance(val, int):
		raise ValueError(f"Field '{key}' must be an integer")
	return max(lo, min(hi, val))


class SonicAuditHTTPServer(ThreadingHTTPServer):
	"""ThreadingHTTPServer carrying an AuditService instance and per-session CSRF token."""

	daemon_threads = True
	allow_reuse_address = sys.platform != "win32"

	def __init__(
		self,
		server_address: tuple[str, int],
		service: AuditService | None = None,
		token: str | None = None,
	) -> None:
		self.service = service or AuditService()
		self.csrf_token = token or secrets.token_urlsafe(24)
		super().__init__(server_address, _SonicAuditHandler)

	def server_bind(self) -> None:
		if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
			self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
		super().server_bind()

	def allowed_hosts(self) -> frozenset[str]:
		host, port = self.server_address[:2]
		bases = {"127.0.0.1", "localhost", "[::1]", str(host)}
		hosts = {f"{b}:{port}" for b in bases}
		if port == 80:
			hosts.update(bases)
		return frozenset(h.lower() for h in hosts)


class _SonicAuditHandler(BaseHTTPRequestHandler):
	server: SonicAuditHTTPServer

	def setup(self) -> None:
		super().setup()
		self.request.settimeout(15.0)

	def log_message(self, format: str, *args: Any) -> None:
		# Keep terminal clean unless explicitly debugging
		return

	def _send_bytes(
		self,
		status: int,
		content_type: str,
		body: bytes,
		*,
		extra_headers: dict[str, str] | None = None,
	) -> None:
		self.send_response(status)
		self.send_header("Content-Type", content_type)
		self.send_header("Content-Length", str(len(body)))
		self.send_header("Cache-Control", "no-store")
		self.send_header("X-Content-Type-Options", "nosniff")
		self.send_header("X-Frame-Options", "DENY")
		self.send_header("Content-Security-Policy", _CSP_HEADER)
		if extra_headers:
			for k, v in extra_headers.items():
				self.send_header(k, v)
		self.end_headers()
		self.wfile.write(body)

	def _send_json(self, status: int, data: Any) -> None:
		raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
		self._send_bytes(status, "application/json; charset=utf-8", raw)

	def _read_json_body(self) -> dict[str, Any]:
		if self.headers.get("Transfer-Encoding"):
			raise ValueError("Transfer-Encoding is not supported")
		length_hdr = self.headers.get("Content-Length", "0")
		try:
			length = int(length_hdr)
		except ValueError as exc:
			raise ValueError("Invalid Content-Length") from exc
		if length < 0 or length > _MAX_BODY_BYTES:
			raise ValueError("Request body too large")
		if length == 0:
			return {}
		raw = self.rfile.read(length)
		parsed = json.loads(raw.decode("utf-8"))
		if not isinstance(parsed, dict):
			raise ValueError("JSON body must be an object")
		return parsed

	def _validate_host(self) -> bool:
		host_hdr = (self.headers.get("Host") or "").strip().lower()
		if not host_hdr or host_hdr not in self.server.allowed_hosts():
			self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid Host header"})
			return False
		return True

	def _require_csrf(self) -> bool:
		origin = (self.headers.get("Origin") or "").strip().lower()
		if origin:
			allowed_origins = {f"http://{h}" for h in self.server.allowed_hosts()}
			if origin not in allowed_origins:
				self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid Origin header"})
				return False
		supplied = self.headers.get("X-SonicAudit-Token", "")
		if not supplied or not hmac.compare_digest(supplied, self.server.csrf_token):
			self._send_json(HTTPStatus.FORBIDDEN, {"error": "Invalid or missing session token"})
			return False
		return True

	def _serve_index(self) -> None:
		index_path = _WEB_DIR / "index.html"
		if not index_path.is_file():
			self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "UI assets missing"})
			return
		html_text = index_path.read_text(encoding="utf-8")
		escaped_tok = html.escape(self.server.csrf_token, quote=True)
		html_text = html_text.replace("__SONICAUDIT_TOKEN__", escaped_tok)
		self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", html_text.encode("utf-8"))

	def _serve_asset(self, filename: str, content_type: str) -> None:
		asset = _WEB_DIR / filename
		if not asset.is_file():
			self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Asset not found: {filename}"})
			return
		self._send_bytes(HTTPStatus.OK, content_type, asset.read_bytes())

	def do_GET(self) -> None:
		if not self._validate_host():
			return
		parsed = urlparse(self.path)
		path = parsed.path

		if path in ("/", "/index.html"):
			self._serve_index()
			return
		if path == "/icon.svg":
			self._serve_asset("icon.svg", "image/svg+xml")
			return
		if path == "/styles.css":
			self._serve_asset("styles.css", "text/css; charset=utf-8")
			return
		if path == "/library.js":
			self._serve_asset("library.js", "application/javascript; charset=utf-8")
			return
		if path == "/app.js":
			self._serve_asset("app.js", "application/javascript; charset=utf-8")
			return
		if path == "/api/health":
			self._send_json(HTTPStatus.OK, self.server.service.health())
			return

		parts = [p for p in path.split("/") if p]
		if path == "/api/quarantine" or (parts[:2] == ["api", "history"] and len(parts) in (2, 3)):
			if not self._require_csrf():
				return
			db = self.server.service.database
			try:
				if path == "/api/quarantine":
					data = quarantine.entries(db)
				elif len(parts) == 2:
					data = library.history(db)
				else:
					data = library.snapshot(db, parts[2])
			except (OSError, sqlite3.Error) as exc:
				self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(exc)})
				return
			if data is None:
				self._send_json(HTTPStatus.NOT_FOUND, {"error": "Unknown scan"})
			else:
				self._send_json(HTTPStatus.OK, data)
			return

		if len(parts) == 3 and parts[0] == "api" and parts[1] == "scans":
			snap = self.server.service.get_job_snapshot(parts[2])
			if snap is None:
				self._send_json(HTTPStatus.NOT_FOUND, {"error": "Scan job not found"})
				return
			self._send_json(HTTPStatus.OK, snap)
			return

		if len(parts) == 4 and parts[0] == "api" and parts[1] == "scans" and parts[3] == "fixes":
			try:
				previews = self.server.service.preview_fixes(parts[2])
			except KeyError as exc:
				self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
				return
			except RuntimeError as exc:
				self._send_json(HTTPStatus.CONFLICT, {"error": str(exc)})
				return
			self._send_json(HTTPStatus.OK, {"fixes": previews})
			return

		if len(parts) == 4 and parts[0] == "api" and parts[1] == "scans" and parts[3] == "export":
			qs = parse_qs(parsed.query)
			fmt = (qs.get("format", ["html"])[0] or "html").lower()
			try:
				ctype, fname, body = self.server.service.export_report(parts[2], fmt)
			except ValueError as exc:
				self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
				return
			except KeyError as exc:
				self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
				return
			self._send_bytes(
				HTTPStatus.OK,
				ctype,
				body,
				extra_headers={"Content-Disposition": f'attachment; filename="{fname}"'},
			)
			return

		self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

	def do_POST(self) -> None:
		if not self._validate_host() or not self._require_csrf():
			return

		parsed = urlparse(self.path)
		path = parsed.path
		parts = [p for p in path.split("/") if p]

		try:
			body = self._read_json_body()
		except (ValueError, json.JSONDecodeError) as exc:
			self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
			return

		if path in ("/api/quarantine", "/api/quarantine/restore"):
			if body.get("confirm") is not True:
				self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Confirmation required"})
				return
			try:
				if path.endswith("/restore"):
					self.server.service.restore(str(body.get("id", "")))
				else:
					group, item = body.get("group"), body.get("item")
					if not all(type(n) is int and n >= 0 for n in (group, item)):
						raise ValueError("Invalid group or track")
					self.server.service.isolate(str(body.get("job_id", "")), group, item)
			except (ValueError, OSError, sqlite3.Error) as exc:
				self._send_json(HTTPStatus.CONFLICT, {"error": str(exc)})
				return
			self._send_json(HTTPStatus.OK, {"ok": True})
			return

		if path == "/api/pick-folder":
			chosen = pick_native_path(mode="folder")
			self._send_json(HTTPStatus.OK, {"path": chosen})
			return

		if path == "/api/pick-file":
			chosen = pick_native_path(mode="file")
			self._send_json(HTTPStatus.OK, {"path": chosen})
			return

		if path == "/api/scans":
			raw_dir = body.get("directory")
			if not isinstance(raw_dir, str) or not raw_dir.strip():
				self._send_json(
					HTTPStatus.BAD_REQUEST, {"error": "directory must be a non-empty string"}
				)
				return
			try:
				max_art_kb = _parse_int_field(body, "max_art_kb", 2048, 1, 1_048_576)
				workers = _parse_int_field(body, "workers", 0, 0, 32)
			except ValueError as exc:
				self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
				return
			mode = body.get("duplicates", "off")
			if mode not in ("off", "exact", "audio"):
				self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Invalid duplicate mode"})
				return
			opts = AuditOptions(
				duplicates=mode,
				refresh=body.get("refresh") is True,
				max_art_kb=max_art_kb,
				check_replaygain=bool(body.get("check_replaygain", True)),
				check_artwork=bool(body.get("check_artwork", True)),
				check_cue=bool(body.get("check_cue", True)),
				spectral=bool(body.get("spectral", False)),
				verify_md5=bool(body.get("verify_md5", False)),
				workers=workers,
			)
			try:
				job = self.server.service.start_scan(raw_dir.strip(), opts)
			except (FileNotFoundError, ValueError, OSError) as exc:
				self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
				return
			except RuntimeError as exc:
				self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": str(exc)})
				return
			snap = self.server.service.get_job_snapshot(job.job_id, include_findings=False)
			self._send_json(HTTPStatus.ACCEPTED, snap)
			return

		if path == "/api/inspect":
			raw_path = body.get("path")
			if not isinstance(raw_path, str) or not raw_path.strip():
				self._send_json(
					HTTPStatus.BAD_REQUEST, {"error": "path must be a non-empty string"}
				)
				return
			try:
				data = inspect_audio_file(raw_path.strip(), include_spectrum=True)
			except (FileNotFoundError, ValueError, OSError) as exc:
				self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
				return
			except Exception as exc:
				self._send_json(
					HTTPStatus.INTERNAL_SERVER_ERROR,
					{"error": f"{type(exc).__name__}: {exc}"},
				)
				return
			self._send_json(HTTPStatus.OK, data)
			return

		if len(parts) == 4 and parts[0] == "api" and parts[1] == "scans" and parts[3] == "cancel":
			cancelled = self.server.service.cancel_job(parts[2])
			self._send_json(HTTPStatus.OK, {"cancelled": cancelled})
			return

		if (
			len(parts) == 5
			and parts[0] == "api"
			and parts[1] == "scans"
			and parts[3] == "fixes"
			and parts[4] == "apply"
		):
			try:
				results = self.server.service.apply_job_fixes(parts[2])
			except KeyError as exc:
				self._send_json(HTTPStatus.NOT_FOUND, {"error": str(exc)})
				return
			except RuntimeError as exc:
				self._send_json(HTTPStatus.CONFLICT, {"error": str(exc)})
				return
			self._send_json(HTTPStatus.OK, {"results": results})
			return

		self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})


def create_server(host: str = "127.0.0.1", port: int = 8765) -> SonicAuditHTTPServer:
	"""Create and bind a SonicAuditHTTPServer (pass port=0 for an ephemeral free port)."""
	return SonicAuditHTTPServer((host, port))


def run_ui_server(
	*,
	host: str = "127.0.0.1",
	port: int = 8765,
	open_browser: bool = True,
) -> int:
	"""Start the local web UI server and block until Ctrl+C."""
	try:
		srv = create_server(host=host, port=port)
	except OSError:
		if port != 0:
			srv = create_server(host=host, port=0)
		else:
			raise
	actual_port = srv.server_address[1]
	url = f"http://{host}:{actual_port}/"
	print(f"sonicaudit UI running at {url}  (press Ctrl+C to stop)", flush=True)
	if open_browser:
		webbrowser.open(url)
	try:
		srv.serve_forever()
	except KeyboardInterrupt:
		print("\nStopping sonicaudit UI...", flush=True)
	finally:
		srv.server_close()
	return 0
