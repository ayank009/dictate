"""Generate the Inno Setup wizard images from the app icon (run at build time)."""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
OUT = ROOT / "installer"
OUT.mkdir(exist_ok=True)

BG = (11, 11, 16)
ACCENT = (224, 120, 86)
ACCENT_SOFT = (200, 95, 58)


def glow_canvas(w: int, h: int, cx: int, cy: int, radius: int) -> Image.Image:
    base = Image.new("RGB", (w, h), BG)
    glow = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(glow)
    for i in range(radius, 0, -2):
        t = i / radius
        col = tuple(int(BG[k] + (ACCENT[k] - BG[k]) * (1 - t) ** 2.2) for k in range(3))
        d.ellipse([cx - i, cy - i, cx + i, cy + i], fill=col)
    glow = glow.filter(ImageFilter.GaussianBlur(18))
    return Image.blend(base, glow, 0.9)


def compose(size: tuple[int, int], icon_px: int, cy_ratio: float, name: str) -> None:
    w, h = size
    canvas = glow_canvas(w, h, w // 2, int(h * cy_ratio), int(min(w, h) * 0.55))
    icon = Image.open(ASSETS / "dictate.png").convert("RGBA").resize((icon_px, icon_px), Image.LANCZOS)
    x = (w - icon_px) // 2
    y = int(h * cy_ratio) - icon_px // 2
    canvas.paste(icon, (x, y), icon)
    canvas.save(OUT / name)
    print("wrote", OUT / name, size)


compose((164, 314), 104, 0.32, "wizard-large.bmp")
compose((55, 55), 40, 0.5, "wizard-small.bmp")
