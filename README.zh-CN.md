# <img src="src/sonicaudit/web/icon.svg" width="38" alt=""> SonicAudit

[![CI](https://github.com/chaster987/sonicaudit/actions/workflows/ci.yml/badge.svg)](https://github.com/chaster987/sonicaudit/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

[English](README.md) · [简体中文](README.zh-CN.md)

**在本机体检音乐库，查找损坏文件、可疑转码、缺失标签和 CUE 问题。** 支持浏览器界面和命令行。扫描只读，修复前可查看每个文件的变更。

[下载 Windows x64 免安装版](https://github.com/chaster987/sonicaudit/releases/latest) · [使用命令行](#快速上手)

![SonicAudit 黑金版桌面界面](docs/home-zh.png)

## Windows 快速开始

1. 下载最新版本的 `SonicAudit-v版本号-Windows-x64.exe`。无需安装 Python。程序未签名，请从官方 Releases 下载，并用 PowerShell 的 `Get-FileHash .\文件名.exe` 对照同一版本的 `SHA256SUMS.txt`。
2. 双击 EXE，保留控制台窗口。浏览器未自动打开时，复制控制台打印的本机网址。
3. 选择音乐文件夹，点击「开始体检」。先查看结果，需要修改文件时再打开修复预览。关闭控制台即可退出。
4. 如需分析 FLAC 等压缩无损格式的频谱，请另装 FFmpeg。完整 FLAC 校验可用 flac 或 FFmpeg。将工具加入 PATH 后重启程序。

## v0.4.0 · 查重、对比与扫描历史

在「曲库体检」选择查重方式，完成后进入「重复音乐」，按曲名、歌手或路径搜索。金色行标出差异，可勾选「只看差异」。点击「单曲分析」核对具体版本。

![重复音乐对比示例](docs/compare.png)

| 方式 | 判定依据 |
| --- | --- |
| 文件相同（界面默认） | 先按大小筛选，再比对整个文件的 SHA-256。零字节文件、符号链接和同一文件的多个硬链接不计作独立副本。 |
| 深度查重 | 额外比较采样率、声道数和解码后的 PCM 摘要。跨格式比较需要 FFmpeg，未安装时仅比较相同位深的整数 PCM WAV。 |
| 疑似版本（深度查重） | 歌手、曲名经规范化后相同，时长差不超过 2 秒。不同演出或母带也可能匹配。 |

一首歌可以出现在不同类型中。仅字节相同的独立副本计入预计可节省空间。扫描不会自动移动或删除文件。隔离前请检查播放列表和 CUE 引用。手动确认后，程序重新校验保留文件与待隔离文件，移入原目录下的 `.sonicaudit-quarantine`，仍占磁盘空间。文件系统必须支持硬链接。通过「扫描历史」恢复，遇到同名文件会停止。若隔离或恢复时程序中断，请重新打开「扫描历史」并点击恢复。程序会核对文件身份和内容，请勿手动删除隔离目录。

桌面版与命令行共享本机 SQLite 索引，保存路径、摘要和最近 30 次完整扫描的结果。隔离记录单独保留，请在清理数据库或迁移曲库前恢复文件。默认位置为 Windows 的 `%LOCALAPPDATA%\SonicAudit`、macOS 的 `~/Library/Application Support/SonicAudit` 或 Linux 的 `~/.local/share/SonicAudit` 下的 `library.sqlite3`。可通过环境变量 `SONICAUDIT_DB` 指定数据库文件。缓存依赖文件标识、大小、时间、检查选项及文件夹封面状态。CUE 和需要修复的文件会重新检查。

```bash
sonicaudit scan /path/to/Music --duplicates exact
sonicaudit scan /path/to/Music --duplicates audio --json report.json --html report.html
sonicaudit scan /path/to/Music --refresh
sonicaudit scan /path/to/Music --no-cache
sonicaudit history
```

命令行默认不查重。`--refresh` 忽略上次缓存，`--no-cache` 不读写索引和历史。

## 核心特色

- **无损法医体检（`--spectral`）**：内置零依赖纯 Python FFT 引擎（WAV 无需任何外部工具；装有 `ffmpeg` 时覆盖 FLAC/ALAC/APE/WV），批量揪出：
  - **假无损 / 有损转压**（`W401`）：识别 16kHz / 20kHz 悬崖式切频；
  - **假 Hi-Res 升频母带**（`W402`）：识别 96kHz/192kHz 文件在 22kHz 以上全无音乐能量的伪高解析；
  - **假 24-bit 零填充**（`W403`）：检查疑似 16-bit 补零伪装的 24-bit 无损；
  - **严重数字削波**（`W404`）：定位连续满幅削波的“响度战争”受害音轨。
- **FLAC 流 MD5 完整性校验（`--verify-md5`）**：校验音频流解码与 `STREAMINFO` 内嵌 MD5（`E003`），标出未写 MD5 的 FLAC（`I003`）。
- **加密 DRM 与伪装容器识别（`E004`）**：精准识别伪装成 `.flac`/`.mp3` 的国内流媒体加密文件（QQ 音乐 `QMC/mflac`、网易云 `NCM`、酷狗 `KGM/VPR`、酷我 `KWM`）以及伪装的 `ZIP`/`RAR`/`7Z`/`HTML` 文件。
- **非标 WAV 元数据容错（`W003`）**：直接解析 RIFF/WAVE `fmt `/`data` 块，区分“音频流完好但内嵌 `id3 ` 块非标”与真正损坏文件（`E002`）。
- **真实格式字节嗅探（`W001`）+ 东亚/多语种 CUE 乱码消歧（`W302`/`E301`）**：带置信度评分精准区分 `GB18030` / `Shift-JIS` / `CP1252`，支持 `--fix --dry-run` / `--fix` 原子安全修复。
- **多线程并发扫描 + 离线暗色 HTML 仪表盘**：支持 `--workers` 并发与进度显示，生成带 **0–100 健康分**、严重度与错误码筛选胶囊的离线单文件 HTML 报告。

---

## 快速上手

```bash
# 安装
pip install git+https://github.com/chaster987/sonicaudit.git

# 常规快速扫描
sonicaudit scan /path/to/Music

# 深度法医体检（假无损/假 Hi-Res/假 24-bit + FLAC MD5）并输出 HTML 仪表盘
sonicaudit scan /path/to/Music --spectral --verify-md5 --html report.html --json report.json

# 预览安全修复（不改任何文件）
sonicaudit scan /path/to/Music --fix --dry-run

# 执行安全修复（绝不覆盖已有文件或符号链接）
sonicaudit scan /path/to/Music --fix

# 单独识别文件真实格式（含 DRM 与伪装压缩包）
sonicaudit identify song.flac mystery.mp3

# 启动本地桌面图形化工作台（含实时进度条、安全修复抽屉与交互式 FFT 频谱画布）
sonicaudit ui
```

---

## 路线图

- **计划功能**：安全无损缩放超大内嵌封面（`--resize-art`）、WAV 非标 ID3 块清理与专辑级查重。
- **PyPI 发布**：配置 GitHub Actions Trusted Publishing 支持 `pip install sonicaudit`。

## 开源协议

[MIT](LICENSE)
