"""Command-line interface for sonicaudit."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from sonicaudit import __version__
from sonicaudit.checks import AuditOptions, Severity, audit_directory
from sonicaudit.fixer import apply_fixes
from sonicaudit.magic import detect_audio_format, format_matches_extension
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
	return parser


def _cmd_scan(args: argparse.Namespace) -> int:
	target = Path(args.directory)
	if not target.is_dir():
		print(f"Error: directory not found: {target}", file=sys.stderr)
		return 2

	options = AuditOptions(
		max_art_kb=max(1, args.max_art_kb),
		min_severity=Severity(args.min_severity),
		check_replaygain=not args.no_replaygain,
		check_artwork=not args.no_artwork,
		check_cue=not args.no_cue,
	)
	report = audit_directory(target, options)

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
	if args.command == "scan":
		return _cmd_scan(args)
	if args.command == "identify":
		return _cmd_identify(args)
	return 2


if __name__ == "__main__":
	raise SystemExit(main())
