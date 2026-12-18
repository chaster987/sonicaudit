"""End-to-end tests for modular AuditService, single-file spectrum inspect, and local UI server."""

from __future__ import annotations

import json
import math
import struct
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from mutagen.id3 import TALB, TIT2, TPE1, TXXX
from mutagen.wave import WAVE

from sonicaudit.server import create_server
from sonicaudit.service import inspect_audio_file


def _write_test_wav(
	path: Path,
	freqs: list[float] | None = None,
	*,
	sample_rate: int = 44100,
	duration: float = 0.2,
	tagged: bool = False,
) -> Path:
	n = int(sample_rate * duration)
	raw = bytearray()
	if freqs:
		two_pi = 2.0 * math.pi / sample_rate
		for i in range(n):
			val = sum(0.08 * math.sin(two_pi * f * i) for f in freqs)
			raw.extend(struct.pack("<h", max(-32768, min(32767, round(val * 32767.0)))))
	else:
		raw.extend(bytes(n * 2))
	fmt = b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, sample_rate, sample_rate * 2, 2, 16)
	body = b"WAVE" + fmt + b"data" + struct.pack("<I", len(raw)) + bytes(raw)
	path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
	if tagged:
		wav = WAVE(path)
		wav.add_tags()
		assert wav.tags is not None
		wav.tags.add(TIT2(encoding=3, text=["Track"]))
		wav.tags.add(TPE1(encoding=3, text=["Artist"]))
		wav.tags.add(TALB(encoding=3, text=["Alb"]))
		wav.tags.add(TXXX(encoding=3, desc="REPLAYGAIN_TRACK_GAIN", text=["-6.0 dB"]))
		wav.save()
	return path


def _http_json(
	url: str,
	*,
	method: str = "GET",
	payload: dict | None = None,
	token: str | None = None,
) -> tuple[int, dict]:
	data = json.dumps(payload).encode("utf-8") if payload is not None else None
	headers = {}
	if data is not None:
		headers["Content-Type"] = "application/json"
	if token is not None:
		headers["X-SonicAudit-Token"] = token
	req = urllib.request.Request(url, data=data, headers=headers, method=method)
	try:
		with urllib.request.urlopen(req, timeout=10) as resp:
			return resp.status, json.loads(resp.read().decode("utf-8"))
	except urllib.error.HTTPError as exc:
		return exc.code, json.loads(exc.read().decode("utf-8"))


def test_inspect_audio_file_returns_spectrum_and_drm(tmp_path: Path) -> None:
	fake_wav = _write_test_wav(
		tmp_path / "cutoff.wav", [1500, 6000, 14000, 14800], sample_rate=44100, duration=4.0
	)
	info = inspect_audio_file(fake_wav, include_spectrum=True)
	assert info["detected_format"] == "WAV"
	assert info["extension_ok"] is True
	assert info["forensics"] is not None
	assert info["forensics"]["is_lossy_transcode"] is True
	assert len(info["forensics"]["spectrum_points"]) >= 50

	qmc = tmp_path / "enc.mflac0.flac"
	qmc.write_bytes(b"\xaa" * 64 + b"2,002uRlkA0MRWGW" + (26).to_bytes(4, "big") + b"STag")
	qmc_info = inspect_audio_file(qmc)
	assert qmc_info["non_audio"] is not None
	assert qmc_info["non_audio"]["kind"] == "DRM_QMC"


def test_ui_http_server_end_to_end_and_csrf_protection(tmp_path: Path) -> None:
	# Prepare sample library with 1 misnamed WAV (.flac) and 1 GB18030 CUE
	misnamed = tmp_path / "song.flac"
	_write_test_wav(misnamed, tagged=True)
	cue = tmp_path / "disc.cue"
	cue.write_bytes('TITLE "测试专辑"\nFILE "song.wav" WAVE\n'.encode("gb18030"))
	(tmp_path / "cover.jpg").write_bytes(b"\xff\xd8\xff\xd9")

	srv = create_server(host="127.0.0.1", port=0)
	port = srv.server_address[1]
	base = f"http://127.0.0.1:{port}"
	token = srv.csrf_token
	thread = threading.Thread(target=srv.serve_forever, daemon=True)
	thread.start()

	try:
		# 1. Static frontend assets & injected token
		with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
			html = resp.read().decode("utf-8")
			assert resp.status == 200
			assert token in html
			assert "__SONICAUDIT_TOKEN__" not in html
		with urllib.request.urlopen(f"{base}/styles.css", timeout=5) as resp:
			assert resp.status == 200
		with urllib.request.urlopen(f"{base}/app.js", timeout=5) as resp:
			assert resp.status == 200

		# 2. Health endpoint
		st, health = _http_json(f"{base}/api/health")
		assert st == 200 and "version" in health

		# 3. POST without CSRF token must be rejected with 403
		st_bad, _ = _http_json(
			f"{base}/api/scans", method="POST", payload={"directory": str(tmp_path)}
		)
		assert st_bad == 403

		# 4. Start scan with valid token and poll until completed
		st_start, job = _http_json(
			f"{base}/api/scans",
			method="POST",
			payload={"directory": str(tmp_path), "workers": 2},
			token=token,
		)
		assert st_start == 202
		job_id = job["job_id"]

		for _ in range(50):
			st_poll, state = _http_json(f"{base}/api/scans/{job_id}")
			assert st_poll == 200
			if state["status"] != "running":
				break
			time.sleep(0.05)
		assert state["status"] == "completed"
		assert state["summary"]["fixable"] == 2
		assert "health_score" in state

		# 5. Preview fixes (includes decoded CUE lines)
		st_prev, prev = _http_json(f"{base}/api/scans/{job_id}/fixes")
		assert st_prev == 200 and len(prev["fixes"]) == 2
		cue_prev = next(f for f in prev["fixes"] if f["code"] == "W302")
		assert any("测试专辑" in line for line in cue_prev["preview_lines"])

		# 6. Apply fixes + verify double-apply returns 409
		st_app, app_res = _http_json(
			f"{base}/api/scans/{job_id}/fixes/apply", method="POST", payload={}, token=token
		)
		assert st_app == 200
		assert {r["status"] for r in app_res["results"]} == {"applied"}
		assert (tmp_path / "song.wav").exists()
		assert "测试专辑" in cue.read_text(encoding="utf-8")

		st_dup, _ = _http_json(
			f"{base}/api/scans/{job_id}/fixes/apply", method="POST", payload={}, token=token
		)
		assert st_dup == 409

		# 7. Export HTML & JSON
		html_url = f"{base}/api/scans/{job_id}/export?format=html"
		with urllib.request.urlopen(html_url, timeout=5) as r:
			assert r.status == 200 and b"sonicaudit Library Report" in r.read()
		json_url = f"{base}/api/scans/{job_id}/export?format=json"
		with urllib.request.urlopen(json_url, timeout=5) as r:
			exported = json.loads(r.read().decode("utf-8"))
			assert r.status == 200 and exported["audio_files_scanned"] == 1

		# 8. Single-file forensic inspect API
		st_insp, insp = _http_json(
			f"{base}/api/inspect",
			method="POST",
			payload={"path": str(tmp_path / "song.wav")},
			token=token,
		)
		assert st_insp == 200 and insp["detected_format"] == "WAV"
	finally:
		srv.shutdown()
		srv.server_close()


def test_server_security_validation_and_cancelled_job_fix_guard(tmp_path: Path) -> None:
	srv = create_server(host="127.0.0.1", port=0)
	port = srv.server_address[1]
	base = f"http://127.0.0.1:{port}"
	token = srv.csrf_token
	thread = threading.Thread(target=srv.serve_forever, daemon=True)
	thread.start()

	try:
		# 1. DNS rebinding / invalid Host header must be rejected with 403
		bad_host_req = urllib.request.Request(
			f"{base}/api/health", headers={"Host": f"evil.example:{port}"}
		)
		try:
			urllib.request.urlopen(bad_host_req, timeout=5)
			raise AssertionError("Expected 403 for invalid Host")
		except urllib.error.HTTPError as exc:
			assert exc.code == 403

		# 2. Cross-origin POST must be rejected with 403 even with token
		bad_origin_req = urllib.request.Request(
			f"{base}/api/scans",
			data=json.dumps({"directory": str(tmp_path)}).encode("utf-8"),
			headers={
				"Content-Type": "application/json",
				"X-SonicAudit-Token": token,
				"Origin": "http://evil.example",
			},
			method="POST",
		)
		try:
			urllib.request.urlopen(bad_origin_req, timeout=5)
			raise AssertionError("Expected 403 for invalid Origin")
		except urllib.error.HTTPError as exc:
			assert exc.code == 403

		# 3. Invalid JSON field types return 400 cleanly (never crash)
		st1, _ = _http_json(
			f"{base}/api/scans",
			method="POST",
			payload={"directory": None},
			token=token,
		)
		assert st1 == 400
		st2, _ = _http_json(
			f"{base}/api/scans",
			method="POST",
			payload={"directory": str(tmp_path), "workers": "abc"},
			token=token,
		)
		assert st2 == 400
		st3, _ = _http_json(
			f"{base}/api/scans",
			method="POST",
			payload={"directory": str(tmp_path), "max_art_kb": True},
			token=token,
		)
		assert st3 == 400

		# 4. Invalid export format returns 400
		st_s, job = _http_json(
			f"{base}/api/scans",
			method="POST",
			payload={"directory": str(tmp_path)},
			token=token,
		)
		assert st_s == 202
		jid = job["job_id"]
		for _ in range(30):
			_, s = _http_json(f"{base}/api/scans/{jid}")
			if s["status"] != "running":
				break
			time.sleep(0.05)
		st_fmt, _ = _http_json(f"{base}/api/scans/{jid}/export?format=exe")
		assert st_fmt == 400

		# 5. Cancelled job rejects preview_fixes and apply_job_fixes with 409
		srv.service._jobs[jid].status = "cancelled"
		st_c1, _ = _http_json(f"{base}/api/scans/{jid}/fixes")
		assert st_c1 == 409
		st_c2, _ = _http_json(
			f"{base}/api/scans/{jid}/fixes/apply", method="POST", payload={}, token=token
		)
		assert st_c2 == 409
	finally:
		srv.shutdown()
		srv.server_close()


def test_archive_and_quarantine_api_guards(tmp_path: Path) -> None:
	with create_server(port=0) as srv:
		base = f"http://127.0.0.1:{srv.server_address[1]}/api"
		token = srv.csrf_token
		threading.Thread(target=srv.serve_forever, daemon=True).start()
		try:
			for path in ("history", "quarantine"):
				assert _http_json(f"{base}/{path}")[0] == 403
				assert _http_json(f"{base}/{path}", token=token) == (200, [])
			assert _http_json(f"{base}/history/unknown", token=token)[0] == 404
			url = f"{base}/quarantine"
			body = {"job_id": "unknown", "group": 0, "item": 0}
			assert _http_json(url, method="POST", token=token, payload=body)[0] == 400
			body["confirm"] = True
			assert _http_json(url, method="POST", payload=body)[0] == 403
			assert _http_json(url, method="POST", token=token, payload=body)[0] == 409
			bad = {"directory": str(tmp_path), "duplicates": "invalid"}
			assert _http_json(f"{base}/scans", method="POST", token=token, payload=bad)[0] == 400
		finally:
			srv.shutdown()
