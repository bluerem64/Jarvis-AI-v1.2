"""Draws the icon of Jarvis.app: python mac/icon.py <file.icns>"""

import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPen, QRadialGradient

ACCENT = QColor("#6FD3FF")


def draw(side: int) -> QImage:
    image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(side / 1024, side / 1024)
    p.setPen(Qt.PenStyle.NoPen)
    ground = QLinearGradient(0, 100, 0, 924)
    ground.setColorAt(0, QColor("#1D2B35"))
    ground.setColorAt(1, QColor("#080D11"))
    p.setBrush(ground)
    p.drawRoundedRect(QRectF(100, 100, 824, 824), 186, 186)
    middle = QPointF(512, 512)
    for radius, strength in ((380, 0.30), (170, 0.75)):
        glow = QRadialGradient(middle, radius)
        for at, part in ((0, 1.0), (0.5, 0.35), (1, 0.0)):
            color = QColor(ACCENT)
            color.setAlphaF(strength * part)
            glow.setColorAt(at, color)
        p.setBrush(glow)
        p.drawEllipse(middle, radius, radius)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(ACCENT, 34))
    p.drawEllipse(middle, 212, 212)
    p.setPen(QPen(QColor(111, 211, 255, 170), 16, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    for start in (20, 200):
        p.drawArc(QRectF(212, 212, 600, 600), start * 16, 110 * 16)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("white"))
    p.drawEllipse(middle, 70, 70)
    p.end()
    return image


if __name__ == "__main__":
    app = QGuiApplication(["icon", "-platform", "offscreen"])
    with tempfile.TemporaryDirectory(suffix=".iconset") as folder:
        for size in (16, 32, 128, 256, 512):
            draw(size).save(str(Path(folder, f"icon_{size}x{size}.png")))
            draw(size * 2).save(str(Path(folder, f"icon_{size}x{size}@2x.png")))
        subprocess.run(["iconutil", "-c", "icns", "-o", sys.argv[1], folder], check=True)
