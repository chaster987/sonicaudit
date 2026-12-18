# Changelog

All notable changes to `sonicaudit` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.4.0] - 2026-12-18

- Compare byte-identical files, decoded audio and candidate versions in the Web UI, CLI and exports.
- Reuse unchanged track checks in SQLite and review the last 30 completed scans locally.
- Allow explicit quarantine and restoration of verified exact duplicates.
- Recover interrupted moves using file identity and SHA-256 without overwriting existing files.
- Skip worker dispatch for cache hits and compress scan findings in batches.
- Refine the black and gold interface with compact controls and a comparison table that highlights differences.

## [0.3.2] - 2026-12-18

- Added a portable Windows x64 executable with native file dialogs, a shared waveform icon and automatic browser launch.
- Refined the black and gold interface with instrument ticks, switches, local status and decoder guidance.
- Added automatic Windows builds, packaged smoke tests, SHA-256 checksums and tag-based GitHub Releases.

## [0.3.1] - 2026-12-18

- Recheck source identity before renaming and CUE contents before conversion. Skip stale fixes.
- Bind Web fixes to a completed scan and its preview. Clients must load the preview before applying.
- Show inconclusive spectrum and bit-depth results explicitly. Separate FLAC timeouts and unavailable checks from corruption.
- Limit pending audio tasks and stop discovery, CUE checks and dispatch on cancellation.
- Simplify local scanning, fold advanced controls, and improve mobile results and Chinese guidance.

## [0.3.0] - 2026-12-18

### Added
- **Local Desktop Web App (`sonicaudit ui`)**: Modular backend service (`sonicaudit.service`), localhost-only HTTP API server with per-session CSRF token (`sonicaudit.server`), and zero-dependency dark Hi-Fi frontend (`src/sonicaudit/web/`):
  - Bilingual Chinese / English toggle (`中文 / EN`), native OS folder & file picker, live scan progress bar with cancellation (`cancel_event`), 0–100 circular Health Score gauge, clickable code filter pills, and HTML/JSON export.
  - Interactive Safe Fix preview drawer (with decoded CUE line preview) and one-click safe fix execution.
  - **Single-File Forensic Spectrum Inspector**: interactive HTML5 `<canvas>` FFT power spectrum curve (0 Hz – Nyquist) with 16 kHz / 20 kHz / 22.05 kHz CD Nyquist reference lines and hover crosshair readout.
- **Modular Architecture**: Separated `magic`, `forensics`, `checks`, `fixer`, `report`, `service`, `server`, and static `web/` frontend assets.

## [0.2.0] - 2026-12-18

### Added
- **Lossless Forensic Analysis (`--spectral`)**: Pure-Python radix-2 FFT & PCM inspection (zero `numpy`/`scipy` required; works natively on WAV and via `ffmpeg` on FLAC/APE/WV/TTA/AIFF/ALAC):
  - `W401`: Suspected lossy-to-lossless transcode detection (~16 kHz and ~20 kHz brickwall spectral cutoffs).
  - `W402`: Suspected upsampled Hi-Res detection (88.2/96/192 kHz files with no musical energy above CD Nyquist).
  - `W403`: Fake 24-bit detection (16-bit PCM zero-padded inside a 24-bit container).
  - `W404`: Heavy digital clipping detection (`>= 3` consecutive full-scale samples).
- **FLAC Stream Integrity & MD5 Verification (`--verify-md5`)**:
  - `E003`: Flags FLAC stream decode errors or PCM MD5 checksum mismatches against `STREAMINFO` (via `flac -t` or `ffmpeg`).
  - `I003`: Flags FLAC files whose `STREAMINFO` MD5 signature is unset (`0000...`).
- **Disguised DRM & Non-Audio Container Detection (`E004`)**: Identifies streaming DRM files (`QQ Music QMC/mflac/mgg`, `NetEase NCM`, `Kugou KGM/VPR`, `Kuwo KWM`) and disguised `ZIP`/`RAR`/`7Z`/`HTML` files in both `scan` and `identify`.
- **Malformed WAV Metadata Tolerance (`W003`)**: Direct RIFF/WAVE `fmt `/`data` fallback parser distinguishes valid PCM WAV streams with non-standard `id3 ` chunks from truly corrupt files.
- **Parallel Library Scanning (`--workers`) & Live Progress**: Multithreaded `ThreadPoolExecutor` scanning with deterministic output ordering and live TTY progress indicator.
- **Upgraded HTML Dashboard**: Added a 0–100 Library Health Score card and clickable finding-code filter pills.

## [0.1.1] - 2026-12-17

### Fixed
- Fixed an `AttributeError` crash when extracting tags or embedded artwork from FLAC, Ogg, Opus, and ASF/WMA files whose `mutagen` tag containers (`VCommentDict` / `ASFTags`) yield `(key, value)` tuples when iterated directly instead of using `.keys()`.
- Updated GitHub Actions CI to `actions/checkout@v7` and `actions/setup-python@v7` and streamlined the cross-OS test matrix for faster, reliable runs.

## [0.1.0] - 2026-12-17

### Added
- Pure-Python magic-byte audio format detector (`sonicaudit.magic`) supporting FLAC, MP3 (ID3v2, raw, and zero-padded streams), WAV, AIFF/AIFC, Ogg Opus, Ogg Vorbis, MP4/M4A audio brands, ADTS AAC, WMA/ASF, APE, TTA1/TTA2, WavPack, DSF, and DSDIFF (DFF).
- Library health audit engine (`sonicaudit scan`) detecting:
  - Empty files (`E001`) and unreadable/corrupt/truncated audio streams (`E002`).
  - Mismatched file extensions (`W001`) and zero/invalid duration (`W002`).
  - Missing essential metadata tags (`W101`), split-album `AlbumArtist` inconsistencies (`W102`), and missing ReplayGain tags (`I101`).
  - Oversized embedded cover art (`W201`, configurable `--max-art-kb`) and missing album cover art (`I201`).
  - Broken CUE sheet audio references (`E301`, with case-insensitive / same-folder match hints) and legacy non-UTF-8 CUE encodings (`W302`: GBK, Shift-JIS, CP1252, UTF-16).
- Safe opt-in autofix engine (`--fix` / `--dry-run`) for extension renaming (`W001`) and legacy CUE UTF-8 conversion (`W302`) without overwriting existing files.
- Terminal summary, JSON (`--json`), and offline single-file interactive HTML (`--html`) reports.
- `sonicaudit identify` subcommand for quick header inspection of individual files.
