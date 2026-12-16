# audio-mosaic

[![CI](https://github.com/Darekorrre/audio-mosaic/actions/workflows/ci.yml/badge.svg)](https://github.com/Darekorrre/audio-mosaic/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)

[日本語](README.ja.md)

Rebuilds a target song from 50 ms fragments of other songs.

https://github.com/user-attachments/assets/4eee04e0-395f-4658-8ac6-a2666f6fcb9b

*Demo (sound on): Mendelssohn's Wedding March rebuilt from 40 other classical recordings. Made with `make_video.py`.*

The target is cut into 50 ms blocks. For each block, the tool searches every position of every song in a library (tens to hundreds of thousands of fragments) for the closest match, sets its gain, and overlap-adds the result. It uses only STFT, matching pursuit and least squares, so it runs on a CPU with numpy alone.

Video: [YouTube](https://youtu.be/lTpaK-W3mgw) — *Bad Apple!!* rebuilt from Vocaloid songs.

## Demo

Target: the first 20 s of Mendelssohn's *Wedding March*. Library: 40 other classical recordings. All public domain / CC0.

| Audio | |
|---|---|
| [target.mp3](demo/samples/target.mp3) | Target (original) |
| [mosaic_target_phase.mp3](demo/samples/mosaic_target_phase.mp3) | Rebuilt, `--mode target` |
| [mosaic_library_phase.mp3](demo/samples/mosaic_library_phase.mp3) | Rebuilt, `--mode library` |

![Spectrograms, top to bottom: target, --mode target, --mode library](demo/samples/spectrogram.png)

## Requirements

- Python 3.10+
- numpy
- [ffmpeg](https://ffmpeg.org/) on your `PATH`
  - Windows: `winget install Gyan.FFmpeg`
  - macOS: `brew install ffmpeg`
  - Debian / Ubuntu: `sudo apt install ffmpeg`

## Quick start

```bash
git clone https://github.com/Darekorrre/audio-mosaic
cd audio-mosaic
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install numpy

python demo/fetch.py
python audio_mosaic.py demo/audio/target.ogg demo/audio/library -o demo/out --duration 20
```

`fetch.py` downloads 41 recordings (~115 MB, about 2 minutes) and verifies their checksums. The rebuild takes about a minute on a CPU.

## Make a video

`make_video.py` turns a result into a video like the one above: the most used library songs with a marker on the fragment playing right now, the rebuilt audio coloured by source song, and the running match score. It needs Pillow.

```bash
pip install pillow
python make_video.py demo/out --sources demo/sources.json --title "Wedding March" --subtitle "Mendelssohn, first 20 s"
```

The video is written to `demo/out/mosaic_target.mp4` (use `--mode library` for the other phase mode). It takes about a minute for 20 seconds on a CPU.

## Your own songs

```bash
python audio_mosaic.py target.mp3 library_dir/ -o out/
```

| Argument | Default | Description |
|---|---|---|
| `target` | | Target track (any format ffmpeg can read) |
| `library` | | Folder of library songs (searched recursively) |
| `-o`, `--out` | `mosaic_out` | Output folder |
| `--mode` | `both` | `target`, `library` or `both` (see below) |
| `--block` | `0.05` | Fragment length in seconds. Longer fragments make the library songs easier to recognize and lower the fit |
| `--songs-per-block` | `1` | Fragments layered per block. More layers get closer to the target |
| `--bands` | `80` | Mel bands used for matching |
| `--start`, `--duration` | | Part of the target to use, in seconds |
| `--max-song-seconds` | `240` | Use only the first N seconds of each library song |

## Output

| File | Contents |
|---|---|
| `target.wav` | The target excerpt |
| `mosaic_target_phase.wav` | Rebuilt audio, `--mode target` |
| `mosaic_library_phase.wav` | Rebuilt audio, `--mode library` |
| `report.json` | Fit, number of songs used, most used songs |
| `choices.npz` | Song, position and gain chosen for every block |

## How it works

```
target  ──STFT──▶ one feature per 50 ms block (80 mel bands × 4 frames = 320 values)
library ──STFT──▶ the same features for every position (~130k fragments in the demo)

for each block:
  1. pick the fragment most positively correlated with the residual
  2. refit the gains of all picked fragments by least squares (clipped to ≥ 0)
  3. update the residual and go back to 1
     (--songs-per-block times, at most one fragment per song)

overlap-add the picked fragments ──inverse STFT──▶ audio
```

- Steps 1–3 are orthogonal matching pursuit (OMP).
- Magnitudes are compressed (power 0.3) before matching, so fragments are chosen for their spectral shape rather than their loudness.
- Each library song is loudness-normalized first, so loud songs are not favored.
- Near-silent fragments are excluded.
- **Fit** = 1 − ‖residual‖ / ‖target‖ over all blocks, measured on the compressed mel features (1 = perfect).

## Phase modes

Matching only uses magnitudes, so the phase has to come from somewhere.

| `--mode` | Magnitude | Phase | Result |
|---|---|---|---|
| `target` | library fragments | **target** | Sounds much closer to the target, but part of that closeness comes from the target's own phase |
| `library` | library fragments | library fragments | Literally a sum of fragments. Grainier, but built only from the library |

The video uses `target`. Because the target's phase carries a lot of the original sound, the video was matched by YouTube's Content ID.

## How the video differs from this code

The video was **not** made with exactly this script. It split *Bad Apple!!* into 23 sections and searched a hand-picked pool of 12 songs per section (207 songs in total). This script is the general version: it searches the whole library for every block.

## Performance

A larger library gives a better fit. Both runs below use a 20 s target and this script.

| Library | Fit | Time (CPU) |
|---|---|---|
| 40 classical recordings (demo) | 0.86 | ~50 s |
| 152 Vocaloid songs, *Bad Apple!!* as target | 0.91 | ~4.5 min |

Time and memory grow with (number of library songs) × (target length). Start with `--duration 10`.

## Rights

- The only audio in this repository is the demo, rendered from public-domain / CC0 recordings ([demo/sources.json](demo/sources.json)).
- The output is a derivative of both the target and the library songs. Use songs you own or are allowed to use. With `--mode target` in particular, a published result may be claimed by the target's rights holder.

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

## About

This is the tool behind the video, published as is. Most of the code was written with [Claude](https://claude.com/claude-code); the method choices, testing and the video are ours.

If you use it in a video or a project, a link back to this repository or the video is appreciated.

Issues and pull requests are welcome. This is a side project, so replies may be slow.

More tools: [github.com/Darekorrre](https://github.com/Darekorrre)

## License

[MIT](LICENSE). Demo audio is public domain / CC0 ([demo/sources.json](demo/sources.json)).
