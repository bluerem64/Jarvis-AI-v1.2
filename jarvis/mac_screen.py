"""Pictures of the screen without Jarvis in them, through ScreenCaptureKit.

`picture` is for the AI: a place on the screen at full sharpness. `grab` is for the glass, many times a second.
Both need the Screen Recording permission. Without it, `picture` says so and the glass is plain and dark.
"""

import os
import threading
import time

import numpy as np
import objc
import Quartz
import ScreenCaptureKit as Kit
from Foundation import NSObject
from PIL import Image

from . import win

win.one_at_a_time()

BGRA = int.from_bytes(b"BGRA")
ASLEEP = "The screen is asleep, or a display has just been connected or taken away. Wake it and try again."
WAKING = (0.1, 0.3, 0.6)  # seconds between looks for a display that is only just waking up
KEEP_SECONDS = 1.5  # a stream that nobody looks at any more ends after this
GLANCE = 320  # pixels across
FRAMES = 30  # a second, at most, and none while nothing changes
PLAIN = (38, 32, 27)  # blue, green, red
HURRY = 0.6  # seconds that the window may wait for a picture. Meanwhile it doesn't answer to clicks
BREAK = 3.0  # seconds without another try after that. The glass thread goes on trying, and brings the picture


def _wait_for(ask, seconds: float = 3.0):
    """ScreenCaptureKit answers on a thread of its own."""
    done, answer = threading.Event(), []

    def answered(value, error) -> None:
        answer.extend((value, error))
        done.set()

    ask(answered)
    if not done.wait(seconds):
        raise OSError("macOS did not answer.")
    if answer[0] is None:
        raise OSError(str(answer[1].localizedDescription()) if answer[1] else "macOS gave no picture.")
    return answer[0]


# --- what to leave out ----------------------------------------------------------------

_lock = threading.Lock()
_known: tuple[float, dict[int, object]] = -100.0, {}  # when they were made, and a filter for each display


def _filters(newest: float, seconds: float = 3.0) -> dict[int, object]:
    """Everything on a display but Jarvis's panel, marks and mouse light. His Settings window stays in."""
    global _known
    end = time.monotonic() + seconds
    if not _lock.acquire(timeout=seconds):
        raise OSError("macOS did not answer.")
    try:
        if time.monotonic() - _known[0] < newest:
            return _known[1]
        content = _wait_for(lambda answered: Kit.SCShareableContent
                            .getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(False, False, answered), max(0.05, end - time.monotonic()))
        me, hidden = os.getpid(), win.hidden_windows()
        mine = [app for app in content.applications() if app.processID() == me]
        stay = [w for w in content.windows() if w.owningApplication() and w.owningApplication().processID() == me
                and w.isOnScreen() and w.title() and w.windowID() not in hidden]
        found = {d.displayID(): Kit.SCContentFilter.alloc().initWithDisplay_excludingApplications_exceptingWindows_(d, mine, stay)
                 for d in content.displays()}
        _known = time.monotonic() if mine else -100.0, found
        return found
    finally:
        _lock.release()


def _plan(box: tuple[float, float, float, float], newest: float, patient: bool = False, seconds: float = 3.0):
    """For a place in points: the filter and settings that capture it, and by how much it sticks out of the display."""
    left, top, width, height = box
    _error, displays, _count = Quartz.CGGetDisplaysWithPoint((left + width / 2, top + height / 2), 1, None, None)
    display = displays[0] if displays else Quartz.CGMainDisplayID()
    chosen = _filters(newest, seconds).get(display)
    for pause in WAKING if patient else (0,):
        if chosen is None:
            time.sleep(pause)
            chosen = _filters(0, seconds).get(display)
    if chosen is None:
        raise OSError(ASLEEP)
    bounds, ratio = Quartz.CGDisplayBounds(display), chosen.pointPixelScale()
    x0, y0 = max(0.0, left - bounds.origin.x), max(0.0, top - bounds.origin.y)
    x1 = min(bounds.size.width, left - bounds.origin.x + width)
    y1 = min(bounds.size.height, top - bounds.origin.y + height)
    if x1 - x0 < 1 or y1 - y0 < 1:
        raise OSError("That place is not on a display.")
    settings = Kit.SCStreamConfiguration.alloc().init()
    settings.setSourceRect_(((x0, y0), (x1 - x0, y1 - y0)))
    settings.setWidth_(round((x1 - x0) * ratio))
    settings.setHeight_(round((y1 - y0) * ratio))
    settings.setPixelFormat_(BGRA)
    settings.setShowsCursor_(False)
    outside = [round(max(0, part) * ratio) for part in (
        y0 - (top - bounds.origin.y), top - bounds.origin.y + height - y1, x0 - (left - bounds.origin.x),
        left - bounds.origin.x + width - x1)]
    return chosen, settings, ((outside[0], outside[1]), (outside[2], outside[3]), (0, 0))


def _shot(chosen, settings, seconds: float = 3.0) -> np.ndarray:
    image = _wait_for(lambda answered: Kit.SCScreenshotManager
                      .captureImageWithFilter_configuration_completionHandler_(chosen, settings, answered), seconds)
    width, height, stride = Quartz.CGImageGetWidth(image), Quartz.CGImageGetHeight(image), Quartz.CGImageGetBytesPerRow(image)
    data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(image))
    return np.frombuffer(data, np.uint8)[:stride * height].reshape(height, stride)[:, :width * 4].reshape(height, width, 4)[:, :, :3]


def picture(box: tuple[int, int, int, int]) -> Image.Image:
    """What is there, from (left, top) to (right, bottom)."""
    if not win.allowed(win.SCREEN):
        raise OSError(win.NO_SCREEN)
    left, top, right, bottom = box
    chosen, settings, _outside = _plan((left, top, right - left, bottom - top), 0, patient=True)
    settings.setColorSpaceName_(Quartz.kCGColorSpaceSRGB)
    return Image.fromarray(_shot(chosen, settings)[:, :, ::-1].copy())


def glance(box: tuple[int, int, int, int], across: int = GLANCE) -> np.ndarray | None:
    """The same place, small and quick: only to see whether something is still moving there."""
    left, top, right, bottom = box
    try:
        chosen, settings, _outside = _plan((left, top, right - left, bottom - top), 5)
        settings.setWidth_(across)
        settings.setHeight_(max(1, round(across * (bottom - top) / (right - left))))
        return _shot(chosen, settings)
    except OSError:
        return None


# --- for the glass ----------------------------------------------------------------------

class _Frames(NSObject, protocols=[objc.protocolNamed("SCStreamOutput"), objc.protocolNamed("SCStreamDelegate")]):
    """Receives a stream's pictures, and keeps the newest."""

    newest, ended = None, False

    def stream_didOutputSampleBuffer_ofType_(self, _stream, sample, _kind) -> None:
        pixels = Quartz.CMSampleBufferGetImageBuffer(sample) if hasattr(Quartz, "CMSampleBufferGetImageBuffer") else _pixels(sample)
        if pixels is None:
            return  # nothing has changed
        Quartz.CVPixelBufferLockBaseAddress(pixels, 1)
        try:
            width, height = Quartz.CVPixelBufferGetWidth(pixels), Quartz.CVPixelBufferGetHeight(pixels)
            stride = Quartz.CVPixelBufferGetBytesPerRow(pixels)
            data = np.frombuffer(Quartz.CVPixelBufferGetBaseAddress(pixels).as_buffer(stride * height), np.uint8)
            self.newest = data.reshape(height, stride)[:, :width * 4].reshape(height, width, 4)[:, :, :3].copy()
        finally:
            Quartz.CVPixelBufferUnlockBaseAddress(pixels, 1)

    def stream_didStopWithError_(self, _stream, _error) -> None:
        self.ended = True


def _pixels(sample):
    from CoreMedia import CMSampleBufferGetImageBuffer

    return CMSampleBufferGetImageBuffer(sample)


class _Live:
    """The place behind the panel, followed by one stream for as long as somebody looks."""

    def __init__(self) -> None:
        self.box, self.stream, self.frames, self.outside = None, None, None, None
        self.looked = 0.0

    def look(self, box) -> np.ndarray | None:
        self.looked = time.monotonic()
        if box != self.box or self.frames.ended:
            self.end()
            chosen, settings, self.outside = _plan(box, 5)
            settings.setMinimumFrameInterval_((1, FRAMES, 1, 0))
            settings.setQueueDepth_(3)
            self.frames = _Frames.alloc().init()
            self.stream = Kit.SCStream.alloc().initWithFilter_configuration_delegate_(chosen, settings, self.frames)
            self.stream.addStreamOutput_type_sampleHandlerQueue_error_(self.frames, Kit.SCStreamOutputTypeScreen, None, None)
            self.stream.startCaptureWithCompletionHandler_(lambda _error: None)
            self.box = box
            threading.Thread(target=self._end_when_alone, args=(self.stream,), daemon=True).start()
        return self.frames.newest

    def end(self) -> None:
        if self.stream:
            self.stream.stopCaptureWithCompletionHandler_(lambda _error: None)
        self.box = self.stream = None

    def _end_when_alone(self, stream) -> None:
        while self.stream is stream:
            time.sleep(0.5)
            if time.monotonic() - self.looked > KEEP_SECONDS and self.stream is stream:
                self.end()


_live = _Live()
_break_until = 0.0


def grab(x: int, y: int, width: int, height: int, ratio: float) -> np.ndarray:
    """What is on the screen there, as blue, green, red. All sizes in pixels, `ratio` of them to a point."""
    global _break_until
    hurry, began = threading.current_thread() is threading.main_thread(), time.monotonic()
    try:
        if not win.allowed(win.SCREEN) or hurry and began < _break_until:
            raise OSError
        box, seen = (x / ratio, y / ratio, width / ratio, height / ratio), None
        if threading.current_thread().name == "glass":  # it looks again and again
            seen, outside = _live.look(box), _live.outside
        if seen is None:
            chosen, settings, outside = _plan(box, 5, seconds=HURRY if hurry else 3.0)
            seen = _shot(chosen, settings, max(0.05, began + HURRY - time.monotonic()) if hurry else 3.0)
    except OSError:
        if hurry and time.monotonic() - began >= HURRY * 0.9:
            _break_until = time.monotonic() + BREAK
        return np.full((height, width, 3), PLAIN, np.uint8)
    if any(outside[0]) or any(outside[1]):
        seen = np.pad(seen, outside, "edge")
    if seen.shape[:2] != (height, width):  # rounding, by a pixel
        seen = np.pad(seen, ((0, max(0, height - seen.shape[0])), (0, max(0, width - seen.shape[1])), (0, 0)), "edge")
    return seen[:height, :width]
