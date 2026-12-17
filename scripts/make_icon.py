"""Render the app icon (assets/dictate.ico + assets/dictate.png).

Pure Pillow, drawn on a 2x master canvas then LANCZOS-downsampled so every
ICO size (16 → 256) stays crisp. The mark: accent gradient rounded tile +
solid white mic glyph, centered on the tile grid.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
ASSETS.mkdir(exist_ok=True)

G = 1024          # design grid
K = 2             # supersample factor
N = G * K

TOP = (246, 178, 140)      # #f6b28c  highlight
BOT = (196, 88, 52)        # #c45834  deep accent


def s(v: float) -> int:
    return int(round(v * K))


def vertical_gradient(size: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGB", (1, size))
    px = img.load()
    for y in range(size):
        t = y / (size - 1)
        px[0, y] = tuple(int(round(top[c] + (bottom[c] - top[c]) * t)) for c in range(3))
    return img.resize((size, size))


# ---- tile mask (rounded square, ~6% padding, 22% corner radius)
TILE0, TILE1, RADIUS = 62, 962, 210
mask = Image.new("L", (N, N), 0)
md = ImageDraw.Draw(mask)
md.rounded_rectangle([s(TILE0), s(TILE0), s(TILE1), s(TILE1)], radius=s(RADIUS), fill=255)

img = vertical_gradient(N, TOP, BOT).convert("RGBA")

# soft top gloss: white fading out over the first third of the tile
gloss = Image.new("L", (N, N), 0)
gd = ImageDraw.Draw(gloss)
for y in range(s(TILE0), s(520)):
    t = (y - s(TILE0)) / (s(520) - s(TILE0))
    a = int(46 * (1 - t) ** 1.6)
    gd.line([(0, y), (N, y)], fill=a)
white = Image.new("RGBA", (N, N), (255, 255, 255, 0))
white.putalpha(gloss)
img = Image.alpha_composite(img, white)

# ---- mic glyph (white)
mic = Image.new("RGBA", (N, N), (0, 0, 0, 0))
d = ImageDraw.Draw(mic)
WHITE = (255, 255, 255, 255)

# capsule
d.rounded_rectangle([s(378), s(180), s(646), s(572)], radius=s(134), fill=WHITE)

# cradle: bottom half ring, center (512, 430), centerline r=205, stroke 74.
# Pillow's arc() grows the stroke inward from the bbox, so the bbox must be the
# OUTER edge (r + half stroke), not the centerline.
cx, cy, r, stroke = 512, 430, 205, 74
half = stroke / 2
outer = r + half
d.arc(
    [s(cx - outer), s(cy - outer), s(cx + outer), s(cy + outer)],
    start=0, end=180, fill=WHITE, width=s(stroke),
)
# round caps at both arc ends (on the centerline)
for ex in (cx - r, cx + r):
    d.ellipse([s(ex - half), s(cy - half), s(ex + half), s(cy + half)], fill=WHITE)

# stem
d.rectangle([s(512 - 36), s(650), s(512 + 36), s(790)], fill=WHITE)

# base
d.rounded_rectangle([s(342), s(770), s(682), s(844)], radius=s(37), fill=WHITE)

# keep the glyph inside the tile
mic.putalpha(Image.composite(mic.getchannel("A"), Image.new("L", (N, N), 0), mask))
img = Image.alpha_composite(img, mic)
img.putalpha(mask)

# ---- export
master = img.resize((512, 512), Image.Resampling.LANCZOS)
png_path = ASSETS / "dictate.png"
master.save(png_path)

ico_path = ASSETS / "dictate.ico"
sizes = [16, 24, 32, 48, 64, 128, 256]
frames = [img.resize((sz, sz), Image.Resampling.LANCZOS) for sz in sizes]
# Pillow writes a multi-image ICO from the largest frame + sizes list
frames[-1].save(ico_path, format="ICO", sizes=[(sz, sz) for sz in sizes], append_images=frames[:-1])

print("wrote", ico_path, "and", png_path)

# ---- dropdown chevron for the language picker (Qt QSS needs an image file)
C = 128
chev = Image.new("RGBA", (C, C), (0, 0, 0, 0))
cd = ImageDraw.Draw(chev)
INK = (138, 138, 153, 255)  # theme.DIM #8a8a99
pts = [(24, 44), (64, 84), (104, 44)]
cd.line([pts[0], pts[1]], fill=INK, width=18)
cd.line([pts[1], pts[2]], fill=INK, width=18)
for x, y in pts:
    cd.ellipse([x - 9, y - 9, x + 9, y + 9], fill=INK)
chev = chev.resize((32, 32), Image.Resampling.LANCZOS)
chev.save(ASSETS / "chevron.png")
print("wrote", ASSETS / "chevron.png")
