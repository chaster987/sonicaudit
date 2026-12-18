"""Music library health audit checks for audio files, metadata, artwork, and CUE sheets."""

from __future__ import annotations

import hashlib
import os
import re
import threading
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

import mutagen
from mutagen.asf import ASF
from mutagen.flac import FLAC
from mutagen.id3 import ID3
from mutagen.mp4 import MP4

from sonicaudit.forensics import LOSSLESS_FORMATS, analyze_audio_forensics, verify_flac_integrity
from sonicaudit.magic import (
	AUDIO_EXTENSIONS,
	detect_audio_format,
	detect_non_audio_or_drm,
	format_matches_extension,
	open_mutagen_file,
	parse_wav_pcm_info,
	preferred_extension,
)

COVER_FILENAMES: frozenset[str] = frozenset({
	"cover",
	"folder",
	"front",
	"album",
	"albumart",
	"albumartsmall",
	"artwork",
	"disc",
})
IMAGE_EXTENSIONS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"})
_CUE_FILE_RE = re.compile(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))\s+\S+', re.IGNORECASE)


class Severity(str, Enum):
	ERROR = "error"
	WARNING = "warning"
	INFO = "info"


SEVERITY_ORDER: dict[Severity, int] = {
	Severity.ERROR: 0,
	Severity.WARNING: 1,
	Severity.INFO: 2,
}


@dataclass(frozen=True)
class SourceStamp:
	device: int
	inode: int
	size: int
	mtime: int
	ctime: int
	digest: bytes | None

	@classmethod
	def capture(cls, stat: os.stat_result, raw: bytes | None = None) -> SourceStamp:
		# CUE conversion rewrites content. Renames only need identity and format checks.
		return cls(
			stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns,
			hashlib.sha256(raw).digest() if raw is not None else None,
		)


@dataclass
class Finding:
	code: str
	severity: Severity
	path: str
	message: str
	fix_hint: str = ""
	fix_action: dict[str, Any] | None = None
	source_stamp: SourceStamp | None = field(default=None, repr=False)

	def to_dict(self) -> dict[str, Any]:
		data = asdict(self)
		data.pop("source_stamp")
		data["severity"] = self.severity.value
		return data


@dataclass
class AuditOptions:
	max_art_kb: int = 2048
	min_severity: Severity = Severity.INFO
	check_replaygain: bool = True
	check_artwork: bool = True
	check_cue: bool = True
	spectral: bool = False
	verify_md5: bool = False
	workers: int = 0


@dataclass
class AuditReport:
	root: str
	audio_files_scanned: int = 0
	cue_files_scanned: int = 0
	findings: list[Finding] = field(default_factory=list)

	@property
	def error_count(self) -> int:
		return sum(1 for f in self.findings if f.severity is Severity.ERROR)

	@property
	def warning_count(self) -> int:
		return sum(1 for f in self.findings if f.severity is Severity.WARNING)

	@property
	def info_count(self) -> int:
		return sum(1 for f in self.findings if f.severity is Severity.INFO)

	def to_dict(self) -> dict[str, Any]:
		return {
			"root": self.root,
			"audio_files_scanned": self.audio_files_scanned,
			"cue_files_scanned": self.cue_files_scanned,
			"summary": {
				"errors": self.error_count,
				"warnings": self.warning_count,
				"info": self.info_count,
				"total": len(self.findings),
			},
			"findings": [f.to_dict() for f in self.findings],
		}


def _first_text(value: Any) -> str:
	if value is None:
		return ""
	if isinstance(value, (list, tuple)):
		if not value:
			return ""
		value = value[0]
	if hasattr(value, "text"):
		text = value.text
		if isinstance(text, (list, tuple)):
			return str(text[0]).strip() if text else ""
		return str(text).strip()
	if isinstance(value, bytes):
		return value.decode("utf-8", errors="replace").strip()
	return str(value).strip()


def _tag_keys(tags: Any) -> list[Any]:
	"""Return tag keys safely (mutagen VCommentDict/ASFTags inherit list of tuples)."""
	return list(tags.keys())


def _extract_tags(audio: mutagen.FileType) -> dict[str, str]:
	"""Extract normalized title, artist, album, album_artist, and replaygain presence."""
	tags = getattr(audio, "tags", None)
	result = {"title": "", "artist": "", "album": "", "album_artist": "", "has_rg": ""}
	if tags is None:
		return result

	if isinstance(tags, ID3):
		result["title"] = _first_text(tags.get("TIT2"))
		result["artist"] = _first_text(tags.get("TPE1"))
		result["album"] = _first_text(tags.get("TALB"))
		result["album_artist"] = _first_text(tags.get("TPE2"))
		for frame in tags.getall("TXXX"):
			desc = (getattr(frame, "desc", "") or "").lower()
			if desc in ("replaygain_track_gain", "replaygain_album_gain", "r128_track_gain"):
				result["has_rg"] = "1"
				break
		if not result["has_rg"] and (tags.getall("RVA2") or tags.getall("RVAD")):
			result["has_rg"] = "1"
		return result

	if isinstance(audio, MP4):
		result["title"] = _first_text(tags.get("\xa9nam"))
		result["artist"] = _first_text(tags.get("\xa9ART"))
		result["album"] = _first_text(tags.get("\xa9alb"))
		result["album_artist"] = _first_text(tags.get("aART"))
		for key in _tag_keys(tags):
			low = str(key).lower()
			if "replaygain_track_gain" in low or "replaygain_album_gain" in low:
				result["has_rg"] = "1"
				break
		return result

	if isinstance(audio, ASF):
		result["title"] = _first_text(tags.get("Title"))
		result["artist"] = _first_text(tags.get("Author"))
		result["album"] = _first_text(tags.get("WM/AlbumTitle"))
		result["album_artist"] = _first_text(tags.get("WM/AlbumArtist"))
		for key in _tag_keys(tags):
			if "replaygain" in str(key).lower():
				result["has_rg"] = "1"
				break
		return result

	# Vorbis comments (FLAC, Ogg, Opus) and APEv2 (WV, APE, TTA)
	lower_map: dict[str, Any] = {}
	for key in _tag_keys(tags):
		lower_map[str(key).lower()] = tags[key]
	result["title"] = _first_text(lower_map.get("title"))
	result["artist"] = _first_text(lower_map.get("artist"))
	result["album"] = _first_text(lower_map.get("album"))
	result["album_artist"] = _first_text(
		lower_map.get("albumartist") or lower_map.get("album artist")
	)
	for rg_key in ("replaygain_track_gain", "replaygain_album_gain", "r128_track_gain"):
		if lower_map.get(rg_key):
			result["has_rg"] = "1"
			break
	return result


def _embedded_art_sizes(audio: mutagen.FileType) -> list[int]:
	"""Return byte sizes of all embedded cover pictures in audio."""
	sizes: list[int] = []
	if isinstance(audio, FLAC):
		sizes.extend(len(pic.data) for pic in audio.pictures)
	tags = getattr(audio, "tags", None)
	if tags is None:
		return sizes
	if isinstance(tags, ID3):
		sizes.extend(len(frame.data) for frame in tags.getall("APIC"))
	elif isinstance(audio, MP4):
		for cover in tags.get("covr", []):
			sizes.append(len(bytes(cover)))
	elif isinstance(audio, ASF):
		for pic in tags.get("WM/Picture", []):
			raw = getattr(pic, "value", b"")
			if isinstance(raw, (bytes, bytearray)):
				sizes.append(len(raw))
	else:
		# Vorbis metadata_block_picture (base64) or APE Cover Art
		for key in _tag_keys(tags):
			low = str(key).lower()
			if low == "metadata_block_picture":
				vals = tags[key]
				if isinstance(vals, list):
					for v in vals:
						# Base64 encodes 3 bytes into 4 chars
						sizes.append((len(str(v)) * 3) // 4)
			elif low.startswith("cover art"):
				val = tags[key]
				raw = getattr(val, "value", val)
				if isinstance(raw, (bytes, bytearray)):
					sizes.append(len(raw))
	return sizes


def _has_folder_artwork(directory: Path, dir_entries: list[str]) -> bool:
	for name in dir_entries:
		p = Path(name)
		if p.suffix.lower() in IMAGE_EXTENSIONS and p.stem.lower() in COVER_FILENAMES:
			return True
	return False


def _score_decoded_cue(text: str, enc: str) -> int:
	"""Score how plausible decoded CUE text is for a candidate legacy encoding."""
	score = 0
	non_ascii_run = 0
	for ch in text:
		cp = ord(ch)
		if cp < 0x80:
			non_ascii_run = 0
			if cp < 0x20 and ch not in ("\r", "\n", "\t"):
				score -= 50
			continue
		non_ascii_run += 1
		if 0x7F <= cp <= 0x9F or 0xE000 <= cp <= 0xF8FF or cp == 0xFFFD:
			score -= 80
		elif 0xFF61 <= cp <= 0xFF9F:  # halfwidth katakana (very common mojibake in cp932)
			score -= 30
		elif 0x3040 <= cp <= 0x30FF:  # hiragana + fullwidth katakana
			score += 45 if enc == "cp932" else -15
		elif 0x4E00 <= cp <= 0x9FFF:  # CJK unified ideographs (2 bytes each)
			if enc == "gb18030":
				try:
					ch.encode("gb2312")
					score += 28  # common Simplified Chinese (GB2312 range 0xB0-0xF7)
				except UnicodeEncodeError:
					score -= 5  # rare GBK extension (often Shift-JIS 0x81-0x9F misdecoded)
			elif enc == "cp932":
				# JIS Level-1 common kanji use lead bytes 0x88-0x9F; 0xE0+ overlaps CP1252 à-ÿ
				raw_ch = ch.encode("cp932")
				score += 22 if raw_ch[0] < 0xE0 else -5
			else:
				score -= 20
		elif 0x3000 <= cp <= 0x303F or 0xFF01 <= cp <= 0xFF5E:  # CJK punctuation / fullwidth
			score += 18 if enc in ("gb18030", "cp932") else -10
		elif 0x00C0 <= cp <= 0x00FF and cp not in (0x00D7, 0x00F7) and ch.isalpha():
			if enc == "cp1252":
				# Real European text rarely has consecutive non-ASCII bytes; CJK pairs always do
				score += 12 if non_ascii_run == 1 else -25
			else:
				score -= 10
		elif cp in (0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026):
			score += 12 if enc == "cp1252" else -5
		else:
			score -= 15
	return score


def _detect_cue_encoding(raw: bytes) -> tuple[str | None, str, bool]:
	"""Return (legacy_encoding_or_None, decoded_text, confident_for_autofix)."""
	if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
		return "utf-16", raw.decode("utf-16", errors="replace"), True
	try:
		return None, raw.decode("utf-8-sig"), True
	except UnicodeDecodeError:
		pass

	candidates: list[tuple[int, str, str]] = []
	for enc in ("gb18030", "cp932", "cp1252"):
		try:
			decoded = raw.decode(enc)
		except UnicodeDecodeError:
			continue
		candidates.append((_score_decoded_cue(decoded, enc), enc, decoded))

	if not candidates:
		return "latin-1", raw.decode("latin-1"), False

	candidates.sort(key=lambda item: item[0], reverse=True)
	best_score, best_enc, best_text = candidates[0]
	second_score = candidates[1][0] if len(candidates) > 1 else -10**9
	confident = best_score > 0 and (best_score - second_score) >= 5
	return best_enc, best_text, confident


def _audit_cue_file(cue_path: Path, dir_entries: list[str]) -> list[Finding]:
	findings: list[Finding] = []
	try:
		stat = cue_path.stat()
		raw = cue_path.read_bytes()
	except OSError as exc:
		findings.append(
			Finding(
				code="E002",
				severity=Severity.ERROR,
				path=str(cue_path),
				message=f"Could not read CUE sheet: {exc}",
			)
		)
		return findings

	legacy_enc, text, confident = _detect_cue_encoding(raw)
	if legacy_enc is not None:
		fix_action = {"type": "convert_cue_utf8", "encoding": legacy_enc} if confident else None
		fix_hint = (
			"Run with --fix to convert CUE sheet to UTF-8."
			if confident
			else "Encoding could not be determined unambiguously; convert to UTF-8 manually."
		)
		findings.append(
			Finding(
				code="W302",
				severity=Severity.WARNING,
				path=str(cue_path),
				message=f"CUE sheet uses non-UTF-8 encoding ({legacy_enc}); may cause mojibake.",
				fix_hint=fix_hint,
				fix_action=fix_action,
				source_stamp=SourceStamp.capture(stat, raw) if confident else None,
			)
		)

	lower_lookup = {name.lower(): name for name in dir_entries}
	for line in text.splitlines():
		match = _CUE_FILE_RE.match(line)
		if not match:
			continue
		ref_name = match.group(1) or match.group(2) or ""
		ref_path = cue_path.parent / ref_name
		if not ref_path.is_file():
			hint = ""
			alt = lower_lookup.get(Path(ref_name).name.lower())
			if alt and alt != ref_name:
				hint = f"Did you mean '{alt}' (case mismatch)?"
			findings.append(
				Finding(
					code="E301",
					severity=Severity.ERROR,
					path=str(cue_path),
					message=f"CUE references missing audio file: '{ref_name}'",
					fix_hint=hint,
				)
			)
	return findings


def _append_forensic_findings(
	findings: list[Finding],
	filepath: Path,
	*,
	detected_format: str,
	sample_rate: int,
	channels: int,
	bits_per_sample: int,
	duration: float,
) -> None:
	"""Run optional spectral/bit-depth/clipping forensics and append any findings."""
	res = analyze_audio_forensics(
		filepath,
		detected_format=detected_format,
		sample_rate=sample_rate,
		channels=channels,
		bits_per_sample=bits_per_sample,
		duration=duration,
	)
	if detected_format not in LOSSLESS_FORMATS:
		return
	if res is None or not res.spectral_evaluated:
		message = (
			"Spectral analysis unavailable. Check the decoder and ffmpeg installation."
			if res is None and sample_rate >= 44100 and duration >= 3
			else "Insufficient audio for spectral analysis."
		)
		findings.append(Finding("I006", Severity.INFO, str(filepath), message))
	if res is None:
		return
	if res.is_lossy_transcode:
		findings.append(
			Finding(
				code="W401",
				severity=Severity.WARNING,
				path=str(filepath),
				message=res.transcode_detail,
				fix_hint="Verify original source — file appears transcoded from a lossy format.",
			)
		)
	if res.is_upsampled_hires:
		findings.append(
			Finding(
				code="W402",
				severity=Severity.WARNING,
				path=str(filepath),
				message=res.upsample_detail,
				fix_hint=(
					"High sample rate carries no musical content above CD Nyquist (22.05 kHz)."
				),
			)
		)
	if res.is_fake_24bit:
		findings.append(
			Finding(
				code="W403",
				severity=Severity.WARNING,
				path=str(filepath),
				message=res.fake_24bit_detail,
				fix_hint="Re-encoding as 16-bit FLAC saves ~30-40% storage with zero quality loss.",
			)
		)
	if res.clipped_runs >= 20:
		findings.append(
			Finding(
				code="W404",
				severity=Severity.WARNING,
				path=str(filepath),
				message=(
					f"Heavy digital clipping detected ({res.clipped_runs} clipped runs of "
					f">=3 full-scale samples in sampled slices)."
				),
				fix_hint="Check ReplayGain headroom or seek a better dynamic-range master.",
			)
		)


def _audit_audio_file(
	filepath: Path,
	dirpath: Path,
	has_folder_art: bool,
	opts: AuditOptions,
	max_art_bytes: int,
) -> tuple[list[Finding], tuple[Path, str, str] | None]:
	"""Audit a single audio file; returns (findings, optional (dirpath, album_key, artist))."""
	findings: list[Finding] = []
	ext = filepath.suffix.lstrip(".").lower()

	try:
		stat = filepath.stat()
		size = stat.st_size
	except OSError as exc:
		findings.append(
			Finding(
				code="E002",
				severity=Severity.ERROR,
				path=str(filepath),
				message=f"Cannot read/stat audio file (possible disk or filesystem error): {exc}",
			)
		)
		return findings, None

	if size == 0:
		findings.append(
			Finding(
				code="E001",
				severity=Severity.ERROR,
				path=str(filepath),
				message="Empty (0-byte) audio file.",
			)
		)
		return findings, None

	detected = detect_audio_format(filepath)
	if detected is None:
		non_audio = detect_non_audio_or_drm(filepath)
		if non_audio is not None:
			kind, desc = non_audio
			findings.append(
				Finding(
					code="E004",
					severity=Severity.ERROR,
					path=str(filepath),
					message=f"Not a standard audio stream ({kind}): {desc}.",
					fix_hint=(
						"Rename or extract if archive, or obtain an unencrypted lossless copy "
						"for standard Hi-Fi playback."
					),
				)
			)
			return findings, None

	if detected and not format_matches_extension(detected, ext):
		target_ext = preferred_extension(detected)
		findings.append(
			Finding(
				code="W001",
				severity=Severity.WARNING,
				path=str(filepath),
				message=f"Extension is '.{ext}' but file header is {detected}.",
				fix_hint=f"Run with --fix to rename to '*{target_ext}'.",
				source_stamp=SourceStamp.capture(stat),
				fix_action={"type": "rename_ext", "target_ext": target_ext},
			)
		)

	try:
		audio = open_mutagen_file(filepath, detected)
	except Exception as exc:
		if detected == "WAV":
			wav_info = parse_wav_pcm_info(filepath)
			if wav_info is not None:
				findings.append(
					Finding(
						code="W003",
						severity=Severity.WARNING,
						path=str(filepath),
						message=(
							f"Valid WAV PCM stream ({wav_info.bits_per_sample}-bit / "
							f"{wav_info.sample_rate / 1000:.1f} kHz / {wav_info.channels}ch, "
							f"{wav_info.duration:.1f}s), but embedded metadata chunk is "
							f"malformed ({type(exc).__name__}: {exc})."
						),
						fix_hint=(
							"Re-muxing or stripping the malformed ID3 chunk restores metadata."
						),
					)
				)
				if opts.spectral:
					_append_forensic_findings(
						findings,
						filepath,
						detected_format="WAV",
						sample_rate=wav_info.sample_rate,
						channels=wav_info.channels,
						bits_per_sample=wav_info.bits_per_sample,
						duration=wav_info.duration,
					)
				return findings, None
		findings.append(
			Finding(
				code="E002",
				severity=Severity.ERROR,
				path=str(filepath),
				message=f"Corrupt or unreadable audio stream ({type(exc).__name__}: {exc})",
			)
		)
		return findings, None

	if audio is None:
		findings.append(
			Finding(
				code="E002",
				severity=Severity.ERROR,
				path=str(filepath),
				message="Unrecognized or truncated audio file (Mutagen returned None).",
			)
		)
		return findings, None

	info = getattr(audio, "info", None)
	length = float(getattr(info, "length", 0.0) or 0.0)
	if length <= 0.0:
		findings.append(
			Finding(
				code="W002",
				severity=Severity.WARNING,
				path=str(filepath),
				message="Audio duration is 0 seconds (possibly truncated).",
			)
		)

	tags = _extract_tags(audio)
	missing = [k for k in ("title", "artist", "album") if not tags[k]]
	if missing:
		findings.append(
			Finding(
				code="W101",
				severity=Severity.WARNING,
				path=str(filepath),
				message=f"Missing essential tag(s): {', '.join(missing)}.",
			)
		)

	album_entry: tuple[Path, str, str] | None = None
	effective_aa = tags["album_artist"] or tags["artist"]
	album_key = tags["album"].strip().lower()
	if album_key:
		album_entry = (dirpath, album_key, effective_aa)

	if opts.check_replaygain and not tags["has_rg"]:
		findings.append(
			Finding(
				code="I101",
				severity=Severity.INFO,
				path=str(filepath),
				message="Missing ReplayGain tags.",
			)
		)

	if opts.check_artwork:
		art_sizes = _embedded_art_sizes(audio)
		oversized = [sz for sz in art_sizes if sz > max_art_bytes]
		if oversized:
			kb = (max(oversized) + 1023) // 1024
			findings.append(
				Finding(
					code="W201",
					severity=Severity.WARNING,
					path=str(filepath),
					message=f"Oversized embedded cover art ({kb} KB > {opts.max_art_kb} KB).",
				)
			)
		elif not art_sizes and not has_folder_art:
			findings.append(
				Finding(
					code="I201",
					severity=Severity.INFO,
					path=str(filepath),
					message="No embedded cover art and no folder cover image found.",
				)
			)

	if opts.verify_md5 and detected == "FLAC":
		md5_res = verify_flac_integrity(filepath)
		if md5_res is not None:
			code, msg = md5_res
			findings.append(
				Finding(
					code=code,
					severity=Severity.ERROR if code == "E003" else Severity.INFO,
					path=str(filepath),
					message=msg,
				)
			)

	if opts.spectral and detected:
		codec = str(getattr(info, "codec", "") or "").lower()
		fmt_for_forensics = "ALAC" if (detected == "M4A" and codec.startswith("alac")) else detected
		sr = int(getattr(info, "sample_rate", 0) or 0)
		ch = int(getattr(info, "channels", 0) or 0)
		bps = int(getattr(info, "bits_per_sample", 0) or 0)
		_append_forensic_findings(
			findings,
			filepath,
			detected_format=fmt_for_forensics,
			sample_rate=sr,
			channels=ch,
			bits_per_sample=bps,
			duration=length,
		)

	return findings, album_entry


def audit_directory(
	root: str | Path,
	options: AuditOptions | None = None,
	*,
	progress_callback: Callable[[int, int], None] | None = None,
	cancel_event: threading.Event | None = None,
) -> AuditReport:
	"""Recursively audit a music library directory and return a structured AuditReport."""
	opts = options or AuditOptions()
	root_path = Path(root).resolve()
	report = AuditReport(root=str(root_path))

	all_findings: list[Finding] = []
	album_artists_by_album: dict[tuple[Path, str], set[str]] = defaultdict(set)
	track_count_by_album: dict[tuple[Path, str], int] = defaultdict(int)
	max_art_bytes = opts.max_art_kb * 1024

	audio_tasks: list[tuple[Path, Path, bool]] = []
	cue_tasks: list[tuple[Path, list[str]]] = []

	def cancelled() -> bool:
		return cancel_event is not None and cancel_event.is_set()

	if cancelled():
		return report
	for dirpath_str, dirnames, filenames in os.walk(root_path):
		if cancelled():
			return report
		dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
		filenames = sorted(filenames)
		dirpath = Path(dirpath_str)
		has_folder_art = _has_folder_artwork(dirpath, filenames)

		for name in filenames:
			if cancelled():
				return report
			if name.startswith("._"):
				continue
			filepath = dirpath / name
			ext = filepath.suffix.lstrip(".").lower()

			if ext == "cue" and opts.check_cue:
				cue_tasks.append((filepath, filenames))
				continue

			if ext in AUDIO_EXTENSIONS:
				audio_tasks.append((filepath, dirpath, has_folder_art))

	for cue_path, dir_filenames in cue_tasks:
		if cancelled():
			break
		all_findings.extend(_audit_cue_file(cue_path, dir_filenames))
		report.cue_files_scanned += 1

	total_audio = len(audio_tasks)
	effective_workers = opts.workers if opts.workers > 0 else min(8, os.cpu_count() or 4)
	done = 0

	def _record(
		file_findings: list[Finding], album_entry: tuple[Path, str, str] | None
	) -> None:
		nonlocal done
		all_findings.extend(file_findings)
		if album_entry is not None:
			adir, akey, aa = album_entry
			track_count_by_album[(adir, akey)] += 1
			if aa:
				album_artists_by_album[(adir, akey)].add(aa)
		done += 1
		if progress_callback is not None:
			progress_callback(done, total_audio)

	def _unexpected_error_finding(filepath: Path, exc: Exception) -> list[Finding]:
		return [
			Finding(
				code="E002",
				severity=Severity.ERROR,
				path=str(filepath),
				message=f"Unexpected error while auditing file ({type(exc).__name__}: {exc})",
			)
		]

	def audit_one(task: tuple[Path, Path, bool]):
		if cancelled():
			return [], None
		try:
			return _audit_audio_file(*task, opts, max_art_bytes)
		except Exception as exc:
			return _unexpected_error_finding(task[0], exc), None

	if effective_workers <= 1 or total_audio <= 1:
		for task in audio_tasks:
			if cancelled():
				break
			_record(*audit_one(task))
	elif not cancelled():
		pool = ThreadPoolExecutor(max_workers=effective_workers)
		pending = set()
		tasks = iter(audio_tasks)
		try:
			while not cancelled():
				while len(pending) < 2 * effective_workers and not cancelled():
					task = next(tasks, None)
					if task is None:
						break
					pending.add(pool.submit(audit_one, task))
				if not pending:
					break
				ready, pending = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
				for future in ready:
					if cancelled():
						break
					_record(*future.result())
		finally:
			pool.shutdown(wait=False, cancel_futures=True)

	report.audio_files_scanned = done
	# Album-folder consistency checks (W102), scoped per (folder, album) to avoid singles folders
	for (dirpath, _album_key), artists in sorted(album_artists_by_album.items()):
		if track_count_by_album[(dirpath, _album_key)] >= 2 and len(artists) > 1:
			sample = ", ".join(sorted(artists)[:4])
			extra = f" (+{len(artists) - 4} more)" if len(artists) > 4 else ""
			all_findings.append(
				Finding(
					code="W102",
					severity=Severity.WARNING,
					path=str(dirpath),
					message=(
						f"Inconsistent AlbumArtist/Artist across tracks in album folder "
						f"(may split album): {sample}{extra}."
					),
					fix_hint=(
						"Set a unified AlbumArtist tag (e.g. 'Various Artists') for this folder."
					),
				)
			)

	min_rank = SEVERITY_ORDER[opts.min_severity]
	report.findings = [f for f in all_findings if SEVERITY_ORDER[f.severity] <= min_rank]
	report.findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.path, f.code))
	return report
