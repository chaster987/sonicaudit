# sonicaudit

[![CI](https://github.com/chaster987/sonicaudit/actions/workflows/ci.yml/badge.svg)](https://github.com/chaster987/sonicaudit/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**轻量、高速的无损与 Hi-Fi 音乐库健康体检与安全修复命令行工具。**

[English](README.md) | [简体中文](README.zh-CN.md)

面向 Hi-Fi 发烧友、本地曲库收藏者及自托管音乐用户（Tauon、Navidrome、Jellyfin、Roon、foobar2000、MusicBee、便携数播 DAP），无需安装 FFmpeg 或笨重依赖，即可快速给几十 GB ~ 数 TB 音乐库做全面体检。

---

## 核心功能

- **真实音频格式魔数识别**（`W001`）：直接读取文件头字节，揪出所有“改后缀的假无损/错后缀音轨”（如 MP3 改 `.flac`、FLAC 改 `.mp3` 等），覆盖 14 种主流音频格式。
- **文件完整性检测**（`E001`、`E002`、`W002`）：定位 0 字节空文件、文件头损坏、下载截断的残缺音轨。
- **CUE 分轨与编码乱码体检**（`E301`、`W302`）：检测 CUE 指向的音频文件缺失（自动提示同目录近似文件名/大小写差异），以及会导致中文/日文乱码的 `GBK` / `Shift-JIS` / `CP1252` 非 UTF-8 编码。
- **元数据与专辑一致性检查**（`W101`、`W102`、`I101`）：检查缺失标题/歌手/专辑、同文件夹内 `AlbumArtist` 不一致导致的专辑拆裂，以及 ReplayGain 缺失。
- **封面体积体检**（`W201`、`I201`）：揪出超过阈值（默认 2 MB，容易拖慢便携数播/手机加载）的超大内嵌封面，以及无内嵌也无目录封面的专辑。
- **安全可选修复**（`--fix --dry-run` / `--fix`）：支持安全重命名错后缀音频、将旧编码 `.cue` 转为 UTF-8（绝不覆盖同名已有文件）。
- **多形态报告**：终端彩色摘要、JSON（便于 NAS 定时任务集成）、单文件离线交互式 HTML 报告。

---

## 快速上手

```bash
# 安装
pip install git+https://github.com/chaster987/sonicaudit.git

# 扫描音乐目录
sonicaudit scan /path/to/Music

# 生成交互式离线 HTML 报告 + JSON 数据
sonicaudit scan /path/to/Music --html report.html --json report.json

# 预览安全修复（不改文件）
sonicaudit scan /path/to/Music --fix --dry-run

# 执行安全修复
sonicaudit scan /path/to/Music --fix

# 单独识别文件真实格式
sonicaudit identify song.flac mystery.mp3
```

---

## 路线图

- **v0.2.0**：可选频谱高频截断分析（筛查 MP3 重编码的“假无损 FLAC”）与 FLAC 音频流 MD5 校验。
- **v0.3.0**：安全无损缩放超大内嵌封面（`--resize-art`）与重复专辑去重提示。

## 开源协议

[MIT](LICENSE)
