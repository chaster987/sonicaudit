"""End-to-end tests for audit checks, autofix, reports, and CLI."""

from __future__ import annotations

import json
import struct
from pathlib import Path

from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, TALB, TIT2, TPE1, TPE2, TXXX
from mutagen.wave import WAVE

from sonicaudit.checks import AuditOptions, Severity, audit_directory
from sonicaudit.cli import main
from sonicaudit.fixer import apply_fixes
from sonicaudit.report import render_terminal


def write_tagged_wav(
	path: Path,
	*,
	title: str = "Track",
	artist: str = "Artist",
	album: str = "Album",
	album_artist: str = "",
	replaygain: bool = False,
	art_bytes: bytes | None = None,
) -> Path:
	data_size = 4410 * 2
	fmt = b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, 44100, 88200, 2, 16)
	data = b"data" + struct.pack("<I", data_size) + bytes(data_size)
	body = b"WAVE" + fmt + data
	path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)

	wav = WAVE(path)
	wav.add_tags()
	assert wav.tags is not None
	if title:
		wav.tags.add(TIT2(encoding=3, text=[title]))
	if artist:
		wav.tags.add(TPE1(encoding=3, text=[artist]))
	if album:
		wav.tags.add(TALB(encoding=3, text=[album]))
	if album_artist:
		wav.tags.add(TPE2(encoding=3, text=[album_artist]))
	if replaygain:
		wav.tags.add(TXXX(encoding=3, desc="REPLAYGAIN_TRACK_GAIN", text=["-6.50 dB"]))
	if art_bytes is not None:
		wav.tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=art_bytes))
	wav.save()
	return path


def test_audit_detects_all_core_issues(tmp_path: Path) -> None:
	album_dir = tmp_path / "AlbumOne"
	album_dir.mkdir()

	# 1. Empty file (E001)
	(album_dir / "00_empty.flac").write_bytes(b"")

	# 2. Corrupt file (E002)
	(album_dir / "01_corrupt.flac").write_bytes(b"fLaC" + b"\x00" * 16)

	# 3. Misnamed WAV saved as .flac (W001) + oversized embedded art (W201) + missing RG (I101)
	misnamed = album_dir / "02_wrong_ext.flac"
	write_tagged_wav(
		misnamed,
		title="Song A",
		artist="Artist A",
		album="Album One",
		album_artist="Artist A",
		art_bytes=b"\xff\xd8\xff" + b"\x00" * (20 * 1024),
	)

	# 4. Second track in same folder with different AlbumArtist -> W102 + W101
	write_tagged_wav(
		album_dir / "03_split.wav",
		title="",
		artist="Artist B",
		album="Album One",
		album_artist="Artist B",
		replaygain=True,
	)

	# 5. Legacy GB18030 CUE referencing a missing audio file (E301 + W302)
	cue_missing = 'TITLE "测试专辑"\nFILE "99_missing.wav" WAVE\n  TRACK 01 AUDIO\n'
	(album_dir / "disc.cue").write_bytes(cue_missing.encode("gb18030"))
	# 6. macOS AppleDouble resource fork file must be ignored (no false E002)
	(album_dir / "._02_wrong_ext.flac").write_bytes(b"\x00\x05\x16\x07" + b"\x00" * 32)

	report = audit_directory(tmp_path, AuditOptions(max_art_kb=10))
	codes = {f.code for f in report.findings}
	assert "E001" in codes
	assert "E002" in codes
	assert "W001" in codes
	assert "W101" in codes
	assert "W102" in codes
	assert "W201" in codes
	assert "I101" in codes
	assert "E301" in codes
	assert "W302" in codes
	assert report.audio_files_scanned == 4
	assert report.cue_files_scanned == 1


def test_healthy_album_has_zero_findings(tmp_path: Path) -> None:
	album = tmp_path / "CleanAlbum"
	album.mkdir()
	(album / "cover.jpg").write_bytes(b"\xff\xd8\xff\xd9")
	write_tagged_wav(
		album / "01.wav",
		title="Intro",
		artist="Band",
		album="Clean",
		album_artist="Band",
		replaygain=True,
	)
	write_tagged_wav(
		album / "02.wav",
		title="Outro",
		artist="Band",
		album="Clean",
		album_artist="Band",
		replaygain=True,
	)
	report = audit_directory(tmp_path)
	assert report.findings == []
	assert report.error_count == 0
	assert report.warning_count == 0


def test_autofix_dry_run_and_apply_without_overwrite(tmp_path: Path) -> None:
	misnamed = tmp_path / "song.flac"
	write_tagged_wav(misnamed, title="T", artist="A", album="B", replaygain=True)

	cue = tmp_path / "album.cue"
	cue.write_bytes('TITLE "日本語テスト"\nFILE "song.wav" WAVE\n'.encode("cp932"))

	report = audit_directory(tmp_path)

	# Dry-run makes no changes
	dry_results = apply_fixes(report, dry_run=True)
	assert all(r.status == "dry_run" for r in dry_results)
	assert misnamed.exists()
	assert not (tmp_path / "song.wav").exists()

	# Real fix renames song.flac -> song.wav and converts album.cue to UTF-8
	real_results = apply_fixes(report, dry_run=False)
	assert {r.status for r in real_results} == {"applied"}
	assert not misnamed.exists()
	assert (tmp_path / "song.wav").exists()
	assert "日本語テスト" in cue.read_text(encoding="utf-8")

	# Refuses to overwrite if target already exists
	collision = tmp_path / "dup.mp3"
	write_tagged_wav(collision, title="T", artist="A", album="B", replaygain=True)
	(tmp_path / "dup.wav").write_bytes(b"existing")
	rep2 = audit_directory(tmp_path)
	res2 = [r for r in apply_fixes(rep2, dry_run=False) if "dup" in r.path]
	assert res2 and res2[0].status == "skipped"
	assert (tmp_path / "dup.wav").read_bytes() == b"existing"


def test_cue_encoding_round_trip_gb18030_cp932_cp1252(tmp_path: Path) -> None:
	cases = [
		("cn.cue", "gb18030", 'TITLE "测试专辑 无损音乐"\nFILE "a.wav" WAVE\n'),
		("jp.cue", "cp932", 'TITLE "日本語テスト"\nFILE "b.wav" WAVE\n'),
		("eu.cue", "cp1252", 'TITLE "Crème Brûlée"\nFILE "c.wav" WAVE\n'),
		("eu2.cue", "cp1252", 'TITLE "Amélie — Noël"\nFILE "c.wav" WAVE\n'),
	]
	for fname, enc, text in cases:
		(tmp_path / fname).write_bytes(text.encode(enc))
	for wav_name in ("a.wav", "b.wav", "c.wav"):
		write_tagged_wav(tmp_path / wav_name, title="T", artist="A", album="B", replaygain=True)
	(tmp_path / "cover.jpg").write_bytes(b"\xff\xd8\xff\xd9")

	report = audit_directory(tmp_path)
	w302 = {Path(f.path).name: f for f in report.findings if f.code == "W302"}
	assert w302["cn.cue"].fix_action == {"type": "convert_cue_utf8", "encoding": "gb18030"}
	assert w302["jp.cue"].fix_action == {"type": "convert_cue_utf8", "encoding": "cp932"}
	assert w302["eu.cue"].fix_action == {"type": "convert_cue_utf8", "encoding": "cp1252"}
	assert w302["eu2.cue"].fix_action == {"type": "convert_cue_utf8", "encoding": "cp1252"}

	results = apply_fixes(report, dry_run=False)
	assert len(results) == 4
	assert all(r.status == "applied" for r in results)
	for fname, _enc, expected_text in cases:
		assert (tmp_path / fname).read_text(encoding="utf-8") == expected_text


def test_singles_folder_with_distinct_albums_does_not_trigger_w102(tmp_path: Path) -> None:
	singles = tmp_path / "Singles"
	singles.mkdir()
	(singles / "cover.jpg").write_bytes(b"\xff\xd8\xff\xd9")
	write_tagged_wav(
		singles / "one.wav", title="One", artist="Artist A", album="Album X", replaygain=True
	)
	write_tagged_wav(
		singles / "two.wav", title="Two", artist="Artist B", album="Album Y", replaygain=True
	)
	report = audit_directory(tmp_path)
	assert not [f for f in report.findings if f.code == "W102"]


def test_reports_and_cli_end_to_end(tmp_path: Path) -> None:
	write_tagged_wav(tmp_path / "bad.mp3", title="Song", artist="<b>A</b>", album="B")
	write_tagged_wav(
		tmp_path / "other.wav", title="Song2", artist="<script>alert(1)</script>", album="B"
	)
	(tmp_path / "zero.flac").write_bytes(b"")

	json_out = tmp_path / "out" / "report.json"
	html_out = tmp_path / "out" / "report.html"

	exit_code = main(
		["scan", str(tmp_path), "--json", str(json_out), "--html", str(html_out), "--no-color"]
	)
	assert exit_code == 1  # E001 error present
	data = json.loads(json_out.read_text(encoding="utf-8"))
	assert data["summary"]["errors"] == 1
	assert data["summary"]["warnings"] >= 1

	html_text = html_out.read_text(encoding="utf-8")
	assert "sonicaudit Library Report" in html_text
	assert "<script>alert(1)</script>" not in html_text
	assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_text

	# Direct report helper smoke test
	rep = audit_directory(tmp_path, AuditOptions(min_severity=Severity.WARNING))
	assert all(f.severity is not Severity.INFO for f in rep.findings)
	rendered = render_terminal(rep, color=False)
	assert "sonicaudit" in rendered

	# Identify subcommand
	assert main(["identify", str(tmp_path / "bad.mp3")]) == 1  # MISMATCH
	write_tagged_wav(tmp_path / "good.wav", title="Good", artist="A", album="B")
	assert main(["identify", str(tmp_path / "good.wav")]) == 0  # OK
	assert main(["scan", str(tmp_path / "nonexistent")]) == 2


def write_tagged_flac(
	path: Path,
	*,
	title: str = "FlacTrack",
	artist: str = "FlacArtist",
	album: str = "FlacAlbum",
	album_artist: str = "FlacArtist",
	replaygain: bool = True,
	art_bytes: bytes | None = None,
) -> Path:
	"""Create a minimal valid FLAC container (STREAMINFO + Vorbis tags) without FFmpeg."""
	# STREAMINFO: 34 bytes (min/max blocksize=4096, framesize=0, 44100Hz/2ch/16bit/44100 samples)
	# Pack 8-byte bitfield: 20b sample_rate | 3b (ch-1) | 5b (bps-1) | 36b total_samples
	packed_info = (44100 << 44) | ((2 - 1) << 41) | ((16 - 1) << 36) | 44100
	streaminfo = struct.pack(">HH", 4096, 4096) + b"\x00" * 6 + packed_info.to_bytes(8, "big")
	streaminfo += b"\x00" * 16  # MD5
	assert len(streaminfo) == 34
	# Header: last-metadata-block flag (0x80) | type 0 (STREAMINFO), 24-bit length 34
	path.write_bytes(b"fLaC" + bytes([0x80, 0x00, 0x00, 34]) + streaminfo)

	flac = FLAC(path)
	if title:
		flac["title"] = [title]
	if artist:
		flac["artist"] = [artist]
	if album:
		flac["album"] = [album]
	if album_artist:
		flac["albumartist"] = [album_artist]
	if replaygain:
		flac["replaygain_track_gain"] = ["-7.20 dB"]
	if art_bytes is not None:
		pic = Picture()
		pic.type = 3
		pic.mime = "image/jpeg"
		pic.data = art_bytes
		flac.add_picture(pic)
	flac.save()
	return path


def test_vorbis_flac_tags_and_pictures_do_not_crash(tmp_path: Path) -> None:
	"""Regression test: VCommentDict iterates (k, v) tuples unless .keys() is used."""
	album = tmp_path / "FlacAlbum"
	album.mkdir()
	write_tagged_flac(
		album / "01.flac",
		title="Hello",
		artist="Tester",
		album="RealFLAC",
		album_artist="Tester",
		replaygain=True,
		art_bytes=b"\xff\xd8\xff" + b"\x00" * 2048,
	)
	report = audit_directory(tmp_path)
	assert report.audio_files_scanned == 1
	assert report.findings == []
