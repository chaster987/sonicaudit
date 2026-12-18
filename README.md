# <img src="src/sonicaudit/web/icon.svg" width="38" alt=""> SonicAudit

[![CI](https://github.com/chaster987/sonicaudit/actions/workflows/ci.yml/badge.svg)](https://github.com/chaster987/sonicaudit/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[English](README.md) · [简体中文](README.zh-CN.md)

**Check a local music library for damaged files, suspect transcodes, missing tags and broken CUE references.** Use the desktop web interface or the CLI. Scanning is read-only. Review individual changes before applying repairs.

[Download for Windows x64](https://github.com/chaster987/sonicaudit/releases/latest) · [CLI quick start](#quick-start)

![SonicAudit desktop interface](docs/home-en.png)

## Windows portable

1. Download the Windows x64 EXE from the latest release. Python is bundled. The executable is unsigned. Compare PowerShell’s `Get-FileHash .\filename.exe` against the release’s `SHA256SUMS.txt`.
2. Double-click the EXE and leave its console open. If the browser stays closed, copy the local URL printed there.
3. Select a folder and choose **Start Audit**. Review the findings before applying any fixes. Close the console to exit.
4. For compressed lossless spectrum analysis, install FFmpeg separately. Full FLAC verification uses flac or FFmpeg. Add the tools to PATH and restart SonicAudit.

## Why sonicaudit?

Unlike tag editors (`beets`, `Picard`) or single-file GUI spectrogram viewers (`Spek`, closed-source `LAC`), `sonicaudit` audits entire libraries in parallel and surfaces hidden problems that break players or waste storage:

- **Lossless Forensics (`--spectral`)** — batch-detects **fake lossless / lossy transcodes** (`W401`, ~16 kHz / ~20 kHz brickwall cutoffs), **upsampled Hi-Res** (`W402`, 96/192 kHz files empty above CD Nyquist), **fake 24-bit** (`W403`, zero-padded 16-bit in 24-bit containers), and **heavy digital clipping** (`W404`) using a zero-dependency pure-Python FFT engine (native on WAV; uses `ffmpeg` if installed for FLAC/ALAC/APE/WV).
- **FLAC Bit-Integrity Verification (`--verify-md5`)** — verifies FLAC streams against their embedded `STREAMINFO` MD5 (`E003`) and flags unset MD5 headers (`I003`).
- **Disguised DRM & Non-Audio Containers (`E004`)** — spots encrypted streaming containers renamed to `.flac`/`.mp3` (`QQ Music QMC/mflac`, `NetEase NCM`, `Kugou KGM/VPR`, `Kuwo KWM`) as well as disguised `ZIP`/`RAR`/`7Z`/`HTML` downloads.
- **Malformed WAV Metadata Tolerance (`W003`)** — distinguishes valid PCM WAV streams carrying non-standard `id3 ` chunks from truly corrupt files (`E002`).
- **Mismatched file extensions** (`W001`) — detected purely from file headers across 14 audio formats.
- **Broken or mojibake CUE sheets** (`E301`, `W302`) — detects missing audio references and disambiguates legacy `GB18030` / `Shift-JIS` / `CP1252` CUE encodings with confidence gating.
- **Metadata, album splits & cover art hygiene** (`W101`, `W102`, `W201`, `I101`, `I201`).
- **Safe opt-in fixes** (`--fix --dry-run` / `--fix`) — atomic extension renames and CUE UTF-8 conversions that never overwrite existing files or symlinks.
- **Offline interactive HTML dashboard** — 0–100 Health Score, severity & code filter pills, live search, zero external CDN calls.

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

Run `sonicaudit ui` and select a folder. Scanning is read-only. Spectrum checks and full FLAC verification are optional. No detected padding does not establish the original bit depth. Preview fixes before applying them. If a source changes, scan again. Cancellation stops new work while already running decoders may still finish.

### 1. Audit a music library

```bash
sonicaudit scan /path/to/Music
```

### 2. Deep forensic audit (fake lossless, fake Hi-Res, fake 24-bit, FLAC MD5) & HTML dashboard

```bash
sonicaudit scan /path/to/Music --spectral --verify-md5 --html report.html --json report.json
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

### 5. Launch the local interactive desktop web app (with FFT Spectrum Canvas)

```bash
sonicaudit ui
```

Opens a local Hi-Fi Forensic Studio in your browser (`http://127.0.0.1:8765/`) featuring native folder selection, live scan progress & cancel, one-click safe fix preview (with CUE text preview), and an interactive FFT Power Spectrum visualizer with 16 kHz / 20 kHz / 22.05 kHz CD Nyquist markers.

---

## Check Codes

| Code | Severity | Description | Auto-fix |
| :--- | :---: | :--- | :---: |
| `E001` | Error | Empty (0-byte) audio file | — |
| `E002` | Error | Corrupt, truncated, or unreadable audio stream | — |
| `E003` | Error | FLAC stream decode error or `STREAMINFO` MD5 mismatch (`--verify-md5`) | — |
| `E004` | Error | Disguised streaming DRM (`QMC`/`NCM`/`KGM`/`KWM`) or non-audio archive/HTML | — |
| `E301` | Error | CUE sheet references a missing audio file | — |
| `W001` | Warning | File extension does not match detected audio header | Yes (`--fix`) |
| `W002` | Warning | Invalid or zero audio duration | — |
| `W003` | Warning | Valid WAV PCM stream with malformed embedded metadata chunk | — |
| `W101` | Warning | Missing essential metadata (`title`, `artist`, or `album`) | — |
| `W102` | Warning | Inconsistent `AlbumArtist` across tracks in the same folder | — |
| `W201` | Warning | Oversized embedded cover art (`> --max-art-kb`, default 2048 KB) | — |
| `W302` | Warning | Non-UTF-8 CUE sheet encoding (`GB18030` / `Shift-JIS` / `CP1252`) | Yes (`--fix`) |
| `W401` | Warning | Suspected lossy-to-lossless transcode / fake lossless (`--spectral`) | — |
| `W402` | Warning | Suspected upsampled Hi-Res — empty above CD Nyquist (`--spectral`) | — |
| `W403` | Warning | Fake 24-bit — zero-padded 16-bit PCM in 24-bit container (`--spectral`) | — |
| `W404` | Warning | Heavy digital clipping detected in sampled slices (`--spectral`) | — |
| `I003` | Info | FLAC `STREAMINFO` MD5 signature is unset (`--verify-md5`) | — |
| `I004` | Info | FLAC verification timed out | — |
| `I005` | Info | FLAC verification unavailable or incomplete | — |
| `I006` | Info | Insufficient signal or decoder unavailable for spectral analysis | — |
| `I101` | Info | Missing ReplayGain (`REPLAYGAIN_TRACK_GAIN` / `R128_TRACK_GAIN`) | — |
| `I201` | Info | Missing cover art (neither embedded nor folder image) | — |

---

## Roadmap

- **Planned**: Safe embedded artwork downscaling (`--resize-art`), WAV malformed-ID3 repair, and duplicate album/track detection.
- **PyPI**: Publish official `pip install sonicaudit` package via GitHub Actions Trusted Publishing.

---

## License

[MIT](LICENSE)
