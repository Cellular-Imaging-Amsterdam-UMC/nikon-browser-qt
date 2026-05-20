"""Generate app-icon.png for nikon-browser-qt.

Run once with:
    C:/Users/p000881/AppData/Local/miniconda3/envs/deconvolve/python.exe scripts/make_icon.py
"""

import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt
from PyQt6.QtGui import (
    QBrush, QColor, QIcon, QPainter, QPen, QPixmap, QRadialGradient,
)

app = QApplication.instance() or QApplication(sys.argv)

size = 128
pix = QPixmap(size, size)
pix.fill(Qt.GlobalColor.transparent)
p = QPainter(pix)
p.setRenderHint(QPainter.RenderHint.Antialiasing)

grad = QRadialGradient(size / 2, size / 2, size / 2)
grad.setColorAt(0.0, QColor(28, 28, 35))
grad.setColorAt(1.0, QColor(12, 12, 18))
p.setBrush(QBrush(grad))
p.setPen(Qt.PenStyle.NoPen)
p.drawEllipse(2, 2, size - 4, size - 4)

cx, cy = size / 2, size / 2
r = size * 0.22
off = size * 0.12
channels = [
    (cx - off, cy + off * 0.6, QColor(0, 210, 80, 150)),
    (cx + off, cy + off * 0.6, QColor(220, 0, 100, 150)),
    (cx, cy - off * 0.8, QColor(0, 130, 255, 150)),
]
p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
for x, y, col in channels:
    cg = QRadialGradient(x, y, r)
    cg.setColorAt(0.0, col)
    cg.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
    p.setBrush(QBrush(cg))
    p.drawEllipse(int(x - r), int(y - r), int(2 * r), int(2 * r))

p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
p.setPen(QPen(QColor("#FFD700"), 3.0))
p.setBrush(Qt.BrushStyle.NoBrush)
ring = size * 0.41
p.drawEllipse(int(cx - ring), int(cy - ring), int(2 * ring), int(2 * ring))

p.end()

out = Path(__file__).parent.parent / "src" / "nikon_browser_qt" / "images" / "app-icon.png"
pix.save(str(out), "PNG")
print(f"Saved: {out}")
