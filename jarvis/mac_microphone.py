"""The microphone as macOS offers it for calls: without the Mac's own sound, and with less noise.

That is what lets someone talk over Jarvis: his voice, music and videos are taken out of what is heard. It follows the
microphone chosen in System Settings, also when that changes or is unplugged.

On battery with the screen off, it lets go of the microphone: the owner chose a Mac that can sleep over one that hears.
"""

import ctypes
import queue
import time
from collections.abc import Callable, Iterator

import AVFoundation as AV
import numpy as np
from Foundation import NSNotificationCenter, NSOperationQueue

from . import win

win.one_at_a_time()

RATE = 16_000
FRAME = 512  # 32 ms
TRIES = 2  # with Apple's voice processing, before going on without it
NOTHING_SECONDS = 3  # without any sound data, the microphone has gone
CLOSING_SECONDS = 12  # of silence before a rest: it ends the phrase, and the time in which his name isn't needed


class _Resampler:
    """From the microphone's rate to RATE: takes out what is too high for it, then picks the values in between."""

    def __init__(self, rate: float) -> None:
        self.step = rate / RATE
        half = round(rate * 0.0015)
        at = np.arange(-half, half + 1)
        cut = min(7600 / rate, 0.49)
        self.filter = (2 * cut * np.sinc(2 * cut * at) * np.blackman(2 * half + 1)).astype(np.float32)
        self.filter /= self.filter.sum()
        self.rest = np.zeros(2 * half, np.float32)
        self.at = 0.0  # of the next value, in filtered samples of the coming piece

    def __call__(self, sound: np.ndarray) -> np.ndarray:
        if self.step == 1:
            return sound
        sound = np.concatenate([self.rest, sound])
        if sound.size < self.filter.size + 1:
            self.rest = sound
            return sound[:0]
        smooth = np.convolve(sound, self.filter, "valid")
        places = np.arange(self.at, smooth.size - 1, self.step)
        out = np.interp(places, np.arange(smooth.size), smooth).astype(np.float32)
        following = (places[-1] + self.step if places.size else self.at)
        used = min(int(following), smooth.size)
        self.rest, self.at = sound[used:], following - used
        return out


def _let_the_mac_sleep() -> None:
    """An open microphone keeps a Mac awake. This takes back Jarvis's own part in that.

    macOS's historicalaudiod may still keep it awake while any microphone is open. Closing the lid always works.
    """
    class Address(ctypes.Structure):
        _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]

    sleeping_is_allowed = Address(int.from_bytes(b"slep"), int.from_bytes(b"glob"), 0)
    audio = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    audio.AudioObjectSetPropertyData(1, ctypes.byref(sleeping_is_allowed), 0, None, 4, ctypes.byref(ctypes.c_uint32(1)))


class Microphone:
    def __init__(self, voice: bool = True) -> None:
        self.voice = voice  # Apple's voice processing
        self.removes_echo = False  # known once frames arrive
        self.excused = False  # while no sound is expected, so that nobody calls it broken
        self._failed = 0  # times in a row that Apple's voice processing gave nothing

    def frames(self, live: Callable[[], bool]) -> Iterator[np.ndarray]:
        """Sound as it is heard, in pieces of FRAME samples, for as long as `live` says so."""
        self.excused = True
        try:
            self._wait_for_permission(live)
        finally:
            self.excused = False
        _let_the_mac_sleep()
        silence = np.zeros(FRAME, np.float32)
        while live():
            if win.saving_power():
                for _ in range(CLOSING_SECONDS * RATE // FRAME):
                    yield silence
                self.excused = True
                while live() and win.saving_power():
                    time.sleep(0.5)
                self.excused = False
                yield silence  # so that the time without sound doesn't count as a broken microphone
            else:
                yield from self._read(live)

    @staticmethod
    def _wait_for_permission(live: Callable[[], bool]) -> None:
        kind = AV.AVMediaTypeAudio
        if AV.AVCaptureDevice.authorizationStatusForMediaType_(kind) == 0:
            AV.AVCaptureDevice.requestAccessForMediaType_completionHandler_(kind, lambda _granted: None)
            while live() and AV.AVCaptureDevice.authorizationStatusForMediaType_(kind) == 0:
                time.sleep(0.2)
        if live() and AV.AVCaptureDevice.authorizationStatusForMediaType_(kind) != 3:
            raise PermissionError("macOS doesn't let Jarvis use the microphone")

    def _read(self, live: Callable[[], bool]) -> Iterator[np.ndarray]:
        engine = AV.AVAudioEngine.alloc().init()
        node = engine.inputNode()
        wanted = self.voice and self._failed < TRIES  # some microphones only work without it. Better to hear than to hear well
        self.removes_echo = wanted and self._process_voice(node)
        self._failed += wanted  # until sound arrives
        sound_format = node.outputFormatForBus_(0)
        if not sound_format.sampleRate() or not sound_format.channelCount():
            raise OSError("There is no microphone")
        pieces: queue.SimpleQueue = queue.SimpleQueue()

        def arrived(buffer, _when) -> None:
            count = buffer.frameLength()
            first = buffer.floatChannelData()[0]  # with voice processing, the others are the raw microphones
            pieces.put(np.frombuffer(first.as_buffer(count), np.float32, count).copy())

        changed: list[bool] = []
        center = NSNotificationCenter.defaultCenter()
        watcher = center.addObserverForName_object_queue_usingBlock_(
            AV.AVAudioEngineConfigurationChangeNotification, engine, NSOperationQueue.alloc().init(), lambda _note: changed.append(True))
        node.installTapOnBus_bufferSize_format_block_(0, 1024, sound_format, arrived)
        engine.prepare()
        try:
            started, error = engine.startAndReturnError_(None)
            if not started:
                raise OSError(f"The microphone did not start: {error.localizedDescription() if error else 'no reason given'}")
            resample, rest, heard = _Resampler(sound_format.sampleRate()), np.zeros(0, np.float32), time.monotonic()
            looked = heard
            while live() and not changed:  # another microphone was chosen: begin again with that one
                if time.monotonic() - looked > 1:
                    looked = time.monotonic()
                    if win.saving_power():
                        return
                try:
                    piece = pieces.get(timeout=0.2)
                except queue.Empty:
                    if time.monotonic() - heard > NOTHING_SECONDS:
                        return
                    continue
                heard = time.monotonic()
                if wanted:
                    self._failed = 0
                rest = np.concatenate([rest, resample(piece)])
                while rest.size >= FRAME:
                    yield rest[:FRAME]
                    rest = rest[FRAME:]
            if changed:
                self._failed = 0  # the new one may be able to
        finally:
            center.removeObserver_(watcher)
            node.removeTapOnBus_(0)
            engine.stop()

    @staticmethod
    def _process_voice(node) -> bool:
        """Whether macOS takes the Mac's own sound out for us. It is asked to turn other apps down as little as it can."""
        done, _error = node.setVoiceProcessingEnabled_error_(True, None)
        if not done:
            return False
        quietly = AV.AVAudioVoiceProcessingOtherAudioDuckingConfiguration(False, AV.AVAudioVoiceProcessingOtherAudioDuckingLevelMin)
        node.setVoiceProcessingOtherAudioDuckingConfiguration_(quietly)
        return True
