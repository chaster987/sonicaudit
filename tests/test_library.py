"""Persistent scans, matching evidence and reversible file isolation."""

import json
import os
import shutil
import subprocess
import threading
import wave
from pathlib import Path

import pytest
from mutagen.id3 import TALB, TIT2, TPE1
from mutagen.wave import WAVE

from sonicaudit import checks, library, quarantine
from sonicaudit.checks import AuditOptions, audit_directory
from sonicaudit.cli import main
from sonicaudit.report import render_html_report


def make_track(path: Path, album="One", sample=1, seconds=1, rate=44100):
	with wave.open(str(path), "wb") as stream:
		stream.setparams((1, 2, rate, 0, "NONE", "NONE"))
		stream.writeframes(sample.to_bytes(2, "little") * seconds * rate)
	audio = WAVE(path)
	audio.add_tags()
	for cls, text in ((TALB, album), (TIT2, "Prelude"), (TPE1, "Quartet")):
		audio.tags.add(cls(encoding=3, text=[text]))
	audio.save()


@pytest.fixture
def files(tmp_path, monkeypatch):
	root = tmp_path / "唱片"
	root.mkdir()
	db = tmp_path / "index.db"
	monkeypatch.setenv("SONICAUDIT_DB", str(db))
	return root, db


def test_duplicate_evidence_and_space(files, monkeypatch):
	root, db = files
	monkeypatch.setattr(shutil, "which", lambda _: None)
	original = root / "a.wav"
	make_track(original)
	shutil.copyfile(original, root / "b.wav")
	make_track(root / "c.wav", album="Another")
	make_track(root / "d.wav", sample=2)
	make_track(root / "e.wav", seconds=5)
	opts = AuditOptions(duplicates="audio", workers=3)
	first = audit_directory(root, opts, database=db)
	assert [(g["kind"], len(g["tracks"])) for g in first.duplicates] == [
		("exact", 2),
		("pcm", 3),
		("possible", 4),
	]
	assert first.duplicate_bytes == original.stat().st_size
	assert first.pcm_skipped == 0
	assert "Exact copy savings" in render_html_report(first)
	second = audit_directory(root, opts, database=db)
	assert second.duplicates == first.duplicates and second.reused == 5


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="FFmpeg required for FLAC conversion")
def test_cross_format_pcm(files):
	root, db = files
	make_track(root / "a.wav")
	subprocess.run(
		["ffmpeg", "-v", "error", "-i", str(root / "a.wav"), str(root / "b.flac")], check=True
	)
	report = audit_directory(root, AuditOptions(duplicates="audio"), database=db)
	assert [g["kind"] for g in report.duplicates] == ["pcm"]
	assert not report.duplicate_bytes


def test_cache_deltas_options_artwork_and_refresh(files, monkeypatch):
	root, db = files
	a, b = root / "a.wav", root / "b.wav"
	make_track(a)
	make_track(b)
	opts = AuditOptions(duplicates="exact")
	assert audit_directory(root, opts, database=db).added == 2
	original = checks._audit_audio_file
	calls = []

	def logged(path, *args):
		calls.append(path)
		return original(path, *args)

	monkeypatch.setattr(checks, "_audit_audio_file", logged)
	assert audit_directory(root, opts, database=db).reused == 2
	assert not calls
	make_track(b, sample=2)
	result = audit_directory(root, opts, database=db)
	assert calls == [b]
	assert result.reused == result.changed == 1 and not result.duplicates
	(root / "cover.jpg").touch()
	result = audit_directory(root, opts, database=db)
	assert result.reused == 0 and all(f.code != "I201" for f in result.findings)
	opts.check_replaygain = False
	assert audit_directory(root, opts, database=db).reused == 0
	opts.refresh = True
	assert audit_directory(root, opts, database=db).reused == 0
	opts.refresh = False
	b.unlink()
	assert audit_directory(root, opts, database=db).removed == 1
	shutil.copyfile(a, b)
	assert audit_directory(root, opts, database=db).duplicates[0]["kind"] == "exact"


def test_cache_does_not_replay_repairs_or_stale_cue(files):
	root, db = files
	make_track(root / "a.mp3")
	(root / "disc.cue").write_text('FILE "missing.wav" WAVE\n', encoding="utf8")
	assert "E301" in {f.code for f in audit_directory(root, database=db).findings}
	make_track(root / "missing.wav")
	rep = audit_directory(root, database=db)
	assert rep.reused == 0
	assert "E301" not in {f.code for f in rep.findings}
	assert next(f for f in rep.findings if f.code == "W001").source_stamp


def test_cancel_never_commits_partial_index(files):
	root, db = files
	make_track(root / "a.wav")
	cancel = threading.Event()
	audit_directory(
		root, database=db, cancel_event=cancel, progress_callback=lambda *_: cancel.set()
	)
	assert not library.history(db)
	assert not library.load(db, str(root))


def test_cli_history_and_retention(files, capsys):
	root, db = files
	make_track(root / "a.wav")
	assert main(["scan", str(root), "--no-cache"]) == 0
	assert not db.exists()
	for _ in range(31):
		audit_directory(root, database=db)
	capsys.readouterr()
	assert main(["history"]) == 0
	rows = json.loads(capsys.readouterr().out)
	assert len(rows) == 30
	assert rows[0]["reused"] == 1
	assert library.snapshot(db, rows[0]["id"])["root"] == str(root)
	assert library.snapshot(db, "unknown") is None


def test_hardlinks_do_not_inflate_savings(files):
	root, db = files
	a = root / "a.wav"
	make_track(a)
	os.link(a, root / "b.wav")
	assert not audit_directory(root, AuditOptions(duplicates="exact"), database=db).duplicates


def test_isolation_rechecks_keeper_and_does_not_overwrite(files):
	root, db = files
	a, b = root / "a.wav", root / "b.wav"
	make_track(a)
	shutil.copyfile(a, b)
	group = audit_directory(root, AuditOptions(duplicates="exact"), database=db).duplicates[0]
	with pytest.raises(ValueError):
		quarantine.isolate(db, dict(group, kind="possible"), 0)
	with pytest.raises(ValueError):
		quarantine.isolate(db, group, -1)
	b.write_bytes(b"changed")
	with pytest.raises(ValueError):
		quarantine.isolate(db, group, 0)
	assert a.exists()
	shutil.copyfile(a, b)
	key = quarantine.isolate(db, group, 0)
	assert not a.exists() and b.exists()
	assert quarantine.entries(db)[0]["id"] == key
	assert audit_directory(root, database=db).audio_files_scanned == 1
	with pytest.raises(ValueError):
		quarantine.isolate(db, group, 1)
	a.write_bytes(b"new")
	with pytest.raises(FileExistsError):
		quarantine.restore(db, key)
	assert a.read_bytes() == b"new"
	a.unlink()
	quarantine.restore(db, key)
	assert a.read_bytes() == b.read_bytes() and not quarantine.entries(db)


def test_storage_failure_does_not_block_scan(files):
	root, _ = files
	make_track(root / "song.wav")
	report = audit_directory(root, database=root)
	assert report.storage_error and report.audio_files_scanned == 1


def test_corrupt_cached_payload_is_rebuilt(files):
	root, db = files
	make_track(root / "a.wav")
	first = audit_directory(root, database=db)
	with library.connect(db) as conn:
		conn.execute("UPDATE tracks SET data='broken'")
	second = audit_directory(root, database=db)
	assert second.reused == 0 and first.findings == second.findings
	assert audit_directory(root, database=db).reused == 1


def test_unique_size_avoids_full_hash_and_new_partner_triggers_it(files, monkeypatch):
	root, db = files
	make_track(root / "a.wav")
	opts = AuditOptions(duplicates="exact")
	with monkeypatch.context() as patch:
		def unexpected(*_):
			pytest.fail("No same-size candidate should require a hash")

		patch.setattr(checks.duplicates, "digest", unexpected)
		audit_directory(root, opts, database=db)
	shutil.copyfile(root / "a.wav", root / "b.wav")
	rep = audit_directory(root, opts, database=db)
	assert len(rep.duplicates) == 1 and rep.added == 1


def test_isolation_rejects_source_modified_after_scan(files):
	root, db = files
	a = root / "a.wav"
	make_track(a)
	shutil.copyfile(a, root / "b.wav")
	group = audit_directory(root, AuditOptions(duplicates="exact"), database=db).duplicates[0]
	a.write_bytes(b"replacement")
	with pytest.raises(ValueError, match="changed"):
		quarantine.isolate(db, group, 0)
	assert a.read_bytes() == b"replacement"
	assert quarantine.entries(db) == []


@pytest.fixture
def pair(files):
	root, db = files
	a, b = root / "a.wav", root / "b.wav"
	make_track(a)
	shutil.copyfile(a, b)
	group = audit_directory(root, AuditOptions(duplicates="exact"), database=db).duplicates[0]
	return a, b, db, group


@pytest.mark.parametrize("stage", ["before_link", "isolating", "restoring", "after_restore"])
def test_interrupted_move_reconciles_without_losing_original(pair, monkeypatch, stage):
	a, b, db, group = pair
	if stage in {"restoring", "after_restore"}:
		key = quarantine.isolate(db, group, 0)
	unlink = Path.unlink

	def interrupt(path, *args, **kwargs):
		if stage == "after_restore":
			unlink(path, *args, **kwargs)
		raise KeyboardInterrupt

	with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
		if stage == "before_link":
			patch.setattr(os, "link", interrupt)
		else:
			patch.setattr(Path, "unlink", interrupt)
		if stage in {"restoring", "after_restore"}:
			quarantine.restore(db, key)
		else:
			quarantine.isolate(db, group, 0)

	key = quarantine.entries(db)[0]["id"]
	quarantine.restore(db, key)
	assert not quarantine.entries(db)
	assert a.read_bytes() == b.read_bytes() and a.stat().st_nlink == 1
	assert not list((a.parent / ".sonicaudit-quarantine").iterdir())


def test_restore_rejects_substitution_and_unrelated_link(pair):
	a, b, db, group = pair
	key = quarantine.isolate(db, group, 0)
	stored = a.parent / ".sonicaudit-quarantine" / key
	extra = a.parent / "other"
	os.link(stored, extra)
	with pytest.raises((ValueError, OSError)):
		quarantine.restore(db, key)
	assert stored.samefile(extra) and not a.exists()
	extra.unlink()
	stored.rename(extra)
	shutil.copyfile(b, stored)
	with pytest.raises(ValueError, match="identity"):
		quarantine.restore(db, key)
	assert not a.exists() and quarantine.entries(db)


def test_redirected_quarantine_rejected(pair, tmp_path):
	a, b, db, group = pair
	folder = a.parent / ".sonicaudit-quarantine"
	try:
		folder.symlink_to(tmp_path, target_is_directory=True)
	except OSError:
		pytest.skip("Directory symlinks unavailable")
	with pytest.raises(ValueError):
		quarantine.isolate(db, group, 0)
	assert a.read_bytes() == b.read_bytes() and not quarantine.entries(db)


def test_concurrent_restore_cannot_orphan_pending_isolation(pair, monkeypatch):
	a, b, db, group = pair
	from contextlib import contextmanager

	@contextmanager
	def interleave(path):
		with library.connect(path) as conn:
			yield conn
		monkeypatch.setattr(quarantine, "connect", library.connect)
		quarantine.restore(db, quarantine.entries(db)[0]["id"])

	monkeypatch.setattr(quarantine, "connect", interleave)
	with pytest.raises(ValueError, match="cancelled"):
		quarantine.isolate(db, group, 0)
	assert a.read_bytes() == b.read_bytes() and not quarantine.entries(db)


def test_large_warm_scan_skips_dispatch_and_round_trips_snapshot(files, monkeypatch):
	root, db = files
	for i in range(360):
		with wave.open(str(root / f"{i}.wav"), "wb") as stream:
			stream.setparams((1, 2, 44100, 0, "NONE", "NONE"))
			stream.writeframes(i.to_bytes(2, "little") * 2048)
	opts = AuditOptions(duplicates="exact", workers=4)
	first = audit_directory(root, opts, database=db)
	assert len(first.findings) > 512

	def unexpected(*_):
		pytest.fail("Cache hits must skip executor dispatch")

	monkeypatch.setattr(checks.ThreadPoolExecutor, "submit", unexpected)
	second = audit_directory(root, opts, database=db)
	assert second.reused == 360
	data = library.snapshot(db, library.history(db)[0]["id"])
	assert data["findings"] == first.to_dict()["findings"]


def test_cancel_during_snapshot_does_not_commit(files, monkeypatch):
	root, db = files
	make_track(root / "a.wav")
	cancel = threading.Event()
	snapshot = library._snapshot

	def interrupt(*args):
		result = snapshot(*args)
		cancel.set()
		return result

	monkeypatch.setattr(library, "_snapshot", interrupt)
	audit_directory(root, database=db, cancel_event=cancel)
	assert not library.history(db) and not library.load(db, str(root))


def test_isolation_rolls_back_if_keeper_vanishes_during_link(pair, monkeypatch):
	a, b, db, group = pair
	link = os.link
	content = a.read_bytes()

	def interleave(source, target):
		link(source, target)
		b.unlink()

	monkeypatch.setattr(os, "link", interleave)
	with pytest.raises(FileNotFoundError):
		quarantine.isolate(db, group, 0)
	assert a.read_bytes() == content and a.stat().st_nlink == 1
	assert not quarantine.entries(db)
