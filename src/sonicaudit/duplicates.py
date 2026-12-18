"""Read-only musical comparisons. Never count a tag match as recoverable space."""

from __future__ import annotations

import hashlib
import subprocess
import unicodedata
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

from sonicaudit.magic import parse_wav_pcm_info


def digest(path: Path, cancelled: Callable, offset: int = 0, length: int | None = None):
	h = hashlib.sha256()
	with path.open("rb") as stream:
		stream.seek(offset)
		while length is None or length > 0:
			if cancelled():
				return None
			block = stream.read(1048576 if length is None else min(length, 1048576))
			if not block:
				return None if length else h.hexdigest()
			h.update(block)
			if length is not None:
				length -= len(block)
	return h.hexdigest()


def pcm_digest(path: Path, track: dict, ffmpeg: str | None, cancelled: Callable):
	"""Preserve channel count and sample rate. Hash decoded samples, not container tags."""
	rate, channels = track["rate"], track["channels"]
	if not rate or not channels or track["duration"] <= 0 or cancelled():
		return None
	if not ffmpeg:
		info = parse_wav_pcm_info(path) if track["format"] == "WAV" else None
		if not info or info.audio_format != 1:
			return None
		value = digest(path, cancelled, info.data_offset, info.data_size)
		return f"{rate}:{channels}:wav{info.bits_per_sample}:{value}" if value else None

	# The hash muxer emits one short line even for a multi-hour recording.
	cmd = [
		ffmpeg,
		"-nostdin",
		"-v",
		"error",
		"-xerror",
		"-protocol_whitelist",
		"file",
		"-i",
		str(path),
		"-map",
		"0:a:0",
		"-c:a",
		"pcm_s32le",
		"-f",
		"hash",
		"-hash",
		"sha256",
		"-",
	]
	with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
		try:
			for _ in range(3600):
				if cancelled():
					return None
				try:
					output, _ = proc.communicate(timeout=0.25)
					break
				except subprocess.TimeoutExpired:
					continue
			else:
				return None
		finally:
			if proc.poll() is None:
				proc.kill()
		if proc.returncode or not output.startswith(b"SHA256="):
			return None
		value = output[7:].strip().decode("ascii")
		if len(value) == 64 and value != hashlib.sha256().hexdigest():
			return f"{rate}:{channels}:s32:{value}"
	return None


def normalized(text: str) -> str:
	return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def compare(tracks: list[dict], *, possible: bool = True) -> tuple[list[dict], int]:
	"""Show each evidence level separately. Do not repeat a group with no new evidence."""
	by_file, by_pcm, by_tags = defaultdict(list), defaultdict(list), defaultdict(list)
	groups = []
	savings = 0
	seen = set()
	for track in sorted(tracks, key=lambda x: x["path"]):
		identity = track["identity"]
		if identity in seen:
			continue
		seen.add(identity)
		if track.get("sha256"):
			by_file[track["sha256"]].append(track)
		if track.get("pcm"):
			by_pcm[track["pcm"]].append(track)
		title, artist = normalized(track["title"]), normalized(track["artist"])
		if possible and title and artist and track["duration"] > 0:
			by_tags[artist, title].append(track)

	def add(kind, items, space=0):
		groups.append({"kind": kind, "tracks": items, "bytes": space})

	for items in by_file.values():
		if len(items) > 1:
			# Files with other hard links do not release blocks when one link disappears.
			count = sum(t["links"] == 1 for t in items)
			space = min(len(items) - 1, count) * items[0]["size"]
			savings += space
			add("exact", items, space)
	for items in by_pcm.values():
		if len({t["sha256"] for t in items}) > 1:
			add("pcm", items)
	for items in by_tags.values():
		items.sort(key=lambda t: t["duration"])
		start = 0
		for end in range(1, len(items) + 1):
			if end < len(items) and items[end]["duration"] - items[start]["duration"] <= 2:
				continue
			cluster = items[start:end]
			if len({t.get("pcm") or t["sha256"] for t in cluster}) > 1:
				add("possible", cluster)
			start = end
	return groups, savings
