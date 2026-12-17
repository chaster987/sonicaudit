# sonicaudit

[![CI](https://github.com/chaster987/sonicaudit/actions/workflows/ci.yml/badge.svg)](https://github.com/chaster987/sonicaudit/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**Fast, lightweight health-check and safe repair CLI for lossless & Hi-Fi music libraries.**

[English](README.md) | [简体中文](README.zh-CN.md)

Built for audiophiles, music hoarders, and self-hosted library users (Tauon, Navidrome, Jellyfin, Roon, foobar2000, MusicBee, DAPs) who want to audit gigabytes of local music without installing FFmpeg or heavy native dependencies.

---

## Why sonicaudit?

Large local music collections quietly accumulate issues that break players, split albums, or slow down portable DAPs:

- **Mismatched file extensions** (`W001`) — e.g. an MP3 or AAC renamed `.flac`, or a FLAC renamed `.mp3`, detected purely from file headers (14 audio formats).
- **Empty, truncated, or corrupt audio files** (`E001`, `E002`, `W002`).
- **Broken or mojibake CUE sheets** (`E301`, `W302`) — missing referenced audio files (with case/name hints) and legacy `GBK` / `Shift-JIS` / `CP1252` encodings that display garbled CJK/Japanese track names.
- **Metadata & album splits** (`W101`, `W102`, `I101`) — missing `title`/`artist`/`album`, inconsistent `AlbumArtist` values splitting one album folder into multiple albums, and missing ReplayGain tags.
- **Cover art hygiene** (`W201`, `I201`) — oversized embedded artwork (`> 2 MB` by default, which stalls DAPs and mobile clients) and albums missing both embedded and folder artwork.
- **Safe opt-in fixes** (`--fix --dry-run` / `--fix`) — rename mismatched extensions and convert legacy CUE sheets to UTF-8 without ever overwriting existing files.
- **Offline interactive HTML + JSON + terminal reports** — zero external CDN dependencies.

---

## Supported Audio Formats (Header Magic-Byte Detection)

`FLAC` · `MP3` (ID3v2, raw, zero-padded) · `WAV` · `AIFF` / `AIFC` · `Ogg Opus` · `Ogg Vorbis` · `M4A` / `M4B` (MP4 audio) · `AAC` (ADTS) · `WMA` / `ASF` · `APE` · `TTA1` / `TTA2` · `WavPack (WV)` · `DSF` · `DSDIFF (DFF)`

---

## Installation

```bash
pip install git+https://github.com/chaster987/sonicaudit.git
```

Or for local development:

```bash
git clone https://github.com/chaster987/sonicaudit.git
cd sonicaudit
pip install -e ".[dev]"
```

---

## Quick Start

### 1. Audit a music library

```bash
sonicaudit scan /path/to/Music
```

### 2. Generate an interactive offline HTML report & JSON export

```bash
sonicaudit scan /path/to/Music --html report.html --json report.json
```

### 3. Preview and apply safe fixes (extension rename + CUE UTF-8 conversion)

```bash
# Preview changes without modifying any files
sonicaudit scan /path/to/Music --fix --dry-run

# Apply safe fixes (never overwrites existing files)
sonicaudit scan /path/to/Music --fix
```

### 4. Inspect individual files by magic bytes

```bash
sonicaudit identify track01.flac mystery.mp3
```

---

## Check Codes

| Code | Severity | Description | Auto-fix |
| :--- | :---: | :--- | :---: |
| `E001` | Error | Empty (0-byte) audio file | — |
| `E002` | Error | Corrupt, truncated, or unreadable audio stream | — |
| `E301` | Error | CUE sheet references a missing audio file | — |
| `W001` | Warning | File extension does not match detected audio header | Yes (`--fix`) |
| `W002` | Warning | Invalid or zero audio duration | — |
| `W101` | Warning | Missing essential metadata (`title`, `artist`, or `album`) | — |
| `W102` | Warning | Inconsistent `AlbumArtist` across tracks in the same folder | — |
| `W201` | Warning | Oversized embedded cover art (`> --max-art-kb`, default 2048 KB) | — |
| `W302` | Warning | Non-UTF-8 CUE sheet encoding (`GBK` / `Shift-JIS` / `CP1252`) | Yes (`--fix`) |
| `I101` | Info | Missing ReplayGain (`REPLAYGAIN_TRACK_GAIN` / `R128_TRACK_GAIN`) | — |
| `I201` | Info | Missing cover art (neither embedded nor folder image) | — |

---

## Roadmap

- **v0.2.0**: Optional spectral cutoff analysis to flag suspected lossy-to-lossless transcodes ("fake FLAC" / upsampled MP3s) and FLAC MD5 stream integrity verification.
- **v0.3.0**: Safe embedded artwork downscaling (`--resize-art`) and duplicate acoustic/tag album detection.

---

## License

[MIT](LICENSE)
