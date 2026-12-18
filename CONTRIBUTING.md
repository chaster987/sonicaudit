# Contributing to sonicaudit

Thank you for helping make `sonicaudit` better for music hoarders and Hi-Fi listeners!

## Development Setup

```bash
git clone https://github.com/chaster987/sonicaudit.git
cd sonicaudit
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Running Checks

```bash
ruff check src tests
pytest
```

The optional browser regression needs Node.js, Playwright and Chromium. Start
`sonicaudit ui --no-browser` and run `node tests/ui.cjs` from the project root.
Pass the local server URL as the first argument if its port changed. Set
`CHROMIUM_PATH` to use a system Chromium installation.

## Guidelines
- Keep runtime dependencies minimal (core scanning should require only Python stdlib + `mutagen`).
- Every new check code or format signature should include automated unit tests using synthetic or generated fixtures.
- Never silently mutate user audio files — any fix action must be strictly opt-in via `--fix`, support `--dry-run`, and never overwrite existing files.
- Open an issue before large architectural changes so we can align on design.
