"""Render a video of an audio_mosaic result, in the style of the original video.

Left: the most used library songs, with a marker on the fragment playing right now.
Bottom: the rebuilt audio (coloured by source song) and the original.
Right: the running match score.

    python make_video.py demo/out -o demo/out/mosaic.mp4 --sources demo/sources.json \\
        --title "Wedding March" --subtitle "Mendelssohn, first 20 s"

Needs Pillow (``pip install pillow``) and ffmpeg. Every frame is drawn at 3x and
downsampled, so lines and text stay smooth.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import audio_mosaic as am

W, H, FPS, SS = 1280, 720, 30, 3
BG = (18, 20, 24)
PANEL = (28, 31, 37)
DIM = (90, 94, 102)
GRAY = (120, 124, 132)
TEXT = (226, 228, 232)
SUB = (160, 165, 175)
PLAYHEAD = (235, 80, 80)
PALETTE = [
    (86, 156, 214), (78, 201, 176), (197, 134, 192), (220, 120, 120), (156, 204, 101),
    (120, 144, 232), (232, 160, 120), (102, 187, 106), (240, 98, 146), (171, 140, 230),
]  # fmt: skip
FONT_CANDIDATES = [
    "C:/Windows/Fonts/segoeui.ttf",
    "/System/Library/Fonts/SFNS.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
BOLD_CANDIDATES = [
    "C:/Windows/Fonts/seguisb.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


class Canvas:
    """A 3x RGB canvas. All coordinates are given at 1x; ``image()`` downsamples."""

    def __init__(self, base: Image.Image | None = None):
        self.im = base.copy() if base is not None else Image.new("RGB", (W * SS, H * SS), BG)
        self.d = ImageDraw.Draw(self.im)
        self._fonts: dict[tuple[int, bool], object] = {}

    def font(self, size: int, bold: bool = False):
        key = (size, bold)
        if key not in self._fonts:
            self._fonts[key] = load_font(BOLD_CANDIDATES if bold else FONT_CANDIDATES, size * SS)
        return self._fonts[key]

    def rect(self, box, fill=None, outline=None, width=0, radius=0):
        xy = [v * SS for v in box]
        self.d.rounded_rectangle(xy, radius * SS, fill, outline, int(width * SS))  # kirei-ok: K1 3x canvas

    def polyline(self, pts, fill, width):
        xy = [(x * SS, y * SS) for x, y in pts]
        self.d.line(xy, fill, int(width * SS), joint="curve")  # kirei-ok: K1 3x canvas

    def dot(self, x, y, r, fill):
        xy = [(x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS]
        self.d.ellipse(xy, fill)  # kirei-ok: K1 3x canvas

    def label(self, xy, s, size, fill, bold=False, anchor="la"):
        pos = (xy[0] * SS, xy[1] * SS)
        self.d.text(pos, s, fill, self.font(size, bold), anchor)  # kirei-ok: K8 3x canvas

    def wave(self, box, env, color):
        x0, y0, x1, y1 = box
        mid, half, bw = (y0 + y1) / 2, (y1 - y0) / 2, (x1 - x0) / max(len(env), 1)
        for i, v in enumerate(env):
            h = max(0.75, float(v) * half)
            self.rect((x0 + bw * i, mid - h, x0 + bw * (i + 0.7), mid + h), fill=color)

    def image(self) -> Image.Image:
        return self.im.resize((W, H), Image.LANCZOS)


def envelope(x: np.ndarray, n: int) -> np.ndarray:
    """Peak amplitude in ``n`` equal slices, normalised to 0..1."""
    n = max(n, 1)
    m = len(x) // n * n
    if m == 0:
        return np.zeros(n)
    e = np.abs(x[:m]).reshape(n, -1).max(1)
    return e / (e.max() + 1e-8)


def shorten(s: str, n: int) -> str:
    s = Path(s).stem.replace("_", " ")
    return s if len(s) <= n else s[: n - 1] + "…"


def main(argv: list[str] | None = None) -> None:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("result", type=Path, help="output folder of audio_mosaic.py")
    ap.add_argument(
        "-o", "--out", type=Path, default=None, help="video file (default: <result>/mosaic_<mode>.mp4)"
    )
    ap.add_argument("--mode", choices=["target", "library"], default="target")
    ap.add_argument(
        "--library", type=Path, default=None, help="library folder (default: the one in report.json)"
    )
    ap.add_argument("--sources", type=Path, default=None, help="demo/sources.json, to show song titles")
    ap.add_argument("--title", default="Target")
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--rows", type=int, default=10, help="library songs shown on the left")
    args = ap.parse_args(argv)

    res = args.result
    ch = np.load(res / "choices.npz")
    rep = json.loads((res / "report.json").read_text(encoding="utf-8"))
    library = args.library or Path(rep["library"])
    song_len = float(rep.get("max_song_seconds", 240))
    S, P, fit = ch["song"][:, 0], ch["fragment"][:, 0], ch["block_fit"]
    names = [str(n) for n in ch["songs"]]
    nb, bsec = len(S), float(rep["block_seconds"])
    duration = nb * bsec
    wav = res / f"mosaic_{args.mode}_phase.wav"
    out = args.out or res / f"mosaic_{args.mode}.mp4"
    mix, orig = am.load_audio(wav), am.load_audio(res / "target.wav")

    titles = {}
    if args.sources:
        lib_entries = json.loads(args.sources.read_text(encoding="utf-8"))["library"]
        titles = {f"{i:02d}.ogg": e["file"] for i, e in enumerate(lib_entries)}

    counts = np.bincount(S, minlength=len(names))
    top = [int(k) for k in np.argsort(-counts)[: args.rows] if counts[k] > 0]
    color = {k: PALETTE[i % len(PALETTE)] for i, k in enumerate(top)}

    # static layer
    c = Canvas()
    row_h, row_y0, lx, wx0, wx1 = 40, 22, 20, 360, 836
    rows = {}
    for r, k in enumerate(top):
        y = row_y0 + r * row_h
        rows[k] = y
        c.label((lx, y + row_h / 2 - 1), shorten(titles.get(names[k], names[k]), 25), 24, SUB, anchor="lm")
        x = am.load_audio(library / names[k], 0, song_len)
        frac = min(1.0, len(x) / am.SR / song_len)
        dim = tuple(int(v * 0.6 + b * 0.4) for v, b in zip(color[k], BG, strict=True))
        c.wave((wx0, y + 6, wx0 + (wx1 - wx0) * frac, y + row_h - 8), envelope(x, int(200 * frac)), dim)
    used = int((counts > 0).sum())
    c.label(
        (lx, row_y0 + len(top) * row_h + 6),
        f"+ {used - len(top)} more songs used  ·  {len(names)} in the library",
        24,
        DIM,
    )

    rx0, rx1 = 860, 1260
    c.rect((rx0, 22, rx1, 236), fill=PANEL, radius=10)
    c.label((rx0 + 22, 40), "TARGET", 24, SUB, bold=True)
    c.label((rx0 + 22, 72), args.title, 36, TEXT, bold=True)
    c.label((rx0 + 22, 124), args.subtitle, 24, SUB)
    c.label((rx0 + 22, 162), f"{len(names)} songs in the library", 24, SUB)
    c.label((rx0 + 22, 196), f"--mode {args.mode}  ·  {round(bsec * 1000)} ms blocks", 24, SUB)
    c.label((rx0 + 4, 290), "Match", 32, TEXT, bold=True, anchor="lm")

    bx0, bx1, mix_y, org_y, bh = 140, 1260, 506, 606, 80
    c.label((20, mix_y + bh / 2), "Mix", 28, TEXT, bold=True, anchor="lm")
    c.label((20, org_y + bh / 2), "Original", 28, SUB, bold=True, anchor="lm")
    n_bars = 380
    bw = (bx1 - bx0) / n_bars
    for i, v in enumerate(envelope(mix, n_bars)):
        b = min(nb - 1, int(i / n_bars * nb))
        c.wave((bx0 + bw * i, mix_y, bx0 + bw * (i + 1), mix_y + bh), [v], color.get(int(S[b]), GRAY))
    c.wave((bx0, org_y, bx1, org_y + bh), envelope(orig, n_bars), GRAY)

    graph = (rx0 + 6, 330, rx1 - 10, 452)
    c.polyline([(graph[0], graph[3] + 10), (graph[2], graph[3] + 10)], DIM, 1)
    smooth = np.convolve(np.pad(fit, 4, mode="edge"), np.ones(9) / 9, mode="valid")
    gw, gh = graph[2] - graph[0], graph[3] - graph[1]
    lo = 0.6
    gpts = [
        (graph[0] + i / max(nb - 1, 1) * gw, graph[3] - (v - lo) / (1 - lo) * gh)
        for i, v in enumerate(np.clip(smooth, lo, 1.0))
    ]
    static = c.im

    # frames
    tmp = out.with_suffix(".video.mp4")
    enc = ["-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p"]
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{W}x{H}",
        "-r",
        str(FPS),
    ]
    ff = subprocess.Popen([*cmd, "-i", "-", *enc, str(tmp)], stdin=subprocess.PIPE)
    n_frames = int(duration * FPS)
    for f in range(n_frames):
        t = f / FPS
        b = min(nb - 1, int(t / bsec))
        c = Canvas(static)
        k = int(S[b])
        if k in rows:
            y = rows[k]
            c.rect((wx0 - 6, y + 3, wx1 + 4, y + row_h - 5), outline=color[k], width=2, radius=5)
            px = wx0 + (wx1 - wx0) * min(1.0, P[b] * bsec / song_len)
            c.rect((px - 3, y + 5, px + 3, y + row_h - 7), fill=TEXT, radius=2)
        xp = bx0 + (bx1 - bx0) * t / duration
        c.polyline([(xp, mix_y - 6), (xp, org_y + bh + 6)], PLAYHEAD, 2)
        score = float(np.mean(fit[max(0, b - 9) : b + 1]))
        c.label((rx1 - 10, 290), f"{round(score * 100)}%", 44, TEXT, bold=True, anchor="rm")
        if b > 1:
            c.polyline(gpts[: b + 1], (200, 204, 212), 2)
            c.dot(*gpts[b], 4.5, (240, 240, 244))
        ff.stdin.write(c.image().tobytes())
        if f % FPS == 0:
            print(f"  frame {f}/{n_frames}", file=sys.stderr)
    ff.stdin.close()
    if ff.wait() != 0:
        sys.exit("ffmpeg failed while encoding the video")
    mux = ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart"]
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(tmp), "-i", str(wav), *mux, str(out)], check=True
    )
    tmp.unlink()
    print(out)


if __name__ == "__main__":
    main()
