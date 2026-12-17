"""Pure-Python magic-byte audio format detection and header-aware Mutagen opener."""

from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

import mutagen
import mutagen.aac
import mutagen.aiff
import mutagen.asf
import mutagen.dsdiff
import mutagen.dsf
import mutagen.flac
import mutagen.monkeysaudio
import mutagen.mp3
import mutagen.mp4
import mutagen.oggopus
import mutagen.oggvorbis
import mutagen.trueaudio
import mutagen.wave
import mutagen.wavpack

AUDIO_EXTENSIONS: frozenset[str] = frozenset({
	"flac",
	"mp3",
	"mp2",
	"wav",
	"wave",
	"aiff",
	"aif",
	"aifc",
	"opus",
	"ogg",
	"oga",
	"m4a",
	"m4b",
	"aac",
	"wma",
	"asf",
	"ape",
	"tta",
	"wv",
	"dsf",
	"dff",
})

_ASF_HEADER_GUID = b"\x30\x26\xb2\x75\x8e\x66\xcf\x11\xa6\xd9\x00\xaa\x00\x62\xce\x6c"
_MP4_AUDIO_BRANDS = frozenset({
	b"M4A ",
	b"M4B ",
	b"M4P ",
	b"M4R ",
	b"isom",
	b"iso2",
	b"iso5",
	b"iso6",
	b"mp41",
	b"mp42",
	b"dash",
	b"3gp4",
	b"3gp5",
	b"3gp6",
	b"3g2a",
})
_MP4_NON_AUDIO_BRANDS = frozenset({
	b"qt  ",
	b"avif",
	b"avis",
	b"heic",
	b"heix",
	b"hevc",
	b"hevx",
	b"mif1",
	b"msf1",
	b"jp2 ",
	b"jpx ",
})
_MPEG_BITRATES = (
	# MPEG 1: layers I, II, III
	(
		(0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448),
		(0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
		(0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
	),
	# MPEG 2 & 2.5: layers I, II, III
	(
		(0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
		(0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
		(0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
	),
)
_MPEG_SAMPLE_RATES = (
	(11025, 12000, 8000),  # MPEG 2.5
	(0, 0, 0),  # reserved
	(22050, 24000, 16000),  # MPEG 2
	(44100, 48000, 32000),  # MPEG 1
)

_COMPATIBLE_EXTENSIONS: dict[str, frozenset[str]] = {
	"FLAC": frozenset({"FLAC"}),
	"MP3": frozenset({"MP3", "MP2", "MP1", "MPA"}),
	"WAV": frozenset({"WAV", "WAVE"}),
	"AIFF": frozenset({"AIFF", "AIF", "AIFC"}),
	"OGG": frozenset({"OGG", "OGA"}),
	"OPUS": frozenset({"OPUS", "OGG", "OGA"}),
	"M4A": frozenset({"M4A", "M4B", "M4P", "M4R", "MP4"}),
	"AAC": frozenset({"AAC"}),
	"WMA": frozenset({"WMA", "ASF"}),
	"APE": frozenset({"APE"}),
	"TTA": frozenset({"TTA"}),
	"WV": frozenset({"WV"}),
	"DSF": frozenset({"DSF"}),
	"DFF": frozenset({"DFF"}),
}

_PREFERRED_EXTENSIONS: dict[str, str] = {
	"FLAC": ".flac",
	"MP3": ".mp3",
	"WAV": ".wav",
	"AIFF": ".aiff",
	"OGG": ".ogg",
	"OPUS": ".opus",
	"M4A": ".m4a",
	"AAC": ".aac",
	"WMA": ".wma",
	"APE": ".ape",
	"TTA": ".tta",
	"WV": ".wv",
	"DSF": ".dsf",
	"DFF": ".dff",
}

_MUTAGEN_OPENERS: dict[str, Callable[[str | Path], mutagen.FileType]] = {
	"FLAC": mutagen.flac.FLAC,
	"MP3": mutagen.mp3.MP3,
	"M4A": mutagen.mp4.MP4,
	"OPUS": mutagen.oggopus.OggOpus,
	"OGG": mutagen.oggvorbis.OggVorbis,
	"WAV": mutagen.wave.WAVE,
	"AIFF": mutagen.aiff.AIFF,
	"WMA": mutagen.asf.ASF,
	"WV": mutagen.wavpack.WavPack,
	"APE": mutagen.monkeysaudio.MonkeysAudio,
	"TTA": mutagen.trueaudio.TrueAudio,
	"DSF": mutagen.dsf.DSF,
	"DFF": mutagen.dsdiff.DSDIFF,
	"AAC": mutagen.aac.AAC,
}

_MPG_PADDING_MAX = 65536
_MPG_ID3_SCAN_MAX = 4096


def format_matches_extension(detected: str, ext: str) -> bool:
	"""Return True if a filename extension is valid for the detected audio format."""
	normalized = ext.lstrip(".").upper()
	return normalized in _COMPATIBLE_EXTENSIONS.get(detected, frozenset({detected}))


def preferred_extension(detected: str) -> str:
	"""Return the canonical lowercase extension (with leading dot) for a detected format."""
	return _PREFERRED_EXTENSIONS.get(detected, f".{detected.lower()}")


def _skip_id3v2(stream: BinaryIO, file_size: int) -> int | None:
	"""Advance past up to 4 stacked ID3v2 headers; return offset or None if invalid/truncated."""
	offset = 0
	for _ in range(4):
		stream.seek(offset)
		hdr = stream.read(10)
		if len(hdr) < 10 or hdr[:3] != b"ID3":
			return offset
		if hdr[3] == 0xFF or hdr[4] == 0xFF or any(b & 0x80 for b in hdr[6:10]):
			return None
		size = (hdr[6] << 21) | (hdr[7] << 14) | (hdr[8] << 7) | hdr[9]
		footer = 10 if (hdr[3] >= 4 and (hdr[5] & 0x10)) else 0
		offset += 10 + size + footer
		if offset > file_size:
			return None
	return offset


def _mpeg_frame_bytes(header: bytes) -> int:
	"""Return MPEG audio frame length in bytes, 0 for free-format, or -1 if invalid."""
	if len(header) < 4 or header[0] != 0xFF or (header[1] & 0xE0) != 0xE0:
		return -1
	version = (header[1] >> 3) & 3
	layer = (header[1] >> 1) & 3  # 3=I, 2=II, 1=III
	bitrate_idx = header[2] >> 4
	rate_idx = (header[2] >> 2) & 3
	if version == 1 or layer == 0 or bitrate_idx == 15 or rate_idx == 3:
		return -1
	kbps = _MPEG_BITRATES[0 if version == 3 else 1][3 - layer][bitrate_idx]
	rate = _MPEG_SAMPLE_RATES[version][rate_idx]
	padding = (header[2] >> 1) & 1
	if kbps == 0:
		return 0
	if layer == 3:
		return (12 * kbps * 1000 // rate + padding) * 4
	if layer == 1 and version != 3:
		return 72 * kbps * 1000 // rate + padding
	return 144 * kbps * 1000 // rate + padding


def _verify_mpeg_at(
	stream: BinaryIO, pos: int, file_size: int, *, allow_single_frame: bool = False
) -> bool:
	"""Validate an MPEG frame at pos confirmed by a second frame (or EOF/footer after ID3v2)."""
	if pos + 4 > file_size:
		return False
	stream.seek(pos)
	hdr = stream.read(4)
	frame_len = _mpeg_frame_bytes(hdr)
	if frame_len <= 0 or pos + frame_len > file_size:
		return False
	next_pos = pos + frame_len
	if next_pos + 4 <= file_size:
		stream.seek(next_pos)
		nxt = stream.read(4)
		same_stream = (
			_mpeg_frame_bytes(nxt) > 0
			and (nxt[1] & 0xFE) == (hdr[1] & 0xFE)
			and (nxt[2] & 0x0C) == (hdr[2] & 0x0C)
		)
		return same_stream or (allow_single_frame and (nxt[:3] == b"TAG" or nxt == b"APET"))
	return allow_single_frame and next_pos == file_size


def _has_mpeg_frames(
	stream: BinaryIO, start: int, file_size: int, *, allow_single_frame: bool = False
) -> bool:
	"""Find and validate MPEG audio frames starting at start, skipping leading zero padding."""
	pos = start
	limit = min(file_size, start + _MPG_PADDING_MAX)
	stream.seek(start)
	while pos < limit:
		chunk = stream.read(min(4096, limit - pos))
		if not chunk:
			return False
		stripped = chunk.lstrip(b"\x00")
		if stripped:
			pos += len(chunk) - len(stripped)
			break
		pos += len(chunk)
	else:
		return False

	if _verify_mpeg_at(stream, pos, file_size, allow_single_frame=allow_single_frame):
		return True

	if allow_single_frame:
		scan_limit = min(file_size - 4, pos + _MPG_ID3_SCAN_MAX)
		if scan_limit > pos:
			stream.seek(pos)
			window = stream.read(scan_limit - pos + 4)
			idx = window.find(b"\xff", 1)
			while idx != -1 and idx <= scan_limit - pos:
				if _verify_mpeg_at(stream, pos + idx, file_size, allow_single_frame=False):
					return True
				idx = window.find(b"\xff", idx + 1)
	return False


def _adts_frame_bytes(header: bytes) -> int:
	"""Return ADTS AAC frame length in bytes, or -1 if header is not valid ADTS."""
	if len(header) < 7 or header[0] != 0xFF or (header[1] & 0xF6) != 0xF0:
		return -1
	if ((header[2] >> 2) & 0x0F) >= 13:
		return -1
	min_hdr = 7 if (header[1] & 0x01) else 9
	frame_len = ((header[3] & 0x03) << 11) | (header[4] << 3) | ((header[5] >> 5) & 0x07)
	return frame_len if frame_len >= min_hdr else -1


def _has_adts_frames(stream: BinaryIO, start: int, file_size: int) -> bool:
	"""Confirm two consecutive consistent ADTS AAC frames starting at start."""
	if start + 7 > file_size:
		return False
	stream.seek(start)
	hdr = stream.read(7)
	frame_len = _adts_frame_bytes(hdr)
	if frame_len <= 0 or start + frame_len + 7 > file_size:
		return False
	stream.seek(start + frame_len)
	nxt = stream.read(7)
	return (
		_adts_frame_bytes(nxt) > 0
		and (nxt[1] & 0x08) == (hdr[1] & 0x08)
		and (nxt[2] & 0xFC) == (hdr[2] & 0xFC)
	)


def detect_audio_format(filepath: str | Path) -> str | None:
	"""Detect an audio file's real format from header bytes, or return None if unrecognized."""
	try:
		with Path(filepath).open("rb") as f:
			f.seek(0, io.SEEK_END)
			file_size = f.tell()
			f.seek(0)
			header = f.read(64)
			if len(header) < 4:
				return None

			if header[:4] == b"fLaC":
				return "FLAC"
			if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE":
				return "WAV"
			if len(header) >= 12 and header[:4] == b"FORM" and header[8:12] in (b"AIFF", b"AIFC"):
				return "AIFF"
			if len(header) >= 28 and header[:4] == b"OggS":
				payload_offset = 27 + header[26]
				if payload_offset + 8 <= len(header):
					payload = header[payload_offset : payload_offset + 8]
				else:
					f.seek(payload_offset)
					payload = f.read(8)
				if payload.startswith(b"OpusHead"):
					return "OPUS"
				if payload.startswith(b"\x01vorbis"):
					return "OGG"
				return None
			if len(header) >= 16 and header[4:8] == b"ftyp":
				box_size = int.from_bytes(header[:4], "big")
				major = header[8:12]
				if (box_size == 0 or box_size >= 16) and major not in _MP4_NON_AUDIO_BRANDS:
					if major in _MP4_AUDIO_BRANDS:
						return "M4A"
					compat_end = min(len(header), box_size) if box_size else len(header)
					for offset in range(16, compat_end - 3, 4):
						if header[offset : offset + 4] in _MP4_AUDIO_BRANDS:
							return "M4A"
				return None
			if len(header) >= 16 and header[:16] == _ASF_HEADER_GUID:
				return "WMA"
			if header[:4] == b"MAC ":
				return "APE"
			if header[:4] in (b"TTA1", b"TTA2"):
				return "TTA"
			if header[:4] == b"wvpk":
				return "WV"
			if header[:4] == b"DSD ":
				return "DSF"
			if len(header) >= 16 and header[:4] == b"FRM8" and header[12:16] == b"DSD ":
				return "DFF"
			if header[:3] == b"ID3":
				audio_offset = _skip_id3v2(f, file_size)
				if audio_offset is None or audio_offset >= file_size:
					return None
				f.seek(audio_offset)
				after = f.read(16)
				if after[:4] == b"fLaC":
					return "FLAC"
				if after[:4] in (b"TTA1", b"TTA2"):
					return "TTA"
				if after[:4] == b"wvpk":
					return "WV"
				if _has_adts_frames(f, audio_offset, file_size):
					return "AAC"
				if _has_mpeg_frames(f, audio_offset, file_size, allow_single_frame=True):
					return "MP3"
				return None
			if header[0] in (0x00, 0xFF):
				if _has_mpeg_frames(f, 0, file_size):
					return "MP3"
				if header[0] == 0xFF and _has_adts_frames(f, 0, file_size):
					return "AAC"
	except OSError:
		return None
	return None


def open_mutagen_file(
	filepath: str | Path, detected_format: str | None = None
) -> mutagen.FileType | None:
	"""Open an audio file with Mutagen using its header-detected format."""
	fmt = detected_format if detected_format is not None else detect_audio_format(filepath)
	opener = _MUTAGEN_OPENERS.get(fmt) if fmt else None
	if opener is not None:
		return opener(filepath)
	return mutagen.File(filepath)
