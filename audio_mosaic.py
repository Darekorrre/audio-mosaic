"""Audio mosaic: rebuild a target track out of 50 ms fragments of other songs.

The target is cut into short blocks. For every block, a greedy search
(orthogonal matching pursuit) picks the fragments from a song library whose
spectra best match it, least squares sets their gains, and the fragments are
overlap-added back into audio. The whole pipeline is an STFT, a mel
filterbank, matching pursuit and least squares.

Two phase modes:

* ``target`` -- magnitudes come from the library, the phase is borrowed from the
  target. Sounds much closer to the target, but part of what you hear is the
  target's own phase information.
* ``library`` -- magnitudes *and* phase come from the library fragments, i.e.
  the output is literally a weighted sum of song fragments. Built purely from
  the library, but noisier.

Example::

    python audio_mosaic.py target.wav songs/ -o out/ --mode both
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SR = 22050
N_FFT = 2048
HOP = 276  # 12.5 ms per frame at 22.05 kHz
POWER = 0.3  # magnitude compression before matching
AUDIO_EXTS = {".wav", ".flac", ".mp3", ".m4a", ".ogg", ".opus", ".aac", ".webm", ".mp4"}


def load_audio(path: Path, start: float = 0.0, duration: float | None = None) -> np.ndarray:
    """Decode any format ffmpeg understands to mono float32 at ``SR``."""
    cmd = ["ffmpeg", "-v", "error", "-ss", str(start), "-i", str(path)]
    if duration:
        cmd += ["-t", str(duration)]
    cmd += ["-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg could not read {path}: {res.stderr.decode(errors='replace').strip()}")
    out = res.stdout
    return np.frombuffer(out, np.float32).copy()


def save_wav(path: Path, x: np.ndarray, peak: float = 0.9) -> None:
    x = x / (np.abs(x).max() + 1e-8) * peak
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes((x * 32767).astype("<i2").tobytes())


def find_audio(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*") if p.suffix.lower() in AUDIO_EXTS)


_WINDOW = np.hanning(N_FFT + 1)[:-1].astype(np.float32)  # periodic Hann


def stft(x: np.ndarray) -> np.ndarray:
    """Centered STFT, shape (freq, frames)."""
    pad = N_FFT // 2
    x = np.pad(x, pad, mode="reflect")
    n = 1 + (len(x) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    return np.fft.rfft(x[idx] * _WINDOW, axis=1).T.astype(np.complex64)


def istft(z: np.ndarray) -> np.ndarray:
    """Inverse of :func:`stft` (weighted overlap-add)."""
    frames = np.fft.irfft(z.T, n=N_FFT, axis=1) * _WINDOW
    n = frames.shape[0]
    length = N_FFT + HOP * (n - 1)
    y = np.zeros(length, np.float64)
    norm = np.zeros(length, np.float64)
    for i in range(n):
        s = i * HOP
        y[s : s + N_FFT] += frames[i]
        norm[s : s + N_FFT] += _WINDOW**2
    y /= np.maximum(norm, 1e-8)
    pad = N_FFT // 2
    return y[pad:-pad].astype(np.float32)


def mel_filterbank(n_bands: int, fmin: float = 30.0, fmax: float = 11000.0) -> np.ndarray:
    """Triangular HTK-mel filterbank, shape (freq, bands)."""

    def hz2mel(f):
        return 2595.0 * np.log10(1.0 + f / 700.0)

    def mel2hz(m):
        return 700.0 * (10 ** (m / 2595.0) - 1.0)

    freqs = np.linspace(0, SR / 2, N_FFT // 2 + 1)
    pts = mel2hz(np.linspace(hz2mel(fmin), hz2mel(fmax), n_bands + 2))
    lo, mid, hi = pts[:-2], pts[1:-1], pts[2:]
    up = (freqs[:, None] - lo) / (mid - lo)
    down = (hi - freqs[:, None]) / (hi - mid)
    return np.clip(np.minimum(up, down), 0, None).astype(np.float32)


@dataclass
class Spectrum:
    """Compressed, loudness-normalised magnitude ``|X|**POWER / scale``."""

    mag: np.ndarray
    scale: float


def compressed(z: np.ndarray) -> Spectrum:
    c = np.abs(z) ** POWER
    scale = float(np.sqrt(np.mean(c**2))) + 1e-8
    return Spectrum(c / scale, scale)


def block_features(mag: np.ndarray, fb: np.ndarray, frames_per_block: int) -> np.ndarray:
    """Mel bands of ``frames_per_block`` consecutive frames, flattened per block."""
    m = fb.T @ mag  # (bands, frames)
    nb = m.shape[1] // frames_per_block
    m = m[:, : nb * frames_per_block].reshape(m.shape[0], nb, frames_per_block)
    return m.transpose(1, 0, 2).reshape(nb, -1)


@dataclass
class Library:
    paths: list[Path]
    features: np.ndarray  # (atoms, dims)
    song: np.ndarray  # atom -> song index
    pos: np.ndarray  # atom -> block index inside its song
    scales: np.ndarray  # per-song loudness scale


def build_library(paths: list[Path], fb: np.ndarray, fpb: int, max_seconds: float) -> Library:
    feats, song, pos, scales = [], [], [], []
    for k, p in enumerate(paths):
        spec = compressed(stft(load_audio(p, 0, max_seconds)))
        f = block_features(spec.mag, fb, fpb)
        feats.append(f)
        song.append(np.full(len(f), k, np.int32))
        pos.append(np.arange(len(f), dtype=np.int32))
        scales.append(spec.scale)
        print(f"  [{k + 1}/{len(paths)}] {p.name}: {len(f)} fragments", file=sys.stderr)
    return Library(
        paths,
        np.concatenate(feats).astype(np.float32),
        np.concatenate(song),
        np.concatenate(pos),
        np.asarray(scales, np.float32),
    )


def match(
    target: np.ndarray,
    lib: Library,
    n_songs: int,
    chunk: int = 256,
    atom_chunk: int = 65536,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float, np.ndarray]:
    """Greedy orthogonal matching pursuit, at most one fragment per song per block.

    Fragments are picked by positive correlation and gains are kept non-negative
    (negative least-squares gains are clipped to 0), so every fragment is added,
    never subtracted.

    Returns (song index, fragment index, gain), each of shape (blocks, n_songs),
    plus the overall fit (1 = perfect, 0 = nothing explained) and the fit of each block.
    """
    norms = np.linalg.norm(lib.features, axis=1)
    usable = norms > np.median(norms) * 0.05  # skip near-silent fragments
    norms = np.maximum(norms, 1e-6)
    n_lib_songs = len(lib.paths)
    nb = len(target)
    S = np.zeros((nb, n_songs), np.int32)
    P = np.zeros((nb, n_songs), np.int32)
    W = np.zeros((nb, n_songs), np.float32)
    block_fit = np.zeros(nb, np.float32)
    resid_sq = 0.0

    for c0 in range(0, nb, chunk):
        y = target[c0 : c0 + chunk]
        rows = np.arange(len(y))
        resid = y.copy()
        used = np.zeros((len(y), n_lib_songs), bool)
        atoms = []
        for i in range(n_songs):
            best = np.full(len(y), -1.0, np.float32)
            arg = np.zeros(len(y), np.int64)
            for a0 in range(0, len(lib.features), atom_chunk):
                sl = slice(a0, a0 + atom_chunk)
                score = (resid @ lib.features[sl].T) / norms[sl]
                score[:, ~usable[sl]] = -1
                score[used[:, lib.song[sl]]] = -1
                j = score.argmax(1)
                v = score[rows, j]
                better = v > best
                best[better] = v[better]
                arg[better] = j[better] + a0
            k = lib.song[arg]
            used[rows, k] = True
            S[c0 : c0 + len(y), i] = k
            P[c0 : c0 + len(y), i] = lib.pos[arg]
            atoms.append(lib.features[arg])
            A = np.stack(atoms, 2)  # (blocks, dims, i+1)
            w = np.stack([np.linalg.lstsq(A[b], y[b], rcond=None)[0] for b in rows])
            w = np.maximum(w, 0.0)
            resid = y - np.einsum("bdi,bi->bd", A, w)
        W[c0 : c0 + len(y)] = w
        block_fit[c0 : c0 + len(y)] = 1.0 - np.linalg.norm(resid, axis=1) / (np.linalg.norm(y, axis=1) + 1e-8)
        resid_sq += float((resid**2).sum())
        print(f"  matched {min(c0 + chunk, nb)}/{nb} blocks", file=sys.stderr)
    fit = 1.0 - np.sqrt(resid_sq) / (np.linalg.norm(target) + 1e-8)
    return S, P, W, fit, block_fit


def render(
    mode: str,
    target_z: np.ndarray,
    lib: Library,
    S: np.ndarray,
    P: np.ndarray,
    W: np.ndarray,
    fpb: int,
    max_seconds: float,
) -> np.ndarray:
    """Overlap the chosen fragments back into audio. Each song is decoded once."""
    nb = S.shape[0]
    frames = nb * fpb
    out_mag = np.zeros((target_z.shape[0], frames), np.float32)
    out_z = np.zeros((target_z.shape[0], frames), np.complex64)
    for k in np.unique(S):
        z = stft(load_audio(lib.paths[k], 0, max_seconds))
        spec = compressed(z)
        for b, i in zip(*np.nonzero(S == k), strict=True):
            src = slice(P[b, i] * fpb, (P[b, i] + 1) * fpb)
            dst = slice(b * fpb, (b + 1) * fpb)
            if mode == "target":
                out_mag[:, dst] += W[b, i] * spec.mag[:, src]
            else:
                # w * |X|**POWER / scale == (g * |X|)**POWER  =>  g = (w / scale)**(1 / POWER)
                g = (W[b, i] / spec.scale) ** (1 / POWER)
                out_z[:, dst] += g * z[:, src]
    if mode == "target":
        phase = np.exp(1j * np.angle(target_z[:, :frames]))
        out_z = (np.clip(out_mag, 0, None) ** (1 / POWER) * phase).astype(np.complex64)
    return istft(out_z)


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):  # song titles may not fit the console encoding
        stream.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("target", type=Path, help="track to imitate (any format ffmpeg reads)")
    ap.add_argument("library", type=Path, help="folder of songs to cut fragments from")
    ap.add_argument("-o", "--out", type=Path, default=Path("mosaic_out"))
    ap.add_argument(
        "--mode",
        choices=["target", "library", "both"],
        default="both",
        help="where the phase comes from (see module docstring)",
    )
    ap.add_argument("--block", type=float, default=0.05, help="fragment length in seconds")
    ap.add_argument(
        "--songs-per-block",
        type=int,
        default=1,
        help="how many songs may sound at once (1 = one song at a time)",
    )
    ap.add_argument("--bands", type=int, default=80, help="mel bands used for matching")
    ap.add_argument("--start", type=float, default=0.0, help="target start, seconds")
    ap.add_argument("--duration", type=float, default=None, help="target length, seconds")
    ap.add_argument(
        "--max-song-seconds",
        type=float,
        default=240.0,
        help="only the first N seconds of each library song are used",
    )
    args = ap.parse_args(argv)
    if shutil.which("ffmpeg") is None:
        sys.exit("ffmpeg was not found on PATH. Install it first (see README).")

    t0 = time.time()
    args.out.mkdir(parents=True, exist_ok=True)
    fpb = max(1, round(args.block * SR / HOP))
    fb = mel_filterbank(args.bands)

    paths = find_audio(args.library)
    if not paths:
        sys.exit(f"no audio files found in {args.library}")
    print(f"library: {len(paths)} songs", file=sys.stderr)
    lib = build_library(paths, fb, fpb, args.max_song_seconds)

    x = load_audio(args.target, args.start, args.duration)
    target_z = stft(x)
    y = block_features(compressed(target_z).mag, fb, fpb)
    S, P, W, fit, block_fit = match(y, lib, args.songs_per_block)

    modes = ["target", "library"] if args.mode == "both" else [args.mode]
    for m in modes:
        audio = render(m, target_z, lib, S, P, W, fpb, args.max_song_seconds)
        save_wav(args.out / f"mosaic_{m}_phase.wav", audio)
    save_wav(args.out / "target.wav", x)

    counts = np.bincount(S.ravel(), minlength=len(paths))
    report = {
        "fit": round(float(fit), 4),
        "blocks": int(S.shape[0]),
        "block_seconds": fpb * HOP / SR,
        "songs_used": int((counts > 0).sum()),
        "library": args.library.as_posix(),
        "max_song_seconds": args.max_song_seconds,
        "top_songs": [
            {"song": paths[i].name, "fragments": int(counts[i])}
            for i in counts.argsort()[::-1][:10]
            if counts[i] > 0
        ],
        "seconds": round(time.time() - t0, 1),
    }
    (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    np.savez_compressed(
        args.out / "choices.npz",
        song=S,
        fragment=P,
        gain=W,
        block_fit=block_fit,
        songs=np.array([p.relative_to(args.library).as_posix() for p in paths]),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
