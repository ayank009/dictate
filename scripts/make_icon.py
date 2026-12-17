"""Render the app icon (assets/dictate.ico + icon.png). Run once at build time."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPointF, Qt  # noqa: E402
from PySide6.QtGui import QBrush, QColor, QPainter, QPixmap, QRadialGradient  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.widgets import paint_mic  # noqa: E402

app = QApplication(sys.argv)
assets = ROOT / "assets"
assets.mkdir(exist_ok=True)

pm = QPixmap(256, 256)
pm.fill(Qt.transparent)
p = QPainter(pm)
p.setRenderHint(QPainter.Antialiasing, True)
grad = QRadialGradient(QPointF(128, 80), 240)
grad.setColorAt(0.0, QColor("#f6b18c"))
grad.setColorAt(1.0, QColor("#c85f3a"))
p.setPen(Qt.NoPen)
p.setBrush(QBrush(grad))
p.drawEllipse(QPointF(128, 128), 120, 120)
paint_mic(p, 128, 132, 116, QColor("#ffffff"))
p.end()

png_path = assets / "dictate.png"
pm.save(str(png_path))

from PIL import Image  # noqa: E402

im = Image.open(png_path).convert("RGBA")
im.save(
    assets / "dictate.ico",
    format="ICO",
    sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
)
print("wrote", assets / "dictate.ico")
