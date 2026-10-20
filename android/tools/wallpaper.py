"""Sam's desktop wallpapers: folded silk ribbons, aubergine to ember, in a day and a night cut.

    python3 android/tools/wallpaper.py

Writes res/drawable-nodpi/wallpaper_day.webp and wallpaper_night.webp (square, cropped to any screen). Original
artwork, drawn here; in the spirit of desktop wallpapers like Ubuntu's, with none of their marks.
"""
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

SIZE = 2400
OUT = Path(__file__).resolve().parents[1] / "app/src/main/res/drawable-nodpi"


def hexrgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float64)


def ramp(t, stops):
    out = np.zeros(t.shape + (3,))
    pos = np.array([p for p, _ in stops]); cols = np.array([hexrgb(c) for _, c in stops])
    for ch in range(3):
        out[..., ch] = np.interp(t, pos, cols[:, ch])
    return out


def smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


def render(ground, ribbons, seed):
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:SIZE, 0:SIZE].astype(np.float64) / SIZE
    img = ramp(np.clip(0.55 * x + 0.45 * y, 0, 1), ground)
    # ribbons, back to front: a band around a smooth curve running corner to corner, lit along one edge like a fold
    for i, (offset, width, amp, freq, phase, cols) in enumerate(ribbons):
        u = (x + y) / 2                                         # along the diagonal
        v = (y - x)                                             # across it
        centre = offset + amp * np.sin(2 * np.pi * (freq * u + phase)) + 0.35 * amp * np.sin(2 * np.pi * (2.3 * freq * u + phase * 1.7))
        d = (v - centre) / width                                # -1..1 inside the ribbon
        inside = smooth(1.0, 0.985, np.abs(d))                  # crisp but anti-aliased edges
        body = ramp(np.clip(u * 1.15 - 0.05, 0, 1), cols)
        fold = smooth(-1, 1, d)                                 # 0 on the lit edge, 1 on the shaded one
        body = body * (1.08 - 0.32 * fold[..., None]) + 255 * 0.10 * smooth(-0.9, -1.0, d)[..., None]
        shadow = np.exp(-((d - 1.0) * 2.6) ** 2) * (d > 1)      # the ribbon's soft shadow on what lies behind
        img = img * (1 - 0.35 * shadow[..., None])
        img = img * (1 - inside[..., None]) + body * inside[..., None]
    img += rng.normal(0, 1.6, img.shape)                        # fine grain, so the gradients never band
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


DAY = render(
    [(0.0, "#2A0A2C"), (0.45, "#6E1F55"), (0.8, "#C2364A"), (1.0, "#F06A2C")],
    [(-0.42, 0.22, 0.05, 0.9, 0.10, [(0, "#3A0F3D"), (1, "#8E2A63")]),
     (-0.05, 0.16, 0.06, 1.1, 0.55, [(0, "#7A1E58"), (1, "#E2503E")]),
     (0.28, 0.20, 0.05, 0.8, 0.85, [(0, "#B23A5A"), (1, "#F58A3A")]),
     (0.62, 0.18, 0.04, 1.2, 0.30, [(0, "#E35A3C"), (1, "#FFB060")])],
    seed=3)
NIGHT = render(
    [(0.0, "#0B0716"), (0.5, "#24123A"), (0.85, "#4A1A3E"), (1.0, "#6B2A2A")],
    [(-0.42, 0.22, 0.05, 0.9, 0.10, [(0, "#140B26"), (1, "#3A1A4E")]),
     (-0.05, 0.16, 0.06, 1.1, 0.55, [(0, "#2C1446"), (1, "#6A2450")]),
     (0.28, 0.20, 0.05, 0.8, 0.85, [(0, "#45193F"), (1, "#8A3A3C")]),
     (0.62, 0.18, 0.04, 1.2, 0.30, [(0, "#5E2236"), (1, "#A8543A")])],
    seed=5)

OUT.mkdir(parents=True, exist_ok=True)
for name, pic in (("wallpaper_day", DAY), ("wallpaper_night", NIGHT)):
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / f"{name}.png"
        pic.resize((1800, 1800), Image.LANCZOS).save(png)
        subprocess.run(["cwebp", "-quiet", "-q", "86", str(png), "-o", str(OUT / f"{name}.webp")], check=True)
    print("wrote", OUT / f"{name}.webp")
