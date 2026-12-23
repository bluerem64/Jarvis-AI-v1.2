"""How much power listening takes on this Mac, in watts, as macOS counts it. Run by hand, on a quiet moment:

    open -n Jarvis.app --args --check live_mac_power

It listens for some 30 seconds. No sound is kept. What it found is written to data/check.txt.
"""

import ctypes
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import config
from jarvis.microphone import Microphone
from jarvis.voice import SpeechDetector

report = (config.ROOT / "data" / "check.txt").open("w", encoding="utf-8")
numbers = (ctypes.c_uint64 * 58)()  # rusage_info_v6
ENERGY = 2 + 40  # ri_energy_nj, after a 16 byte id


def energy() -> float:
    ctypes.CDLL(None).proc_pid_rusage(os.getpid(), 6, numbers)
    return numbers[ENERGY] / 1e9


def measure(name: str, voice: bool, detect: bool, seconds: float = 9) -> None:
    detector, end, before = SpeechDetector(), time.monotonic() + 3 + seconds, None
    for frame in Microphone(voice=voice).frames(lambda: time.monotonic() < end):
        if detect:
            detector(frame)
        if before is None and time.monotonic() > end - seconds:
            before, cpu = energy(), time.process_time()
    print(f"{name}: {(energy() - before) / seconds:.3f} W, {(time.process_time() - cpu) / seconds:.0%} of one core", file=report, flush=True)


try:
    measure("plain microphone", False, False)
    measure("plain microphone, watching for speech", False, True)
    measure("Apple's voice processing, watching for speech", True, True)
except Exception as err:
    print(repr(err), file=report)
finally:
    print("done", file=report, flush=True)
    report.close()
    os._exit(0)
