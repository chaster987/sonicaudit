"""Safe, opt-in autofix actions for sonicaudit findings."""

from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from sonicaudit.checks import AuditReport, Finding, SourceStamp
from sonicaudit.magic import detect_audio_format, preferred_extension


@dataclass
class FixResult:
	code: str
	path: str
	status: str  # "applied" | "dry_run" | "skipped" | "failed"
	detail: str


def _stale(finding: Finding) -> FixResult:
	return FixResult(finding.code, finding.path, "skipped", "File changed. Re-scan before fixing.")


def _fix_rename_ext(finding: Finding, *, dry_run: bool) -> FixResult:
	action = finding.fix_action or {}
	target_ext = str(action.get("target_ext", ""))
	src = Path(finding.path)
	if not target_ext or not target_ext.startswith("."):
		return FixResult(finding.code, finding.path, "skipped", "Invalid target extension.")
	if src.is_symlink():
		return FixResult(finding.code, finding.path, "skipped", "Refusing to modify symlink.")
	if not src.is_file():
		return FixResult(finding.code, finding.path, "skipped", "Source file no longer exists.")

	try:
		fmt = detect_audio_format(src)
		if not fmt or preferred_extension(fmt) != target_ext:
			return _stale(finding)
		if SourceStamp.capture(src.stat()) != finding.source_stamp:
			return _stale(finding)
		dst = src.with_suffix(target_ext)
	except OSError:
		return _stale(finding)
	except ValueError as exc:
		return FixResult(finding.code, finding.path, "skipped", f"Invalid target suffix: {exc}")
	if dst == src:
		return FixResult(finding.code, finding.path, "skipped", "Extension already matches.")
	if os.path.lexists(dst):
		return FixResult(
			finding.code,
			finding.path,
			"skipped",
			f"Target already exists (refusing to overwrite): {dst.name}",
		)

	if dry_run:
		return FixResult(
			finding.code, finding.path, "dry_run", f"Would rename {src.name} -> {dst.name}"
		)

	try:
		src.rename(dst)
	except OSError as exc:
		return FixResult(finding.code, finding.path, "failed", f"Rename failed: {exc}")
	return FixResult(finding.code, finding.path, "applied", f"Renamed {src.name} -> {dst.name}")


def _fix_convert_cue_utf8(finding: Finding, *, dry_run: bool) -> FixResult:
	action = finding.fix_action or {}
	encoding = str(action.get("encoding", ""))
	src = Path(finding.path)
	if src.is_symlink():
		return FixResult(finding.code, finding.path, "skipped", "Refusing to modify symlink.")
	if not encoding or not src.is_file():
		return FixResult(
			finding.code, finding.path, "skipped", "CUE file missing or unknown codec."
		)

	try:
		raw = src.read_bytes()
		if SourceStamp.capture(src.stat(), raw) != finding.source_stamp:
			return _stale(finding)
		decoded = raw.decode(encoding)
	except (OSError, UnicodeDecodeError, LookupError) as exc:
		return FixResult(finding.code, finding.path, "failed", f"Could not decode CUE: {exc}")

	if dry_run:
		return FixResult(
			finding.code,
			finding.path,
			"dry_run",
			f"Would convert {src.name} from {encoding} to UTF-8",
		)

	tmp_path: Path | None = None
	try:
		fd, tmp_name = tempfile.mkstemp(prefix=".sonicaudit-", suffix=".cue", dir=src.parent)
		tmp_path = Path(tmp_name)
		with os.fdopen(fd, "wb") as handle:
			handle.write(decoded.encode("utf-8"))
		shutil.copymode(src, tmp_path)
		if src.is_symlink() or SourceStamp.capture(src.stat(), raw) != finding.source_stamp:
			tmp_path.unlink()
			return _stale(finding)
		tmp_path.replace(src)
	except OSError as exc:
		if tmp_path is not None:
			tmp_path.unlink(missing_ok=True)
		return FixResult(finding.code, finding.path, "failed", f"Write failed: {exc}")
	return FixResult(
		finding.code, finding.path, "applied", f"Converted {src.name} ({encoding} -> UTF-8)"
	)


def apply_fixes(report: AuditReport, *, dry_run: bool = False) -> list[FixResult]:
	"""Execute all safe autofix actions present in report (or preview when dry_run=True)."""
	results: list[FixResult] = []
	for finding in report.findings:
		if not finding.fix_action:
			continue
		kind = finding.fix_action.get("type")
		if kind == "rename_ext":
			results.append(_fix_rename_ext(finding, dry_run=dry_run))
		elif kind == "convert_cue_utf8":
			results.append(_fix_convert_cue_utf8(finding, dry_run=dry_run))
	return results
