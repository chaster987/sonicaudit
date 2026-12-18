"""Forensic audio analysis: fake lossless, upsampled Hi-Res, fake 24-bit, clipping, and FLAC MD5."""

from __future__ import annotations

import array
import functools
import math
import shutil
import struct
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from sonicaudit.magic import parse_wav_pcm_info, read_flac_streaminfo

LOSSLESS_FORMATS: frozenset[str] = frozenset({"FLAC", "WAV", "AIFF", "APE", "WV", "TTA", "ALAC"})

_FFT_SIZE = 2048
_CLIP_THRESHOLD_S32 = 2_147_200_000  # >= 99.986% full-scale in signed 32-bit PCM
_MIN_NONZERO_FOR_24BIT = 4096
_MAX_FRAMES_PER_TRACK = 18


@dataclass
class ForensicResult:
	"""Summary of forensic checks on a single lossless audio track."""

	spectral_evaluated: bool = False
	depth_evaluated: bool = False
	is_lossy_transcode: bool = False
	transcode_detail: str = ""
	is_upsampled_hires: bool = False
	upsample_detail: str = ""
	is_fake_24bit: bool = False
	fake_24bit_detail: str = ""
	clipped_runs: int = 0
	frames_analyzed: int = 0
	spectrum_points: list[tuple[int, float]] = field(default_factory=list)


def has_ffmpeg() -> bool:
	"""Return True if ffmpeg is available on PATH."""
	return shutil.which("ffmpeg") is not None


def has_flac_cli() -> bool:
	"""Return True if the reference flac CLI is available on PATH."""
	return shutil.which("flac") is not None


@functools.lru_cache(maxsize=4)
def _fft_tables(n: int) -> tuple[tuple[float, ...], tuple[int, ...], tuple[complex, ...]]:
	"""Precompute Hann window, bit-reversal permutation, and stage twiddle bases."""
	window = tuple(0.5 * (1.0 - math.cos(2.0 * math.pi * i / (n - 1))) for i in range(n))
	bits = n.bit_length() - 1
	bit_rev = tuple(int(f"{i:0{bits}b}"[::-1], 2) for i in range(n))
	twiddles: list[complex] = []
	length = 2
	while length <= n:
		ang = -2.0 * math.pi / length
		twiddles.append(complex(math.cos(ang), math.sin(ang)))
		length <<= 1
	return window, bit_rev, tuple(twiddles)


def _rfft_power(frame: list[float]) -> list[float]:
	"""Compute single-sided Hann-windowed power spectrum (normalized so 0 dBFS sine = 1.0)."""
	n = len(frame)
	window, bit_rev, twiddles = _fft_tables(n)
	a = [complex(frame[bit_rev[i]] * window[bit_rev[i]], 0.0) for i in range(n)]

	length = 2
	stage = 0
	while length <= n:
		wlen = twiddles[stage]
		half = length >> 1
		for i in range(0, n, length):
			w = 1.0 + 0.0j
			for k in range(half):
				u = a[i + k]
				v = a[i + k + half] * w
				a[i + k] = u + v
				a[i + k + half] = u - v
				w *= wlen
		length <<= 1
		stage += 1

	# Coherent gain of Hann window is N/2; full-scale sine splits across +/-f -> (N/4)^2
	norm = float((n // 4) ** 2)
	half_bins = (n // 2) + 1
	return [(a[k].real * a[k].real + a[k].imag * a[k].imag) / norm for k in range(half_bins)]


def _band_power_db(power: list[float], sample_rate: int, f_lo: float, f_hi: float) -> float:
	"""Return mean power (in dBFS) across frequency bins within [f_lo, f_hi]."""
	n_fft = (len(power) - 1) * 2
	bin_hz = sample_rate / n_fft
	lo = max(1, math.ceil(f_lo / bin_hz))
	hi = min(len(power) - 1, math.floor(f_hi / bin_hz))
	if hi < lo:
		return -140.0
	avg = sum(power[lo : hi + 1]) / (hi - lo + 1)
	if avg <= 1e-14:
		return -140.0
	return 10.0 * math.log10(avg)


def _sample_offsets(duration: float) -> list[tuple[float, float]]:
	"""Choose representative (start_sec, length_sec) windows inside a track."""
	if duration <= 0.0:
		return []
	if duration < 3.0:
		return [(0.0, duration)]
	if duration < 12.0:
		return [(duration * 0.2, min(2.0, duration * 0.6))]
	return [
		(duration * 0.20, 2.0),
		(duration * 0.50, 2.0),
		(duration * 0.75, 2.0),
	]


def _read_wav_pcm_slices(
	filepath: Path, offsets: list[tuple[float, float]]
) -> tuple[list[array.array[int]], int, int] | None:
	"""Read uncompressed 16/24/32-bit PCM WAV slices as separate MSB-aligned s32 buffers."""
	info = parse_wav_pcm_info(filepath)
	if info is None or info.audio_format != 1 or info.bits_per_sample not in (16, 24, 32):
		return None
	bps_bytes = info.bits_per_sample // 8
	frame_bytes = bps_bytes * info.channels
	if frame_bytes <= 0:
		return None

	slices: list[array.array[int]] = []
	try:
		with filepath.open("rb") as f:
			for start_s, dur_s in offsets:
				start_frame = int(start_s * info.sample_rate)
				byte_off = start_frame * frame_bytes
				if byte_off >= info.data_size:
					continue
				want_frames = int(dur_s * info.sample_rate)
				read_bytes = min(want_frames * frame_bytes, info.data_size - byte_off)
				read_bytes -= read_bytes % frame_bytes
				if read_bytes <= 0:
					continue
				f.seek(info.data_offset + byte_off)
				raw = f.read(read_bytes)
				usable = len(raw) - (len(raw) % frame_bytes)
				if usable <= 0:
					continue
				buf = array.array("i")
				if info.bits_per_sample == 16:
					count = usable // 2
					buf.extend(v << 16 for v in struct.unpack(f"<{count}h", raw[:usable]))
				elif info.bits_per_sample == 32:
					buf.frombytes(raw[:usable])
					if sys.byteorder != "little":
						buf.byteswap()
				elif info.bits_per_sample == 24:
					mv = memoryview(raw)
					for i in range(0, usable, 3):
						b0, b1, b2 = mv[i], mv[i + 1], mv[i + 2]
						val = (b0 << 8) | (b1 << 16) | (b2 << 24)
						if b2 & 0x80:
							val -= 0x100000000
						buf.append(val)
				if buf:
					slices.append(buf)
	except OSError:
		return None
	if not slices:
		return None
	return slices, info.sample_rate, info.channels


def _decode_ffmpeg_pcm_slices(
	filepath: Path,
	offsets: list[tuple[float, float]],
	sample_rate: int,
	channels: int,
) -> tuple[list[array.array[int]], int, int] | None:
	"""Decode short PCM windows via ffmpeg as separate native-channel MSB-aligned s32 buffers."""
	if channels <= 0:
		return None
	ffmpeg = shutil.which("ffmpeg")
	if not ffmpeg:
		return None

	slices: list[array.array[int]] = []
	frame_bytes = 4 * channels
	for start_s, dur_s in offsets:
		cmd = [
			ffmpeg,
			"-nostdin",
			"-v",
			"error",
			"-ss",
			f"{start_s:.3f}",
			"-t",
			f"{dur_s:.3f}",
			"-i",
			str(filepath),
			"-map",
			"0:a:0",
			"-vn",
			"-f",
			"s32le",
			"pipe:1",
		]
		try:
			proc = subprocess.run(cmd, capture_output=True, timeout=20, check=False)
		except (OSError, subprocess.TimeoutExpired):
			return None
		if proc.returncode != 0 or not proc.stdout:
			continue
		usable = len(proc.stdout) - (len(proc.stdout) % frame_bytes)
		if usable <= 0:
			continue
		buf = array.array("i")
		buf.frombytes(proc.stdout[:usable])
		if sys.byteorder != "little":
			buf.byteswap()
		slices.append(buf)

	if not slices:
		return None
	return slices, sample_rate, channels


def _count_clipping_runs(samples: Sequence[int], channels: int) -> int:
	"""Count distinct runs of >= 3 consecutive full-scale clipped samples per channel."""
	runs = 0
	ch = max(1, channels)
	for c in range(ch):
		streak = 0
		for v in samples[c::ch]:
			if v >= _CLIP_THRESHOLD_S32 or v <= -_CLIP_THRESHOLD_S32:
				streak += 1
			else:
				if streak >= 3:
					runs += 1
				streak = 0
		if streak >= 3:
			runs += 1
	return runs


def _check_fake_24bit(slices: Sequence[Sequence[int]]) -> tuple[bool, str] | None:
	"""Detect 16-bit PCM zero-padded inside a 24-bit container (MSB-aligned s32)."""
	non_zero = 0
	low8_nonzero = 0
	for samples in slices:
		for v in samples:
			if v != 0:
				non_zero += 1
				if (v >> 8) & 0xFF:
					low8_nonzero += 1
	if non_zero < _MIN_NONZERO_FOR_24BIT:
		return None
	ratio = low8_nonzero / non_zero
	if ratio < 0.001:
		pct = (1.0 - ratio) * 100.0
		return (
			True,
			f"Zero-padded 16-bit audio in a 24-bit container "
			f"({pct:.2f}% of non-silent samples have empty lower 8 bits).",
		)
	return False, ""


def _s32_to_mono_floats(samples: Sequence[int], channels: int) -> list[float]:
	"""Convert interleaved MSB-aligned s32 PCM to mono floats in [-1.0, 1.0]."""
	scale = 1.0 / 2147483648.0
	if channels <= 1:
		return [v * scale for v in samples]
	if channels == 2:
		inv = 0.5 * scale
		return [(samples[i] + samples[i + 1]) * inv for i in range(0, len(samples) - 1, 2)]
	inv = scale / channels
	total_frames = len(samples) // channels
	mono: list[float] = []
	for i in range(total_frames):
		base = i * channels
		mono.append(sum(samples[base : base + channels]) * inv)
	return mono


def _downsample_spectrum(
	avg_pwr: list[float], sample_rate: int, points: int = 160
) -> list[tuple[int, float]]:
	"""Downsample power spectrum into (freq_hz, power_db) pairs for compact UI visualization."""
	n_bins = len(avg_pwr)
	if n_bins <= 2 or sample_rate <= 0:
		return []
	n_fft = (n_bins - 1) * 2
	bin_hz = sample_rate / n_fft
	step = max(1, (n_bins - 1) // max(1, points))
	out: list[tuple[int, float]] = []
	for start in range(1, n_bins, step):
		end = min(n_bins, start + step)
		mean_p = sum(avg_pwr[start:end]) / (end - start)
		db = -140.0 if mean_p <= 1e-14 else round(10.0 * math.log10(mean_p), 2)
		mid_bin = (start + end - 1) * 0.5
		out.append((round(mid_bin * bin_hz), db))
	return out


def analyze_audio_forensics(
	filepath: str | Path,
	*,
	detected_format: str,
	sample_rate: int,
	channels: int,
	bits_per_sample: int,
	duration: float,
	include_spectrum: bool = False,
) -> ForensicResult | None:
	"""Run spectral cutoff, upsampled Hi-Res, fake 24-bit, and clipping forensics."""
	if detected_format not in LOSSLESS_FORMATS:
		return None
	if sample_rate < 44100 or duration < 3.0:
		return None

	path = Path(filepath)
	offsets = _sample_offsets(duration)
	if not offsets:
		return None

	decoded: tuple[list[array.array[int]], int, int] | None = None
	if detected_format == "WAV":
		decoded = _read_wav_pcm_slices(path, offsets)
	if decoded is None:
		decoded = _decode_ffmpeg_pcm_slices(path, offsets, sample_rate, channels)
	if decoded is None:
		return None

	slices, sr, ch = decoded
	result = ForensicResult()

	if bits_per_sample == 24:
		depth = _check_fake_24bit(slices)
		if depth is not None:
			result.depth_evaluated = True
			result.is_fake_24bit, result.fake_24bit_detail = depth

	result.clipped_runs = sum(_count_clipping_runs(s, ch) for s in slices)

	# Keep FFT windows strictly inside each slice so no frame ever crosses a slice boundary
	mono_slices = [_s32_to_mono_floats(s, ch) for s in slices]
	valid_slices = [m for m in mono_slices if len(m) >= _FFT_SIZE]
	if not valid_slices:
		return result

	accum = [0.0] * ((_FFT_SIZE // 2) + 1)
	active_frames = 0
	per_slice_budget = max(1, _MAX_FRAMES_PER_TRACK // len(valid_slices))
	extra_budget = _MAX_FRAMES_PER_TRACK - per_slice_budget * len(valid_slices)

	for s_idx, mono in enumerate(valid_slices):
		want = per_slice_budget + (1 if s_idx < extra_budget else 0)
		max_start = len(mono) - _FFT_SIZE
		frame_count = min(want, max(1, len(mono) // _FFT_SIZE))
		step = max(1, max_start // max(1, frame_count - 1)) if frame_count > 1 else 1
		for idx in range(frame_count):
			pos = min(max_start, idx * step)
			pwr = _rfft_power(mono[pos : pos + _FFT_SIZE])
			mid_db = _band_power_db(pwr, sr, 1000.0, 8000.0)
			if mid_db < -60.0:
				continue  # skip silent/quiet frames
			for b, val in enumerate(pwr):
				accum[b] += val
			active_frames += 1

	result.frames_analyzed = active_frames
	if active_frames < 3:
		return result

	avg_pwr = [v / active_frames for v in accum]
	if include_spectrum:
		result.spectrum_points = _downsample_spectrum(avg_pwr, sr)
	mid_db = _band_power_db(avg_pwr, sr, 1000.0, 8000.0)
	if mid_db < -48.0:
		return result

	result.spectral_evaluated = True
	# 1. Upsampled Hi-Res detection (W402) for >= 88.2 kHz tracks
	ultrasonic_db = -140.0
	if sr >= 88200:
		audible_hi = _band_power_db(avg_pwr, sr, 10000.0, 18000.0)
		ultra_hi_bound = min(sr * 0.45, 42000.0)
		ultrasonic_db = _band_power_db(avg_pwr, sr, 23500.0, ultra_hi_bound)
		drop = audible_hi - ultrasonic_db
		if audible_hi > -58.0 and ultrasonic_db < -82.0 and drop >= 30.0:
			result.is_upsampled_hires = True
			result.upsample_detail = (
				f"Likely upsampled Hi-Res ({sr / 1000:.1f} kHz file has sharp drop above CD band: "
				f"10-18 kHz avg {audible_hi:.1f} dB vs >23.5 kHz avg {ultrasonic_db:.1f} dB)."
			)

	# 2. Lossy transcode / fake lossless detection (W401)
	below_16 = _band_power_db(avg_pwr, sr, 13500.0, 15400.0)
	above_16 = _band_power_db(avg_pwr, sr, 16600.0, 19800.0)
	if below_16 > -60.0 and above_16 < -82.0 and (below_16 - above_16) >= 28.0:
		result.is_lossy_transcode = True
		result.transcode_detail = (
			f"Suspected lossy transcode (~16 kHz brickwall cutoff typical of ~128 kbps MP3: "
			f"13.5-15.4 kHz {below_16:.1f} dB vs 16.6-19.8 kHz {above_16:.1f} dB)."
		)
	else:
		below_20 = _band_power_db(avg_pwr, sr, 17000.0, 19000.0)
		above_20 = _band_power_db(avg_pwr, sr, 20600.0, 21800.0)
		ultra_ok = (sr < 88200) or (ultrasonic_db < -85.0)
		if ultra_ok and below_20 > -62.0 and above_20 < -85.0 and (below_20 - above_20) >= 26.0:
			result.is_lossy_transcode = True
			result.transcode_detail = (
				f"Suspected lossy transcode (~20 kHz brickwall cutoff typical of 256-320 kbps "
				f"MP3/AAC: 17-19 kHz {below_20:.1f} dB vs 20.6-21.8 kHz {above_20:.1f} dB)."
			)

	return result


def verify_flac_integrity(filepath: str | Path) -> tuple[str, str] | None:
	"""Verify FLAC stream decode integrity and embedded STREAMINFO MD5 checksum.

	Returns (finding_code, message) if an issue/notice is found, or None if valid.
	"""
	info = read_flac_streaminfo(filepath)
	if info is None:
		return ("I005", "Cannot read FLAC STREAMINFO.")
	rate, _channels, bps, samples, md5_bytes = info
	expected_hex = md5_bytes.hex()

	if md5_bytes == b"\x00" * 16:
		return (
			"I003",
			"FLAC STREAMINFO MD5 signature is unset (all zeros) — cannot verify PCM bit-integrity.",
		)

	flac_bin = shutil.which("flac")
	ffmpeg = shutil.which("ffmpeg")
	if not (flac_bin or ffmpeg):
		return ("I005", "FLAC verification unavailable. Install flac or ffmpeg.")

	pcm_codec = {8: "pcm_s8", 16: "pcm_s16le", 24: "pcm_s24le", 32: "pcm_s32le"}.get(bps)
	if flac_bin:
		cmd = [flac_bin, "-t", "--silent", "--", str(filepath)]
	elif pcm_codec:
		cmd = [
			ffmpeg,
			"-nostdin",
			"-v",
			"error",
			"-i",
			str(filepath),
			"-vn",
			"-c:a",
			pcm_codec,
			"-f",
			"md5",
			"-",
		]
	else:
		cmd = [
			ffmpeg,
			"-nostdin",
			"-v",
			"error",
			"-xerror",
			"-i",
			str(filepath),
			"-vn",
			"-f",
			"null",
			"-",
		]

	try:
		proc = subprocess.run(
			cmd,
			capture_output=True,
			encoding="utf-8",
			errors="replace",
			# Budget one second per ten seconds of audio, bounded for bad headers.
			timeout=max(60, min(1800, samples / rate / 10)),
			check=False,
		)
	except subprocess.TimeoutExpired:
		return ("I004", "FLAC verification timed out. Retry on faster storage.")
	except OSError as exc:
		return ("I005", f"Could not start FLAC verifier ({exc}).")

	message = proc.stderr.strip() or (proc.stdout.strip() if flac_bin else "")
	if proc.returncode != 0 or message:
		detail = message.splitlines()[0] if message else f"exit {proc.returncode}"
		lower = message.lower()
		if "md5" in lower and ("mismatch" in lower or "did not match" in lower):
			return ("E003", f"FLAC MD5 mismatch ({detail})")
		if any(marker in lower for marker in (
			"decoding error", "error while decoding", "error during decoding",
			"flac__stream_decoder_error", "crc mismatch", "invalid frame",
			"invalid residual", "lost sync", "invalid data found when processing input",
		)):
			return ("E003", f"FLAC stream decode error ({detail})")
		return ("I005", f"FLAC verification incomplete ({detail})")

	if flac_bin:
		return None
	if not pcm_codec:
		return ("I005", f"Decoded FLAC but cannot verify {bps}-bit MD5 with ffmpeg.")
	actual_hex = ""
	for line in proc.stdout.splitlines():
		if line.startswith("MD5="):
			actual_hex = line[4:].strip().lower()
			break
	if len(actual_hex) != 32 or any(c not in "0123456789abcdef" for c in actual_hex):
		return ("I005", "FLAC MD5 verification produced no valid checksum.")
	if actual_hex != expected_hex:
		return (
			"E003",
			f"FLAC MD5 mismatch (expected {expected_hex}, got {actual_hex}) — "
			"audio data may be corrupted.",
		)
	return None
