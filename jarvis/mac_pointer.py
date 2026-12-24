"""The picture of the mouse pointer that macOS shows, for the light around it (mouse.py)."""

import ctypes
import math
import time

import AppKit
import numpy as np
from Foundation import CFPreferencesCopyAppValue

SHARP = 2  # pixels per point in the pictures made here

_graphics = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
_seed = getattr(_graphics, "CGSCurrentCursorSeed", None)  # a number that changes with the pointer. Not documented
_pictures: dict[int, tuple[np.ndarray, tuple[int, int]]] = {}
_now: tuple[object, float, int | None] = None, 0.0, None  # seed, when, handle
_size: tuple[float, float] = 1.0, -100.0


def _larger() -> float:
    """The pointer size from System Settings > Accessibility, which the picture itself doesn't show."""
    global _size
    if time.monotonic() - _size[1] > 5:
        value = CFPreferencesCopyAppValue("mouseDriverCursorSize", "com.apple.universalaccess")
        _size = min(4.0, max(1.0, float(value or 1))), time.monotonic()
    return _size[0]


def keep(cursor) -> int:
    """Draws an NSCursor and returns a handle for `read`."""
    image, hot, scale = cursor.image(), cursor.hotSpot(), SHARP * _larger()
    wide, high = math.ceil(image.size().width * scale), math.ceil(image.size().height * scale)
    bitmap = AppKit.NSBitmapImageRep.alloc(
    ).initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, wide, high, 8, 4, True, False, AppKit.NSDeviceRGBColorSpace, wide * 4, 32)
    AppKit.NSGraphicsContext.saveGraphicsState()
    AppKit.NSGraphicsContext.setCurrentContext_(AppKit.NSGraphicsContext.graphicsContextWithBitmapImageRep_(bitmap))
    image.drawInRect_(((0, 0), (wide, high)))
    AppKit.NSGraphicsContext.restoreGraphicsState()
    solid = np.frombuffer(bytes(bitmap.bitmapData()), np.uint8).reshape(high, wide, 4)[:, :, 3].copy()
    solid[solid < 110] = 0  # the soft shadow under it is not the pointer
    at = round(hot.x * scale), round(hot.y * scale)
    handle = hash((solid.tobytes(), solid.shape, at))
    if len(_pictures) > 64:
        _pictures.clear()
    _pictures[handle] = solid, at
    return handle


def current() -> tuple[int, float] | None:
    """A handle for the pointer on the screen, and the pixels per point of its picture. None if there is none."""
    global _now
    seed, now = _seed() if _seed else None, time.monotonic()
    if seed != _now[0] or now - _now[1] > (1.0 if _seed else 0.1) or _now[2] not in _pictures:
        cursor = AppKit.NSCursor.currentSystemCursor()
        _now = seed, now, keep(cursor) if cursor and cursor.image() else None
    return (_now[2], SHARP) if _now[2] is not None else None


def read(handle: int) -> tuple[np.ndarray, tuple[int, int]]:
    """How solid each pixel of a pointer is, 0 to 255, and the point that clicks. All 0 if it can't be read."""
    return _pictures.get(handle) or (np.zeros((1, 1), np.uint8), (0, 0))
