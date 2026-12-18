"""Entry point for the portable executable. Launch the UI on double-click."""

import sys

from sonicaudit import picker
from sonicaudit.cli import main

if __name__ == "__main__":
	args = sys.argv[1:]
	if len(args) == 2 and args[0] == "--native-picker" and args[1] in ("file", "folder"):
		picker.main(args[1])
	else:
		raise SystemExit(main(args or ["ui"]))
