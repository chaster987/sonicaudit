"""Tests for v0.2.0 forensics: DRM/archive detection, WAV tolerance, spectral, MD5, concurrency."""

from __future__ import annotations

import math
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from sonicaudit.checks import AuditOptions, audit_directory
from sonicaudit.cli import main
from sonicaudit.forensics import analyze_audio_forensics, verify_flac_integrity
from sonicaudit.magic import _KGM_MAGIC, detect_non_audio_or_drm, parse_wav_pcm_info


def _write_pcm_wav(
	path: Path,
	samples_float: list[float],
	*,
	sample_rate: int = 44100,
	bits_per_sample: int = 16,
	zero_pad_24: bool = False,
	prepend_bad_id3: bool = False,
) -> Path:
	"""Write a mono 16-bit or 24-bit uncompressed PCM WAV file from normalized float samples."""
	raw = bytearray()
	if bits_per_sample == 16:
		for x in samples_float:
			v = max(-32768, min(32767, round(x * 32767.0)))
			raw.extend(struct.pack("<h", v))
		block_align = 2
	elif bits_per_sample == 24:
		for x in samples_float:
			if zero_pad_24:
				v16 = max(-32768, min(32767, round(x * 32767.0)))
				v24 = v16 << 8
			else:
				v24 = max(-8388608, min(8388607, round(x * 8388607.0)))
			raw.extend(v24.to_bytes(4, "little", signed=True)[:3])
		block_align = 3
	else:
		raise ValueError(bits_per_sample)

	fmt = b"fmt " + struct.pack(
		"<IHHIIHH",
		16,
		1,
		1,
		sample_rate,
		sample_rate * block_align,
		block_align,
		bits_per_sample,
	)
	data = b"data" + struct.pack("<I", len(raw)) + bytes(raw)
	extra = b""
	if prepend_bad_id3:
		# Non-standard ID3v2.3 header with flag 0x10 that makes mutagen.wave.WAVE raise
		id3_payload = b"ID3\x03\x00\x10\x00\x00\x00\x0a" + b"\x00" * 10
		extra = b"id3 " + struct.pack("<I", len(id3_payload)) + id3_payload

	body = b"WAVE" + extra + fmt + data
	path.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)
	return path


def _synth_multitone(
	freqs: list[float], *, sample_rate: int = 44100, duration: float = 4.0, amp: float = 0.08
) -> list[float]:
	"""Generate deterministic sum-of-sines test signal."""
	n = int(sample_rate * duration)
	two_pi_over_sr = 2.0 * math.pi / sample_rate
	out = [0.0] * n
	for f in freqs:
		w = two_pi_over_sr * f
		for i in range(n):
			out[i] += amp * math.sin(w * i)
	return out


def test_drm_and_disguised_containers_detected(tmp_path: Path) -> None:
	zip_fake = tmp_path / "album.flac"
	zip_fake.write_bytes(b"PK\x03\x04" + b"\x00" * 60)

	qmc_fake = tmp_path / "song.mflac0.flac"
	qmc_fake.write_bytes(b"\xaa" * 64 + b"2,002uRlkA0MRWGW" + (26).to_bytes(4, "big") + b"STag")

	ncm_fake = tmp_path / "track.flac"
	ncm_fake.write_bytes(b"CTENFDAM" + b"\x00" * 40)

	kgm_fake = tmp_path / "kugou.flac"
	kgm_fake.write_bytes(_KGM_MAGIC + b"\x00" * 40)

	html_fake = tmp_path / "broken.mp3"
	html_fake.write_bytes(b"<!DOCTYPE html><html><body>404 Not Found</body></html>")

	assert detect_non_audio_or_drm(zip_fake)[0] == "ZIP"  # type: ignore[index]
	assert detect_non_audio_or_drm(qmc_fake)[0] == "DRM_QMC"  # type: ignore[index]
	assert detect_non_audio_or_drm(ncm_fake)[0] == "DRM_NCM"  # type: ignore[index]
	assert detect_non_audio_or_drm(kgm_fake)[0] == "DRM_KGM"  # type: ignore[index]
	assert detect_non_audio_or_drm(html_fake)[0] == "HTML"  # type: ignore[index]

	report = audit_directory(tmp_path)
	e004 = [f for f in report.findings if f.code == "E004"]
	assert len(e004) == 5
	assert not [f for f in report.findings if f.code == "E002"]
	assert main(["identify", str(qmc_fake)]) == 1


def test_wav_with_malformed_id3_chunk_reports_w003_not_e002(tmp_path: Path) -> None:
	sig = _synth_multitone([1000, 5000, 12000, 18000, 21000], sample_rate=44100, duration=4.0)
	wav_path = _write_pcm_wav(
		tmp_path / "interstellar.wav",
		sig,
		sample_rate=44100,
		bits_per_sample=24,
		zero_pad_24=True,
		prepend_bad_id3=True,
	)
	info = parse_wav_pcm_info(wav_path)
	assert info is not None
	assert info.sample_rate == 44100
	assert info.bits_per_sample == 24
	assert info.duration == pytest.approx(4.0, abs=0.05)

	report = audit_directory(tmp_path, AuditOptions(spectral=True))
	codes = {f.code for f in report.findings}
	assert "W003" in codes
	assert "W403" in codes  # spectral still ran on the valid PCM stream!
	assert "E002" not in codes


def test_spectral_fake_lossless_and_true_lossless(tmp_path: Path) -> None:
	# 1. Fake lossless: strong energy up to 15 kHz, dead silence above 16 kHz
	fake_sig = _synth_multitone(
		[1500, 4000, 8000, 12000, 14000, 14800, 15200], sample_rate=44100, duration=4.0
	)
	fake_wav = _write_pcm_wav(tmp_path / "fake_128k.wav", fake_sig, sample_rate=44100)
	res_fake = analyze_audio_forensics(
		fake_wav,
		detected_format="WAV",
		sample_rate=44100,
		channels=1,
		bits_per_sample=16,
		duration=4.0,
	)
	assert res_fake is not None
	assert res_fake.is_lossy_transcode is True

	# 2. True lossless: rich harmonics all the way to 21.4 kHz
	true_sig = _synth_multitone(
		[1500, 4000, 8000, 14500, 17500, 19500, 21000, 21400], sample_rate=44100, duration=4.0
	)
	true_wav = _write_pcm_wav(tmp_path / "true_cd.wav", true_sig, sample_rate=44100)
	res_true = analyze_audio_forensics(
		true_wav,
		detected_format="WAV",
		sample_rate=44100,
		channels=1,
		bits_per_sample=16,
		duration=4.0,
	)
	assert res_true is not None
	assert res_true.is_lossy_transcode is False


def test_spectral_upsampled_hires_and_true_hires(tmp_path: Path) -> None:
	# 1. Fake 96 kHz: rich 1-17 kHz content, dead above 23.5 kHz
	up_sig = _synth_multitone(
		[1500, 5000, 11000, 14000, 17000], sample_rate=96000, duration=4.0
	)
	up_wav = _write_pcm_wav(tmp_path / "upsampled_96k.wav", up_sig, sample_rate=96000)
	res_up = analyze_audio_forensics(
		up_wav,
		detected_format="WAV",
		sample_rate=96000,
		channels=1,
		bits_per_sample=16,
		duration=4.0,
	)
	assert res_up is not None
	assert res_up.is_upsampled_hires is True

	# 2. True 96 kHz: includes genuine ultrasonic energy at 26/32/38 kHz
	hires_sig = _synth_multitone(
		[1500, 5000, 12000, 17000, 26000, 32000, 38000], sample_rate=96000, duration=4.0
	)
	hires_wav = _write_pcm_wav(tmp_path / "true_96k.wav", hires_sig, sample_rate=96000)
	res_hi = analyze_audio_forensics(
		hires_wav,
		detected_format="WAV",
		sample_rate=96000,
		channels=1,
		bits_per_sample=16,
		duration=4.0,
	)
	assert res_hi is not None
	assert res_hi.is_upsampled_hires is False


def test_fake_24bit_vs_real_24bit_and_clipping(tmp_path: Path) -> None:
	sig = _synth_multitone([440, 1200, 3000], sample_rate=44100, duration=4.0, amp=0.2)
	fake24 = _write_pcm_wav(
		tmp_path / "fake24.wav", sig, sample_rate=44100, bits_per_sample=24, zero_pad_24=True
	)
	real24 = _write_pcm_wav(
		tmp_path / "real24.wav", sig, sample_rate=44100, bits_per_sample=24, zero_pad_24=False
	)

	r_fake = analyze_audio_forensics(
		fake24,
		detected_format="WAV",
		sample_rate=44100,
		channels=1,
		bits_per_sample=24,
		duration=4.0,
	)
	r_real = analyze_audio_forensics(
		real24,
		detected_format="WAV",
		sample_rate=44100,
		channels=1,
		bits_per_sample=24,
		duration=4.0,
	)
	assert r_fake is not None and r_fake.is_fake_24bit is True
	assert r_real is not None and r_real.is_fake_24bit is False

	# Hard digital clipping (100 clipped bursts of 6 full-scale samples each)
	clipped = [0.0] * (44100 * 4)
	for burst in range(100):
		start = 44100 + burst * 200
		for k in range(6):
			clipped[start + k] = 1.0
	clip_wav = _write_pcm_wav(tmp_path / "clipped.wav", clipped, sample_rate=44100)
	r_clip = analyze_audio_forensics(
		clip_wav,
		detected_format="WAV",
		sample_rate=44100,
		channels=1,
		bits_per_sample=16,
		duration=4.0,
	)
	assert r_clip is not None and r_clip.clipped_runs >= 20


def test_flac_md5_unset_and_ffmpeg_verification(tmp_path: Path) -> None:
	# 1. Pure-Python minimal FLAC with all-zero MD5 -> I003 (works even without ffmpeg/flac)
	packed = (44100 << 44) | (1 << 41) | (15 << 36) | 44100
	streaminfo = struct.pack(">HH", 4096, 4096) + b"\x00" * 6 + packed.to_bytes(8, "big")
	streaminfo += b"\x00" * 16
	zero_md5 = tmp_path / "unset_md5.flac"
	zero_md5.write_bytes(b"fLaC" + bytes([0x80, 0x00, 0x00, 34]) + streaminfo)
	res = verify_flac_integrity(zero_md5)
	assert res is not None and res[0] == "I003"

	# 2. Real FLAC MD5 match & mismatch when ffmpeg is installed
	if shutil.which("ffmpeg"):
		sig = _synth_multitone([440, 2000], sample_rate=44100, duration=1.0, amp=0.2)
		src_wav = _write_pcm_wav(tmp_path / "src.wav", sig, sample_rate=44100, bits_per_sample=16)
		good_flac = tmp_path / "good.flac"
		subprocess.run(
			["ffmpeg", "-y", "-v", "error", "-i", str(src_wav), str(good_flac)], check=True
		)
		assert verify_flac_integrity(good_flac) is None

		bad_flac = tmp_path / "bad_md5.flac"
		raw = bytearray(good_flac.read_bytes())
		raw[26] ^= 0xFF
		bad_flac.write_bytes(bytes(raw))
		bad_res = verify_flac_integrity(bad_flac)
		assert bad_res is not None and bad_res[0] == "E003"


def test_parallel_workers_and_progress_callback(tmp_path: Path) -> None:
	for i in range(4):
		(tmp_path / f"empty_{i}.flac").write_bytes(b"")
	ticks: list[tuple[int, int]] = []
	rep_par = audit_directory(
		tmp_path,
		AuditOptions(workers=4),
		progress_callback=lambda done, total: ticks.append((done, total)),
	)
	rep_seq = audit_directory(tmp_path, AuditOptions(workers=1))
	assert [f.to_dict() for f in rep_par.findings] == [f.to_dict() for f in rep_seq.findings]
	assert ticks[-1] == (4, 4)


def test_multislice_over_12s_no_boundary_leakage_and_20khz_cutoff(tmp_path: Path) -> None:
	"""Regression: 3 disjoint slices (>12s) must not leak across slice boundaries."""
	# 15s track with rich tones up to 15 kHz and silence above 16 kHz -> W401 even across 3 slices
	sig16 = _synth_multitone(
		[1500, 4000, 8000, 12000, 14000, 15000], sample_rate=44100, duration=15.0
	)
	wav16 = _write_pcm_wav(tmp_path / "long_16k.wav", sig16, sample_rate=44100)
	res16 = analyze_audio_forensics(
		wav16,
		detected_format="WAV",
		sample_rate=44100,
		channels=1,
		bits_per_sample=16,
		duration=15.0,
	)
	assert res16 is not None and res16.is_lossy_transcode is True

	# 4s track with tones up to 18.8 kHz and silence above 20.6 kHz -> W401 20 kHz cutoff branch
	sig20 = _synth_multitone(
		[1500, 5000, 12000, 16000, 17500, 18500], sample_rate=44100, duration=4.0
	)
	wav20 = _write_pcm_wav(tmp_path / "cutoff_20k.wav", sig20, sample_rate=44100)
	res20 = analyze_audio_forensics(
		wav20,
		detected_format="WAV",
		sample_rate=44100,
		channels=1,
		bits_per_sample=16,
		duration=4.0,
	)
	assert res20 is not None and res20.is_lossy_transcode is True
	assert "20 kHz" in res20.transcode_detail


def test_flac_md5_non_ascii_filename_and_worker_exception_containment(
	tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
	"""Regression: non-ASCII FLAC paths under verify_flac_integrity & per-file exception safety."""
	if shutil.which("ffmpeg"):
		sig = _synth_multitone([440, 2000], sample_rate=44100, duration=1.0, amp=0.2)
		src_wav = _write_pcm_wav(tmp_path / "src.wav", sig, sample_rate=44100, bits_per_sample=16)
		jp_flac = tmp_path / "暁の鎮魂歌_日本語テスト.flac"
		subprocess.run(
			["ffmpeg", "-y", "-v", "error", "-i", str(src_wav), str(jp_flac)], check=True
		)
		assert verify_flac_integrity(jp_flac) is None

	# Worker exception containment: one crashing file must not abort the rest of the scan
	(tmp_path / "a_empty.flac").write_bytes(b"")
	(tmp_path / "b_crash.flac").write_bytes(b"fLaC" + b"\x00" * 40)

	import sonicaudit.checks as checks_mod

	orig = checks_mod._audit_audio_file

	def _boom(filepath: Path, *args, **kwargs):  # type: ignore[no-untyped-def]
		if filepath.name == "b_crash.flac":
			raise RuntimeError("simulated worker boom")
		return orig(filepath, *args, **kwargs)

	monkeypatch.setattr(checks_mod, "_audit_audio_file", _boom)
	rep = audit_directory(tmp_path, AuditOptions(workers=2))
	codes_by_name = {Path(f.path).name: f.code for f in rep.findings}
	assert codes_by_name["a_empty.flac"] == "E001"
	assert codes_by_name["b_crash.flac"] == "E002"
	assert any("simulated worker boom" in f.message for f in rep.findings)
