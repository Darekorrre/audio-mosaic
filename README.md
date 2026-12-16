# darekore-lab

[![CI](https://github.com/Darekorrre/darekore-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/Darekorrre/darekore-lab/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)

Small single-file experiments in audio and image processing, from the videos linked below.

[日本語](README.ja.md)

## Projects

| Folder | What it does | Video |
|---|---|---|
| [audio_mosaic](audio_mosaic/) | Rebuilds a target song from 50 ms fragments picked out of a pool of other songs | [YouTube](https://youtu.be/lTpaK-W3mgw) |

## Requirements

- Python 3.10+
- numpy
- [ffmpeg](https://ffmpeg.org/) on your `PATH`
  - Windows: `winget install Gyan.FFmpeg`
  - macOS: `brew install ffmpeg`
  - Debian / Ubuntu: `sudo apt install ffmpeg`

## Quick start

```bash
git clone https://github.com/Darekorrre/darekore-lab
cd darekore-lab
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install numpy

python demo/fetch.py             # ~108 MB of public-domain / CC0 recordings
python audio_mosaic/audio_mosaic.py demo/audio/target.ogg demo/audio/library -o demo/out --duration 20
```

Want to hear the result first? Pre-rendered outputs are in [demo/samples](demo/samples/). See [audio_mosaic/README.md](audio_mosaic/README.md) for details.

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

## About this repository

These are the tools behind the videos, published as they are. Most of the code was written with [Claude](https://claude.com/claude-code); the method choices, testing and the videos are ours.

This is a personal project. Bug reports in Issues are read, but replies and fixes are not guaranteed. Pull requests are not accepted.

## License

[MIT](LICENSE). Demo audio is public domain / CC0 (sources in [demo/sources.json](demo/sources.json)).
