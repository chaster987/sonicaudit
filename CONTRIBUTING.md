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

## Windows builds and releases

On Windows x64 use Python 3.13 with Tcl/Tk. After installing the development dependencies, run from the repository root:

```powershell
python -m pip install pyinstaller==6.22.3
python -m PyInstaller --clean --noconfirm --onefile --noupx --name SonicAudit --icon tools/SonicAudit.ico --collect-data sonicaudit tools/portable.py
python tools/smoke_portable.py dist/SonicAudit.exe (python -c "import sonicaudit; print(sonicaudit.__version__)")
```

The Windows portable workflow builds a test artifact on main. To release, update the versions in pyproject.toml, __init__.py and index.html, update the changelog and verify the main build. Push a matching vX.Y.Z tag. The tag run tests the EXE, verifies its checksum and publishes both files with the built-in GitHub token. An existing release is never overwritten.
