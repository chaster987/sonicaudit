"""Allow `python -m sonicaudit` invocation."""

from __future__ import annotations

from sonicaudit.cli import main

if __name__ == "__main__":
	raise SystemExit(main())
