# Changelog

All notable changes to `sonicaudit` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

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
