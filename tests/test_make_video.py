import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import make_video as mv


def test_envelope_is_normalised_peaks():
    x = np.concatenate([np.full(100, 0.5), np.full(100, -1.0)]).astype(np.float32)
    e = mv.envelope(x, 2)
    assert np.allclose(e, [0.5, 1.0], atol=1e-6)


def test_canvas_draws_and_downsamples():
    c = mv.Canvas()
    c.rect((10, 10, 100, 40), fill=(200, 0, 0), radius=4)
    c.polyline([(0, 100), (300, 120)], (255, 255, 255), 2)
    c.label((20, 200), "Match 87%", 24, (255, 255, 255))
    im = c.image()
    assert im.size == (mv.W, mv.H)
    assert im.getpixel((50, 25))[0] > 150
