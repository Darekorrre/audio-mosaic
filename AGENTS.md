# AGENTS.md

Guide for AI coding assistants (and humans) working on this repository.

## Layout

| Path | Role |
|---|---|
| `audio_mosaic.py` | The whole tool, a single file. Only depends on numpy and an `ffmpeg` binary |
| `make_video.py` | Renders a result folder (`choices.npz`, `report.json`, WAVs) into an MP4. Pillow + ffmpeg. Frames are drawn at 3x and downsampled |
| `demo/fetch.py` | Downloads the public-domain / CC0 demo recordings listed in `demo/sources.json`, verifies SHA-1 |
| `demo/samples/` | Pre-rendered demo outputs shown in the README |
| `tests/` | pytest suite on synthetic tones (no ffmpeg needed) |

## Pipeline in `audio_mosaic.py`

1. `load_audio` decodes anything via ffmpeg to mono float32 at 22.05 kHz.
2. `stft` / `istft`: Hann window, `N_FFT = 2048`, `HOP = 276` (12.5 ms).
3. `compressed` applies `|X| ** 0.3` and a per-song RMS scale; `block_features` turns 4 frames × 80 mel bands into one 320-dim vector per 50 ms block.
4. `build_library` computes those vectors for every position of every library song.
5. `match` runs greedy OMP per block: pick the fragment with the highest positive correlation to the residual, refit all gains by least squares, clip negative gains to 0, repeat `--songs-per-block` times (at most one fragment per song).
6. `render` overlap-adds the chosen fragments, borrowing the phase from the target (`target`) or from the fragments (`library`).

## Commands

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
python demo/fetch.py && python audio_mosaic.py demo/audio/target.ogg demo/audio/library -o demo/out --duration 20
```

## Conventions

- Keep `audio_mosaic.py` a single file with numpy as its only Python dependency. Pillow is only for `make_video.py`.
- Memory grows with library size × target length; `match` works in chunks (`chunk`, `atom_chunk`) to bound it.
- Never commit copyrighted audio. Only public-domain / CC0 files may go in `demo/`.

## Reuse

If you reuse or port this code, keep the MIT notice from `LICENSE` and link back to https://github.com/Darekorrre/audio-mosaic.
