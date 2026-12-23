"""Checks the real microphone with Jarvis's permission. Run by hand, in a quiet moment:

    open -n Jarvis.app --args --check live_mac_microphone            only listens, for some seconds
    open -n Jarvis.app --args --check live_mac_microphone aloud      also has George speak, to see whether he hears himself

Only loudness and timing are looked at. No sound is kept. What it found is written to data/check.txt.
"""

import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from jarvis import config
from jarvis.microphone import FRAME, RATE, Microphone

report = (config.ROOT / "data" / "check.txt").open("w", encoding="utf-8")


def check(name: str, ok: bool, detail: object = "") -> None:
    print("PASS" if ok else "FAIL", name, f"({detail})" if detail != "" else "", file=report, flush=True)


def listen(microphone: Microphone, seconds: float, start=lambda: None) -> tuple[np.ndarray, list[float]]:
    """Loudness of each frame, and when it came. `start` is called with the first one."""
    levels, times, end = [], [], time.monotonic() + seconds + 3
    for frame in microphone.frames(lambda: time.monotonic() < end):
        if not times:
            end = time.monotonic() + seconds
            start()
        levels.append(float(np.sqrt(np.mean(frame * frame))))
        times.append(time.monotonic())
        assert frame.size == FRAME and frame.dtype == np.float32
    return np.array(levels), times


def decibels(level: float) -> float:
    return 20 * float(np.log10(max(level, 1e-7)))


def quiet() -> None:
    microphone = Microphone()
    began = time.monotonic()
    levels, times = listen(microphone, 5)
    if not times:
        return check("sound arrives", False)
    check("sound arrives", True, f"after {times[0] - began:.2f} s")
    check("in real time", abs(len(times) * FRAME / RATE - 5) < 0.4, f"{len(times) * FRAME / RATE:.2f} s of sound in 5 s")
    gaps = np.diff(times)
    check("in small pieces", gaps.max() < 0.15, f"longest wait {gaps.max() * 1000:.0f} ms")
    check("it is not dead silence", levels.max() > 1e-6, f"{decibels(np.median(levels)):.0f} dB")
    check("macOS takes out its own sound", microphone.removes_echo)


def aloud() -> None:
    """The same sentences, heard with and without Apple's voice processing."""
    import sounddevice

    from jarvis.speech import RATE as SPOKEN
    from jarvis.speech import Engine
    from jarvis.voice import SpeechDetector

    engine = Engine(lambda message: None)
    engine.load()
    clip = engine.sound("Good evening. All systems are running, and the weather tomorrow looks fine for a walk by the sea.", "bm_george")
    heard = {}
    for name, processed in (("raw", False), ("processed", True)):
        detector, voiced, microphone = SpeechDetector(), [], Microphone(voice=processed)

        def play() -> None:
            threading.Timer(1.2, lambda: sounddevice.play(clip, SPOKEN)).start()

        levels, end, started = [], time.monotonic() + 12, 0.0
        for frame in microphone.frames(lambda: time.monotonic() < end):
            if not started:
                started = time.monotonic()
                end = started + 1.2 + clip.size / SPOKEN + 0.6
                play()
            now = time.monotonic() - started
            chance = detector(frame)
            if now > 1.3:
                levels.append(float(np.sqrt(np.mean(frame * frame))))
                voiced.append(chance > 0.5)
        sounddevice.wait()
        heard[name] = decibels(float(np.sqrt(np.mean(np.square(levels))))), float(np.mean(voiced))
        time.sleep(0.5)
    check("without voice processing he would hear himself", heard["raw"][1] > 0.3, f"{heard['raw'][0]:.0f} dB, speech in {heard['raw'][1]:.0%}")
    check("with it he hardly does", heard["processed"][1] < 0.1, f"{heard['processed'][0]:.0f} dB, speech in {heard['processed'][1]:.0%}")


try:
    aloud() if "aloud" in sys.argv else quiet()
except Exception as err:
    check("no unexpected error", False, repr(err))
finally:
    print("done", file=report, flush=True)
    report.close()
    os._exit(0)
