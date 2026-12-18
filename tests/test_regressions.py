"""Safety and accuracy regressions for the local library workflow."""

import subprocess
import threading
import time
import wave
from pathlib import Path
from unittest.mock import Mock

import pytest

from sonicaudit import checks, forensics
from sonicaudit.checks import AuditOptions, audit_directory
from sonicaudit.fixer import apply_fixes
from sonicaudit.service import AuditService, inspect_audio_file


def _scan(service: AuditService, folder: Path) -> str:
	job = service.start_scan(str(folder), AuditOptions())
	deadline = time.monotonic() + 5
	while job.status == "running" and time.monotonic() < deadline:
		time.sleep(0.01)
	assert job.status == "completed"
	return job.job_id


def _wav(path: Path, seconds: int = 1) -> None:
	with wave.open(str(path), "wb") as audio:
		audio.setparams((1, 3, 96000, 0, "NONE", "NONE"))
		audio.writeframes(bytes(96000 * 3 * seconds))


def test_overlapping_jobs_do_not_reencode_utf8(tmp_path: Path) -> None:
	cue = tmp_path / "disc.cue"
	text = 'TITLE "Crème Brûlée"\nFILE "c.wav" WAVE\n'
	cue.write_bytes(text.encode("cp1252"))
	service = AuditService()
	first, second = _scan(service, tmp_path), _scan(service, tmp_path)
	with pytest.raises(RuntimeError, match="Preview"):
		service.apply_job_fixes(second)
	for job_id in (first, second):
		assert service.preview_fixes(job_id)[0]["status"] == "dry_run"
	assert service.apply_job_fixes(first)[0]["status"] == "applied"
	assert service.apply_job_fixes(second)[0]["status"] == "skipped"
	assert cue.read_bytes() == text.encode()


def test_preview_excludes_conflicts_even_if_destination_disappears(tmp_path: Path) -> None:
	src, dst = tmp_path / "song.mp3", tmp_path / "song.wav"
	_wav(src)
	dst.touch()
	service = AuditService()
	job_id = _scan(service, tmp_path)
	assert service.preview_fixes(job_id)[0]["status"] == "skipped"
	dst.unlink()
	with pytest.raises(RuntimeError, match="Fix plan changed"):
		service.preview_fixes(job_id)
	assert service.apply_job_fixes(job_id) == []
	assert src.exists() and not dst.exists()


def test_cli_rechecks_source_after_scan(tmp_path: Path) -> None:
	src = tmp_path / "song.mp3"
	_wav(src)
	report = audit_directory(tmp_path)
	assert apply_fixes(report, dry_run=True)[0].status == "dry_run"
	_wav(src, 2)
	assert apply_fixes(report)[0].status == "skipped"
	assert src.exists()


def test_silent_audio_is_inconclusive(tmp_path: Path) -> None:
	src = tmp_path / "quiet.wav"
	_wav(src, 4)
	info = inspect_audio_file(src)
	assert info["analysis_status"] == "insufficient"
	result = info["forensics"]
	assert result["frames_analyzed"] == 0
	assert not result["spectral_evaluated"] and not result["depth_evaluated"]
	report = audit_directory(tmp_path, AuditOptions(spectral=True))
	assert "I006" in {f.code for f in report.findings}


def test_cancel_stops_cues_and_parallel_dispatch(tmp_path: Path, monkeypatch) -> None:
	cancel = threading.Event()
	for i in range(10):
		(tmp_path / f"{i}.cue").touch()
		(tmp_path / f"{i}.wav").touch()
	audio = Mock()
	monkeypatch.setattr(checks, "_audit_audio_file", audio)

	def stop(*args):
		cancel.set()
		return []

	monkeypatch.setattr(checks, "_audit_cue_file", stop)
	opts = AuditOptions(workers=2)
	report = audit_directory(tmp_path, opts, cancel_event=cancel)
	assert report.cue_files_scanned == 1 and report.audio_files_scanned == 0
	monkeypatch.setattr(checks.os, "walk", Mock(side_effect=AssertionError))
	assert audit_directory(tmp_path, opts, cancel_event=cancel).cue_files_scanned == 0
	audio.assert_not_called()


def test_parallel_dispatch_is_bounded(tmp_path: Path, monkeypatch) -> None:
	for i in range(50):
		(tmp_path / f"{i}.wav").touch()
	cancel = threading.Event()
	pool = checks.ThreadPoolExecutor(max_workers=2)
	submit = Mock(wraps=pool.submit)
	monkeypatch.setattr(pool, "submit", submit)
	monkeypatch.setattr(checks, "ThreadPoolExecutor", lambda **kw: pool)
	report = audit_directory(
		tmp_path, AuditOptions(workers=2), cancel_event=cancel,
		progress_callback=lambda done, total: cancel.set(),
	)
	pool.shutdown()
	assert report.audio_files_scanned == 1
	assert 1 <= submit.call_count <= 4


@pytest.mark.parametrize("tool", ["flac", "ffmpeg"])
def test_verification_failures_are_distinct(monkeypatch, tool: str) -> None:
	monkeypatch.setattr(forensics, "read_flac_streaminfo", lambda _: (
		44100, 2, 16, 44100 * 3600, b"A" * 16,
	))
	verify = forensics.verify_flac_integrity
	monkeypatch.setattr(forensics.shutil, "which", lambda name: None)
	assert verify("test.flac")[0] == "I005"
	monkeypatch.setattr(forensics.shutil, "which", lambda name: name if name == tool else None)
	run = Mock(side_effect=subprocess.TimeoutExpired(tool, 60))
	monkeypatch.setattr(forensics.subprocess, "run", run)
	assert verify("test.flac")[0] == "I004"
	assert run.call_args.kwargs["timeout"] > 60
	run.side_effect = OSError("unavailable")
	assert verify("test.flac")[0] == "I005"
	run.side_effect = None
	for message, code in [
		("permission denied", "I005"), ("MD5 signature mismatch", "E003"),
		("Error while decoding stream", "E003"),
	]:
		run.return_value = subprocess.CompletedProcess([tool], 1, "", message)
		assert verify("test.flac")[0] == code


@pytest.mark.parametrize("frozen", [True, False])
def test_picker_uses_the_correct_child_entrypoint(monkeypatch, frozen: bool) -> None:
	import sys

	from sonicaudit import service

	monkeypatch.setattr(sys, "frozen", frozen, raising=False)
	child = Mock(return_value=subprocess.CompletedProcess([], 0, "D:/音乐", ""))
	monkeypatch.setattr(service.subprocess, "run", child)
	assert service.pick_native_path() == "D:/音乐"
	args = ["--native-picker"] if frozen else ["-m", "sonicaudit.picker"]
	assert child.call_args.args[0] == [sys.executable, *args, "folder"]
	assert child.call_args.kwargs["encoding"] == "utf-8"
