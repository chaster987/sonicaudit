"""Command-line interface for sonicaudit."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path

from sonicaudit import __version__, library
from sonicaudit.checks import AuditOptions, Severity, audit_directory
from sonicaudit.fixer import apply_fixes
from sonicaudit.forensics import has_ffmpeg, has_flac_cli
from sonicaudit.magic import (
	detect_audio_format,
	detect_non_audio_or_drm,
	format_matches_extension,
)
from sonicaudit.report import render_terminal, write_html_report, write_json_report


def build_parser() -> argparse.ArgumentParser:
	parser = argparse.ArgumentParser(
		prog="sonicaudit",
		description="Fast, lightweight health-check and safe repair CLI for Hi-Fi music libraries.",
	)
	parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
	sub = parser.add_subparsers(dest="command", required=True)

	scan = sub.add_parser("scan", help="Audit a music library directory")
	scan.add_argument("directory", help="Path to the music library folder")
	scan.add_argument(
		"--duplicates", choices=["off", "exact", "audio"], default="off",
		help="Compare file hashes, or also decode PCM and compare tags",
	)
	scan.add_argument("--refresh", action="store_true", help="Ignore cached results and rebuild")
	scan.add_argument("--no-cache", action="store_true", help="Disable the index and history")
	sub.add_parser("history", help="List the last 30 completed scans as JSON")
	scan.add_argument("--html", metavar="FILE", help="Write an offline interactive HTML report")
	scan.add_argument("--json", metavar="FILE", help="Write a JSON report")
	scan.add_argument(
		"--max-art-kb",
		type=int,
		default=2048,
		help="Warn when embedded cover art exceeds this size in KB (default: 2048)",
	)
	scan.add_argument(
		"--min-severity",
		choices=["info", "warning", "error"],
		default="info",
		help="Minimum finding severity to report (default: info)",
	)
	scan.add_argument("--no-replaygain", action="store_true", help="Skip ReplayGain checks")
	scan.add_argument("--no-artwork", action="store_true", help="Skip cover artwork checks")
	scan.add_argument("--no-cue", action="store_true", help="Skip CUE sheet checks")
	scan.add_argument(
		"--spectral",
		action="store_true",
		help=(
			"Run lossless forensic checks: fake lossless (W401), upsampled Hi-Res (W402), "
			"fake 24-bit zero-padding (W403), and heavy clipping (W404)"
		),
	)
	scan.add_argument(
		"--verify-md5",
		action="store_true",
		help="Verify FLAC stream decode integrity and STREAMINFO MD5 checksums (E003, I003-I005)",
	)
	scan.add_argument(
		"--workers",
		type=int,
		default=0,
		help="Parallel worker threads for scanning (default: auto, up to 8)",
	)
	scan.add_argument("--no-progress", action="store_true", help="Disable live stderr progress")
	scan.add_argument(
		"--fix",
		action="store_true",
		help="Apply safe autofixes (extension renames and CUE UTF-8 conversions)",
	)
	scan.add_argument(
		"--dry-run",
		action="store_true",
		help="Preview --fix actions without modifying any files",
	)
	scan.add_argument("--no-color", action="store_true", help="Disable ANSI colors in output")

	ident = sub.add_parser("identify", help="Detect real audio format from file headers")
	ident.add_argument("files", nargs="+", help="One or more audio files to inspect")

	ui = sub.add_parser("ui", help="Launch the local interactive Hi-Fi desktop web app")
	ui.add_argument(
		"--port", type=int, default=8765, help="Localhost port (default: 8765, falls back if busy)"
	)
	ui.add_argument(
		"--no-browser", action="store_true", help="Start server without opening browser"
	)
	return parser


def _cmd_scan(args: argparse.Namespace) -> int:
	target = Path(args.directory)
	if not target.is_dir():
		print(f"Error: directory not found: {target}", file=sys.stderr)
		return 2

	options = AuditOptions(
		duplicates=args.duplicates,
		refresh=args.refresh,
		max_art_kb=max(1, args.max_art_kb),
		min_severity=Severity(args.min_severity),
		check_replaygain=not args.no_replaygain,
		check_artwork=not args.no_artwork,
		check_cue=not args.no_cue,
		spectral=bool(args.spectral),
		verify_md5=bool(args.verify_md5),
		workers=max(0, args.workers),
	)
	if options.spectral and not has_ffmpeg():
		print(
			"Note: ffmpeg not found on PATH — --spectral will inspect uncompressed WAV natively, "
			"but compressed lossless formats (FLAC/APE/WV/ALAC) require ffmpeg.",
			file=sys.stderr,
		)
	if options.verify_md5 and not (has_flac_cli() or has_ffmpeg()):
		print(
			"Note: neither flac nor ffmpeg found on PATH — MD5 verification unavailable.",
			file=sys.stderr,
		)

	show_progress = (not args.no_progress) and sys.stderr.isatty()
	progress_cb = None
	if show_progress:
		def _on_progress(done: int, total: int) -> None:
			if total <= 0:
				return
			if done == total or done % 10 == 0 or done == 1:
				pct = (done * 100) // total
				print(f"\rScanning {done}/{total} ({pct}%)...", end="", file=sys.stderr, flush=True)

		progress_cb = _on_progress

	report = audit_directory(
		target, options, progress_callback=progress_cb,
		database=None if args.no_cache else library.database_path(),
	)
	if show_progress and report.audio_files_scanned > 0:
		print("\r" + " " * 40 + "\r", end="", file=sys.stderr, flush=True)

	fix_results = None
	if args.fix or args.dry_run:
		fix_results = apply_fixes(report, dry_run=args.dry_run)

	use_color = (not args.no_color) and sys.stdout.isatty()
	print(render_terminal(report, fix_results, color=use_color))

	if args.json:
		out = write_json_report(report, args.json)
		print(f"JSON report written to: {out}")
	if args.html:
		out = write_html_report(report, args.html)
		print(f"HTML report written to: {out}")

	has_fix_failure = bool(fix_results and any(r.status == "failed" for r in fix_results))
	return 1 if (report.error_count > 0 or has_fix_failure) else 0


def _cmd_identify(args: argparse.Namespace) -> int:
	exit_code = 0
	for raw in args.files:
		path = Path(raw)
		if not path.is_file():
			print(f"{raw}: NOT FOUND", file=sys.stderr)
			exit_code = 2
			continue
		ext = path.suffix.lstrip(".").upper() or "(none)"
		detected = detect_audio_format(path)
		if detected is None:
			non_audio = detect_non_audio_or_drm(path)
			if non_audio is not None:
				kind, desc = non_audio
				print(f"{path}: extension={ext} detected={kind} ({desc})")
			else:
				print(f"{path}: extension={ext} detected=UNKNOWN")
			exit_code = max(exit_code, 1)
		elif format_matches_extension(detected, path.suffix):
			print(f"{path}: extension={ext} detected={detected} (OK)")
		else:
			print(f"{path}: extension={ext} detected={detected} (MISMATCH)")
			exit_code = max(exit_code, 1)
	return exit_code


def main(argv: Sequence[str] | None = None) -> int:
	for stream in (sys.stdout, sys.stderr):
		reconfigure = getattr(stream, "reconfigure", None)
		if callable(reconfigure):
			reconfigure(errors="replace")
	parser = build_parser()
	args = parser.parse_args(argv)
	if args.command == "history":
		try:
			history = library.history(library.database_path())
			print(json.dumps(history, ensure_ascii=False, indent=2))
			return 0
		except (OSError, sqlite3.Error) as exc:
			print(str(exc), file=sys.stderr)
			return 2
	if args.command == "scan":
		return _cmd_scan(args)
	if args.command == "identify":
		return _cmd_identify(args)
	if args.command == "ui":
		from sonicaudit.server import run_ui_server

		return run_ui_server(port=max(0, args.port), open_browser=not args.no_browser)
	return 2


if __name__ == "__main__":
	raise SystemExit(main())
