import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audio_mosaic as am


def _tone(freqs, seconds=2.0, seed=0):
    t = np.arange(int(am.SR * seconds)) / am.SR
    rng = np.random.default_rng(seed)
    x = sum(np.sin(2 * np.pi * f * t + rng.uniform(0, 6)) for f in freqs)
    return (x * 0.2 + rng.normal(0, 0.01, len(t))).astype(np.float32)


def test_stft_roundtrip():
    x = _tone([220, 330])
    y = am.istft(am.stft(x))
    n = min(len(x), len(y))
    assert np.max(np.abs(x[:n] - y[:n])) < 1e-4


def test_mel_filterbank_shape_and_coverage():
    fb = am.mel_filterbank(40)
    assert fb.shape == (am.N_FFT // 2 + 1, 40)
    assert (fb.sum(0) > 0).all()


def _library_from_arrays(songs, fb, fpb):
    feats, song, pos, scales = [], [], [], []
    for k, x in enumerate(songs):
        spec = am.compressed(am.stft(x))
        f = am.block_features(spec.mag, fb, fpb)
        feats.append(f)
        song.append(np.full(len(f), k, np.int32))
        pos.append(np.arange(len(f), dtype=np.int32))
        scales.append(spec.scale)
    return am.Library(
        [Path(f"song{k}") for k in range(len(songs))],
        np.concatenate(feats).astype(np.float32),
        np.concatenate(song),
        np.concatenate(pos),
        np.asarray(scales, np.float32),
    )


def test_match_finds_the_target_inside_the_library():
    fpb = 4
    fb = am.mel_filterbank(40)
    songs = [_tone([220, 440], seed=1), _tone([523, 784], seed=2), _tone([300, 900], seed=3)]
    lib = _library_from_arrays(songs, fb, fpb)
    target = am.block_features(am.compressed(am.stft(songs[1])).mag, fb, fpb)
    S, _P, _W, fit, block_fit = am.match(target, lib, n_songs=1)
    assert (S[:, 0] == 1).mean() > 0.9
    assert fit > 0.9
    assert block_fit.shape == (len(target),) and block_fit.min() > 0.5
