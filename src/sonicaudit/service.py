"""Modular application service layer for sonicaudit GUI/API and batch job management."""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from sonicaudit import __version__
from sonicaudit.checks import (
	AuditOptions,
	AuditReport,
	_embedded_art_sizes,
	_extract_tags,
	audit_directory,
)
from sonicaudit.fixer import apply_fixes
from sonicaudit.forensics import (
	LOSSLESS_FORMATS,
	analyze_audio_forensics,
	has_ffmpeg,
	has_flac_cli,
)
from sonicaudit.magic import (
	detect_audio_format,
	detect_non_audio_or_drm,
	format_matches_extension,
	open_mutagen_file,
	parse_wav_pcm_info,
	read_flac_streaminfo,
)
from sonicaudit.report import compute_health_score, render_html_report

_MAX_JOBS_KEPT = 12
_MAX_RUNNING_JOBS = 2
_PICKER_LOCK = threading.Lock()


@dataclass
class ScanJob:
	"""In-memory state for an asynchronous library audit job."""

	job_id: str
	directory: str
	options: AuditOptions
	status: str = "running"  # running | completed | cancelled | failed
	done: int = 0
	total: int = 0
	started_at: float = field(default_factory=time.time)
	finished_at: float | None = None
	report: AuditReport | None = None
	error: str = ""
	fixes_applied: bool = False
	previewed: frozenset[tuple[str, str]] | None = None
	cancel_event: threading.Event = field(default_factory=threading.Event)

	def to_dict(self, *, include_findings: bool = True) -> dict[str, Any]:
		now = self.finished_at if self.finished_at is not None else time.time()
		payload: dict[str, Any] = {
			"job_id": self.job_id,
			"directory": self.directory,
			"status": self.status,
			"done": self.done,
			"total": self.total,
			"elapsed_sec": round(max(0.0, now - self.started_at), 2),
			"error": self.error,
			"fixes_applied": self.fixes_applied,
			"options": {
				"spectral": self.options.spectral,
				"verify_md5": self.options.verify_md5,
				"check_replaygain": self.options.check_replaygain,
				"check_artwork": self.options.check_artwork,
				"check_cue": self.options.check_cue,
				"max_art_kb": self.options.max_art_kb,
				"workers": self.options.workers,
			},
		}
		if self.report is not None:
			rep = self.report
			code_counts = Counter(f.code for f in rep.findings)
			fixable_count = sum(1 for f in rep.findings if f.fix_action)
			payload["health_score"] = compute_health_score(rep)
			payload["audio_files_scanned"] = rep.audio_files_scanned
			payload["cue_files_scanned"] = rep.cue_files_scanned
			payload["summary"] = {
				"errors": rep.error_count,
				"warnings": rep.warning_count,
				"info": rep.info_count,
				"total": len(rep.findings),
				"fixable": fixable_count,
			}
			payload["code_counts"] = dict(code_counts.most_common())
			if include_findings:
				root = Path(rep.root)
				items = []
				for f in rep.findings:
					d = f.to_dict()
					try:
						d["rel_path"] = str(Path(f.path).relative_to(root))
					except ValueError:
						d["rel_path"] = f.path
					items.append(d)
				payload["findings"] = items
		return payload


def inspect_audio_file(filepath: str | Path, *, include_spectrum: bool = True) -> dict[str, Any]:
	"""Run deep single-file inspection: headers, DRM, metadata, and FFT spectrum curve."""
	path = Path(filepath).expanduser()
	if not path.is_file():
		raise FileNotFoundError(f"File not found: {path}")

	size_bytes = path.stat().st_size
	ext = path.suffix.lstrip(".").lower()
	detected = detect_audio_format(path)
	non_audio = detect_non_audio_or_drm(path) if detected is None else None
	ext_ok = bool(detected and format_matches_extension(detected, ext))

	result: dict[str, Any] = {
		"path": str(path.resolve()),
		"name": path.name,
		"size_bytes": size_bytes,
		"extension": ext,
		"detected_format": detected,
		"extension_ok": ext_ok,
		"non_audio": {"kind": non_audio[0], "description": non_audio[1]} if non_audio else None,
		"wav_fallback_warning": "",
		"parse_error": "",
		"audio_info": {},
		"tags": {},
		"embedded_art_kb": 0,
		"forensics": None,
		"analysis_status": "not_applicable",
	}
	if size_bytes == 0 or non_audio is not None:
		return result

	sample_rate = 0
	channels = 0
	bits_per_sample = 0
	duration = 0.0
	codec = ""

	try:
		audio = open_mutagen_file(path, detected)
	except Exception as exc:
		if detected == "WAV":
			wav_info = parse_wav_pcm_info(path)
			if wav_info is not None:
				sample_rate = wav_info.sample_rate
				channels = wav_info.channels
				bits_per_sample = wav_info.bits_per_sample
				duration = wav_info.duration
				result["wav_fallback_warning"] = f"{type(exc).__name__}: {exc}"
				result["audio_info"] = {
					"sample_rate": sample_rate,
					"channels": channels,
					"bits_per_sample": bits_per_sample,
					"duration": round(duration, 2),
					"bitrate": 0,
					"codec": "pcm",
				}
				audio = None
			else:
				result["parse_error"] = f"{type(exc).__name__}: {exc}"
				return result
		else:
			result["parse_error"] = f"{type(exc).__name__}: {exc}"
			return result

	if audio is not None:
		info = getattr(audio, "info", None)
		sample_rate = int(getattr(info, "sample_rate", 0) or 0)
		channels = int(getattr(info, "channels", 0) or 0)
		bits_per_sample = int(getattr(info, "bits_per_sample", 0) or 0)
		duration = float(getattr(info, "length", 0.0) or 0.0)
		bitrate = int(getattr(info, "bitrate", 0) or 0)
		codec = str(getattr(info, "codec", "") or "").lower()
		result["audio_info"] = {
			"sample_rate": sample_rate,
			"channels": channels,
			"bits_per_sample": bits_per_sample,
			"duration": round(duration, 2),
			"bitrate": bitrate,
			"codec": codec,
		}
		result["tags"] = _extract_tags(audio)
		art_sizes = _embedded_art_sizes(audio)
		if art_sizes:
			result["embedded_art_kb"] = (max(art_sizes) + 1023) // 1024

	if detected == "FLAC":
		sinfo = read_flac_streaminfo(path)
		if sinfo is not None:
			result["audio_info"]["flac_md5"] = sinfo[4].hex()

	fmt_for_forensics = (
		"ALAC" if (detected == "M4A" and codec.startswith("alac")) else (detected or "")
	)
	if fmt_for_forensics in LOSSLESS_FORMATS:
		result["analysis_status"] = "insufficient"
	if fmt_for_forensics in LOSSLESS_FORMATS and sample_rate >= 44100 and duration >= 3.0:
		result["analysis_status"] = "unavailable"
		fres = analyze_audio_forensics(
			path,
			detected_format=fmt_for_forensics,
			sample_rate=sample_rate,
			channels=channels,
			bits_per_sample=bits_per_sample,
			duration=duration,
			include_spectrum=include_spectrum,
		)
		if fres is not None:
			result["analysis_status"] = "evaluated" if fres.spectral_evaluated else "insufficient"
			result["forensics"] = {
				"spectral_evaluated": fres.spectral_evaluated,
				"depth_evaluated": fres.depth_evaluated,
				"is_lossy_transcode": fres.is_lossy_transcode,
				"transcode_detail": fres.transcode_detail,
				"is_upsampled_hires": fres.is_upsampled_hires,
				"upsample_detail": fres.upsample_detail,
				"is_fake_24bit": fres.is_fake_24bit,
				"fake_24bit_detail": fres.fake_24bit_detail,
				"clipped_runs": fres.clipped_runs,
				"frames_analyzed": fres.frames_analyzed,
				"nyquist_hz": sample_rate // 2,
				"spectrum_points": [[hz, db] for hz, db in fres.spectrum_points],
			}
	return result


def pick_native_path(*, mode: str = "folder") -> str | None:
	"""Open a native OS folder or file picker dialog via an isolated Python subprocess."""
	if not _PICKER_LOCK.acquire(blocking=False):
		return None
	try:
		if mode == "file":
			script = (
				"import tkinter as tk; from tkinter import filedialog; "
				"r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True); "
				"p = filedialog.askopenfilename(title='Select Audio File'); "
				"r.destroy(); print(p or '', end='')"
			)
		else:
			script = (
				"import tkinter as tk; from tkinter import filedialog; "
				"r = tk.Tk(); r.withdraw(); r.attributes('-topmost', True); "
				"p = filedialog.askdirectory(title='Select Music Library Folder'); "
				"r.destroy(); print(p or '', end='')"
			)
		try:
			proc = subprocess.run(
				[sys.executable, "-c", script],
				capture_output=True,
				encoding="utf-8",
				errors="replace",
				timeout=120,
				check=False,
			)
		except (OSError, subprocess.TimeoutExpired):
			return None
		if proc.returncode != 0:
			return None
		chosen = proc.stdout.strip()
		return chosen or None
	finally:
		_PICKER_LOCK.release()


class AuditService:
	"""Thread-safe coordinator for background library scans, fixes, and exports."""

	def __init__(self) -> None:
		self._lock = threading.Lock()
		self._fix_lock = threading.Lock()
		self._jobs: dict[str, ScanJob] = {}

	def health(self) -> dict[str, Any]:
		return {
			"version": __version__,
			"ffmpeg": has_ffmpeg(),
			"flac_cli": has_flac_cli(),
			"platform": sys.platform,
		}

	def start_scan(self, directory: str, options: AuditOptions) -> ScanJob:
		target = Path(directory).expanduser()
		if not target.is_dir():
			raise FileNotFoundError(f"Directory not found: {target}")

		job_id = uuid.uuid4().hex[:12]
		job = ScanJob(job_id=job_id, directory=str(target.resolve()), options=options)

		with self._lock:
			running_count = sum(1 for j in self._jobs.values() if j.status == "running")
			if running_count >= _MAX_RUNNING_JOBS:
				raise RuntimeError("Too many concurrent scans running; cancel or wait first.")
			self._jobs[job_id] = job
			# Prune oldest finished jobs beyond cap
			if len(self._jobs) > _MAX_JOBS_KEPT:
				removable = [
					jid for jid, j in self._jobs.items() if j.status != "running" and jid != job_id
				]
				for old_id in removable[: max(0, len(self._jobs) - _MAX_JOBS_KEPT)]:
					self._jobs.pop(old_id, None)

		def _runner() -> None:
			def _on_progress(done: int, total: int) -> None:
				with self._lock:
					job.done = done
					job.total = total

			try:
				rep = audit_directory(
					target,
					options,
					progress_callback=_on_progress,
					cancel_event=job.cancel_event,
				)
				with self._lock:
					if job.cancel_event.is_set():
						rep.audio_files_scanned = job.done
						job.status = "cancelled"
					else:
						job.done = rep.audio_files_scanned
						job.status = "completed"
					job.report = rep
					job.total = rep.audio_files_scanned
					job.finished_at = time.time()
			except Exception as exc:
				with self._lock:
					job.status = "failed"
					job.error = f"{type(exc).__name__}: {exc}"
					job.finished_at = time.time()

		thread = threading.Thread(target=_runner, name=f"sonicaudit-scan-{job_id}", daemon=True)
		thread.start()
		return job

	def get_job(self, job_id: str) -> ScanJob | None:
		with self._lock:
			return self._jobs.get(job_id)

	def get_job_snapshot(
		self, job_id: str, *, include_findings: bool | None = None
	) -> dict[str, Any] | None:
		"""Return a thread-safe, torn-read-free snapshot dictionary for a scan job."""
		with self._lock:
			job = self._jobs.get(job_id)
			if job is None:
				return None
			status = job.status
			done = job.done
			total = job.total
			started_at = job.started_at
			finished_at = job.finished_at
			error = job.error
			fixes_applied = job.fixes_applied
			report = job.report
			opts = job.options
			directory = job.directory
			want_findings = (status != "running") if include_findings is None else include_findings

		now = finished_at if finished_at is not None else time.time()
		payload: dict[str, Any] = {
			"job_id": job_id,
			"directory": directory,
			"status": status,
			"done": done,
			"total": total,
			"elapsed_sec": round(max(0.0, now - started_at), 2),
			"error": error,
			"fixes_applied": fixes_applied,
			"options": {
				"spectral": opts.spectral,
				"verify_md5": opts.verify_md5,
				"check_replaygain": opts.check_replaygain,
				"check_artwork": opts.check_artwork,
				"check_cue": opts.check_cue,
				"max_art_kb": opts.max_art_kb,
				"workers": opts.workers,
			},
		}
		if report is not None:
			code_counts = Counter(f.code for f in report.findings)
			fixable_count = (
				sum(1 for f in report.findings if f.fix_action) if status == "completed" else 0
			)
			payload["health_score"] = compute_health_score(report)
			payload["audio_files_scanned"] = report.audio_files_scanned
			payload["cue_files_scanned"] = report.cue_files_scanned
			payload["summary"] = {
				"errors": report.error_count,
				"warnings": report.warning_count,
				"info": report.info_count,
				"total": len(report.findings),
				"fixable": fixable_count,
			}
			payload["code_counts"] = dict(code_counts.most_common())
			if want_findings:
				root = Path(report.root)
				items = []
				for f in report.findings:
					d = f.to_dict()
					try:
						d["rel_path"] = str(Path(f.path).relative_to(root))
					except ValueError:
						d["rel_path"] = f.path
					items.append(d)
				payload["findings"] = items
		return payload

	def cancel_job(self, job_id: str) -> bool:
		with self._lock:
			job = self._jobs.get(job_id)
			if job is None or job.status != "running":
				return False
			job.cancel_event.set()
			return True

	def preview_fixes(self, job_id: str) -> list[dict[str, Any]]:
		with self._lock:
			job = self._jobs.get(job_id)
			if job is None or job.report is None:
				raise KeyError(f"Completed scan job not found: {job_id}")
			if job.status != "completed":
				raise RuntimeError(f"Cannot preview fixes for a {job.status} scan job.")
			report = job.report

		dry_results = apply_fixes(report, dry_run=True)
		fix_by_path_code = {
			(f.path, f.code): f.fix_action for f in report.findings if f.fix_action
		}
		out: list[dict[str, Any]] = []
		for r in dry_results:
			item: dict[str, Any] = {
				"code": r.code,
				"path": r.path,
				"status": r.status,
				"detail": r.detail,
				"preview_lines": [],
			}
			action = fix_by_path_code.get((r.path, r.code))
			if r.status == "dry_run" and action and action.get("type") == "rename_ext":
				item["target_name"] = Path(r.path).with_suffix(action["target_ext"]).name
			if r.status == "dry_run" and action and action.get("type") == "convert_cue_utf8":
				enc = str(action.get("encoding", ""))
				try:
					raw = Path(r.path).read_bytes()
					item["preview_lines"] = raw.decode(enc, errors="replace").splitlines()[:5]
				except (OSError, LookupError):
					pass
			out.append(item)
		# Freeze the eligible set. A skipped destination may disappear after preview.
		eligible = frozenset((r.path, r.code) for r in dry_results if r.status == "dry_run")
		with self._lock:
			if job.fixes_applied or (job.previewed is not None and eligible != job.previewed):
				raise RuntimeError("Fix plan changed. Re-scan before previewing again.")
			job.previewed = eligible
		return out

	def apply_job_fixes(self, job_id: str) -> list[dict[str, Any]]:
		with self._lock:
			job = self._jobs.get(job_id)
			if job is None or job.report is None:
				raise KeyError(f"Completed scan job not found: {job_id}")
			if job.status != "completed":
				raise RuntimeError(f"Cannot apply fixes for a {job.status} scan job.")
			if job.fixes_applied:
				raise RuntimeError("Fixes were already applied for this scan job. Re-scan first.")
			if job.previewed is None:
				raise RuntimeError("Preview this scan before applying fixes.")
			job.fixes_applied = True
			report = replace(
				job.report,
				findings=[f for f in job.report.findings if (f.path, f.code) in job.previewed],
			)

		with self._fix_lock:
			results = apply_fixes(report, dry_run=False)
		return [
			{"code": r.code, "path": r.path, "status": r.status, "detail": r.detail}
			for r in results
		]

	def export_report(self, job_id: str, fmt: str) -> tuple[str, str, bytes]:
		if fmt not in ("html", "json"):
			raise ValueError(f"Unsupported export format: {fmt}")
		with self._lock:
			job = self._jobs.get(job_id)
			if job is None or job.report is None:
				raise KeyError(f"Completed scan job not found: {job_id}")
			report = job.report
		safe_id = "".join(ch for ch in job_id if ch.isalnum() or ch in ("-", "_")) or "report"
		if fmt == "json":
			body = (json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n").encode(
				"utf-8"
			)
			return "application/json; charset=utf-8", f"sonicaudit-{safe_id}.json", body
		body = render_html_report(report).encode("utf-8")
		return "text/html; charset=utf-8", f"sonicaudit-{safe_id}.html", body
