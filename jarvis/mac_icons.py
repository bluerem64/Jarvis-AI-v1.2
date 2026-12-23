"""The icons on the glass, from Apple's SF Symbols. On Windows they are letters of an icon font (see controls.py)."""

import math
from functools import lru_cache

import AppKit
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QImage, QPainter

NAMES = {"\ue720": "mic.fill", "\uec54": "mic.slash", "\ue74a": "arrow.up", "\ue71a": "stop.fill", "\ue712": "ellipsis",
         "\ue73e": "checkmark", "\ue70d": "chevron.down"}
HEAVY = {"\ue74a", "\ue73e", "\ue70d"}  # thin lines that need to be a little bolder


@lru_cache(maxsize=64)
def _shape(glyph: str, size: float, ratio: float) -> QImage | None:
    """The icon in black, at the size a letter of that font size would have."""
    image = AppKit.NSImage.imageWithSystemSymbolName_accessibilityDescription_(NAMES[glyph], None)
    if image is None:
        return None
    weight = AppKit.NSFontWeightSemibold if glyph in HEAVY else AppKit.NSFontWeightRegular
    image = image.imageWithSymbolConfiguration_(
        AppKit.NSImageSymbolConfiguration.configurationWithPointSize_weight_(size * 0.94, weight))
    wide, high = math.ceil(image.size().width * ratio), math.ceil(image.size().height * ratio)
    bitmap = AppKit.NSBitmapImageRep.alloc(
    ).initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, wide, high, 8, 4, True, False, AppKit.NSDeviceRGBColorSpace, wide * 4, 32)
    AppKit.NSGraphicsContext.saveGraphicsState()
    AppKit.NSGraphicsContext.setCurrentContext_(AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(bitmap))
    image.drawInRect_(((0, 0), (wide, high)))
    AppKit.NSGraphicsContext.restoreGraphicsState()
    shape = QImage(bytes(bitmap.bitmapData()), wide, high, wide * 4, QImage.Format.Format_RGBA8888_Premultiplied).convertToFormat(
        QImage.Format.Format_ARGB32_Premultiplied)
    shape.setDevicePixelRatio(ratio)
    return shape


def draw(p: QPainter, rect: QRectF, glyph: str, size: float, color: QColor) -> None:
    ratio = p.device().devicePixelRatio()
    shape = _shape(glyph, size, ratio)
    if shape is None:
        return
    lit = QImage(shape)
    q = QPainter(lit)
    q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    q.fillRect(QRectF(QPointF(0, 0), shape.deviceIndependentSize()), color)
    q.end()
    wide, high = shape.width() / ratio, shape.height() / ratio
    at = rect.center() - QPointF(wide / 2, high / 2)
    p.drawImage(QPointF(round(at.x() * ratio) / ratio, round(at.y() * ratio) / ratio), lit)
