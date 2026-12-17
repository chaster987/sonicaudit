"""Tests for magic-byte audio format detection and header-aware Mutagen opening."""

from __future__ import annotations

import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from sonicaudit.magic import (
	detect_audio_format,
	format_matches_extension,
	open_mutagen_file,
	preferred_extension,
)

FFMPEG = shutil.which("ffmpeg")


def make_id3v2(payload: bytes = b"", *, version: int = 3, footer: bool = False) -> bytes:
	size = len(payload)
	syncsafe = bytes([(size >> 21) & 0x7F, (size >> 14) & 0x7F, (size >> 7) & 0x7F, size & 0x7F])
	flags = 0x10 if footer else 0x00
	tail = (b"3DI" + bytes([version, 0, flags]) + syncsafe) if footer else b""
	return b"ID3" + bytes([version, 0, flags]) + syncsafe + payload + tail


def make_valid_mp3_bytes(frames: int = 3) -> bytes:
	# MPEG1 Layer III, 128 kbps (idx=9), 44100 Hz (idx=0), no padding -> 417 bytes/frame
	hdr = bytes([0xFF, 0xFB, 0x90, 0x00])
	return (hdr + b"\x00" * (417 - 4)) * frames


def make_valid_adts_bytes(frames: int = 2) -> bytes:
	# MPEG-4 ADTS, AAC-LC, 44100 Hz (idx=4), frame_len=16
	frame_len = 16
	h0 = 0xFF
	h1 = 0xF1
	h2 = 0x50
	h3 = (frame_len >> 11) & 0x03
	h4 = (frame_len >> 3) & 0xFF
	h5 = ((frame_len & 0x07) << 5) | 0x1F
	h6 = 0xFC
	return (bytes([h0, h1, h2, h3, h4, h5, h6]) + b"\x00" * (frame_len - 7)) * frames


def make_minimal_wav_bytes(duration_frames: int = 4410) -> bytes:
	data_size = duration_frames * 2
	fmt = b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, 44100, 88200, 2, 16)
	data = b"data" + struct.pack("<I", data_size) + bytes(data_size)
	body = b"WAVE" + fmt + data
	return b"RIFF" + struct.pack("<I", len(body)) + body


def test_format_matches_extension_and_preferred() -> None:
	assert format_matches_extension("FLAC", ".flac") is True
	assert format_matches_extension("FLAC", "mp3") is False
	assert format_matches_extension("M4A", ".m4b") is True
	assert format_matches_extension("M4A", ".aac") is False
	assert format_matches_extension("OPUS", ".ogg") is True
	assert format_matches_extension("OGG", ".opus") is False
	assert format_matches_extension("AIFF", ".aif") is True
	assert format_matches_extension("WMA", ".asf") is True
	assert preferred_extension("FLAC") == ".flac"
	assert preferred_extension("MP3") == ".mp3"


def test_detect_synthetic_headers_and_rejections(tmp_path: Path) -> None:
	asf_guid = b"\x30\x26\xb2\x75\x8e\x66\xcf\x11\xa6\xd9\x00\xaa\x00\x62\xce\x6c"
	cases: list[tuple[str, bytes, str | None]] = [
		("a.mp3", b"fLaC" + b"\x00" * 60, "FLAC"),
		("b.flac", make_minimal_wav_bytes(100), "WAV"),
		("c.mp3", b"FORM\x00\x00\x00\x20AIFF" + b"\x00" * 40, "AIFF"),
		("d.mp3", b"OggS" + b"\x00" * 22 + b"\x01\x10OpusHead" + b"\x00" * 32, "OPUS"),
		("e.mp3", b"OggS" + b"\x00" * 22 + b"\x01\x10\x01vorbis" + b"\x00" * 32, "OGG"),
		("f.mp3", struct.pack(">I4s4sI4s", 20, b"ftyp", b"M4A ", 0, b"isom") + b"\x00" * 20, "M4A"),
		("g.mp3", asf_guid + b"\x00" * 48, "WMA"),
		("h.mp3", b"MAC " + b"\x00" * 60, "APE"),
		("i.mp3", b"TTA1" + b"\x00" * 60, "TTA"),
		("j.mp3", b"wvpk" + b"\x00" * 60, "WV"),
		("k.mp3", b"DSD " + b"\x00" * 60, "DSF"),
		("l.mp3", b"FRM8" + b"\x00" * 8 + b"DSD " + b"\x00" * 40, "DFF"),
		("m.flac", make_valid_mp3_bytes(3), "MP3"),
		("n.flac", b"\x00" * 256 + make_valid_mp3_bytes(3), "MP3"),
		("o.flac", make_id3v2(b"\x00" * 32) + make_valid_mp3_bytes(2), "MP3"),
		(
			"p.flac",
			make_id3v2(b"\x00" * 16, version=4, footer=True) + b"fLaC" + b"\x00" * 32,
			"FLAC",
		),
		("q.flac", make_valid_adts_bytes(2), "AAC"),
		("r.flac", make_id3v2(b"\x00" * 16) + make_valid_adts_bytes(2), "AAC"),
		# Rejections
		(
			"qt.mov",
			struct.pack(">I4s4sI4s", 20, b"ftyp", b"qt  ", 0, b"qt  ") + b"\x00" * 20,
			None,
		),
		(
			"img.avif",
			struct.pack(">I4s4sI4s", 20, b"ftyp", b"avif", 0, b"mif1") + b"\x00" * 20,
			None,
		),
		("vid.avi", b"RIFF\x20\x00\x00\x00AVI " + b"\x00" * 40, None),
		("vid.ogv", b"OggS" + b"\x00" * 22 + b"\x01\x10\x80theora" + b"\x00" * 32, None),
		("trunc_id3.mp3", b"ID3\x03\x00\x00\x00\x00\x02\x00" + b"\x00" * 16, None),
		("bad_id3.mp3", b"ID3\x03\x00\x00\x80\x00\x00\x00" + b"\x00" * 40, None),
		("empty.flac", b"", None),
		("garbage.flac", bytes(range(256)) * 4, None),
	]
	for name, data, expected in cases:
		p = tmp_path / name
		p.write_bytes(data)
		assert detect_audio_format(p) == expected, f"Mismatch for {name}"

	assert detect_audio_format(tmp_path / "missing.flac") is None


def test_open_mutagen_file_handles_misnamed_wav_and_mp3(tmp_path: Path) -> None:
	wav_as_mp3 = tmp_path / "track.mp3"
	wav_as_mp3.write_bytes(make_minimal_wav_bytes())
	audio = open_mutagen_file(wav_as_mp3)
	assert audio is not None
	assert audio.info.sample_rate == 44100

	mp3_as_flac = tmp_path / "song.flac"
	mp3_as_flac.write_bytes(make_valid_mp3_bytes(5))
	audio2 = open_mutagen_file(mp3_as_flac)
	assert audio2 is not None
	assert audio2.info.sample_rate == 44100


@pytest.mark.skipif(FFMPEG is None, reason="ffmpeg not installed")
@pytest.mark.parametrize(
	("real_ext", "expected_fmt", "fake_ext"),
	[
		("flac", "FLAC", "mp3"),
		("mp3", "MP3", "flac"),
		("opus", "OPUS", "flac"),
		("m4a", "M4A", "mp3"),
	],
)
def test_ffmpeg_real_misnamed_files(
	tmp_path: Path, real_ext: str, expected_fmt: str, fake_ext: str
) -> None:
	src = tmp_path / f"orig.{real_ext}"
	rate = "48000" if real_ext == "opus" else "44100"
	cmd = [
		FFMPEG or "ffmpeg",
		"-loglevel",
		"error",
		"-f",
		"lavfi",
		"-i",
		"sine=frequency=440:duration=0.3",
		"-ar",
		rate,
		"-metadata",
		"title=TestSong",
		"-y",
		str(src),
	]
	if subprocess.run(cmd, capture_output=True, check=False).returncode != 0:
		pytest.skip(f"ffmpeg could not encode .{real_ext}")
	dst = tmp_path / f"renamed.{fake_ext}"
	shutil.copy(src, dst)
	assert detect_audio_format(dst) == expected_fmt
	audio = open_mutagen_file(dst)
	assert audio is not None
	assert audio.info.length > 0.1
