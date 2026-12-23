"""Checks that the microphone is let go while the Mac should sleep, and taken up again. Run by hand:

    open -n Jarvis.app --args --check live_mac_rest

It only pretends to be on battery with the screen off. No sound is kept. What it found is written to data/check.txt.
"""

import os
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import config, win
from jarvis.microphone import Microphone

report = (config.ROOT / "data" / "check.txt").open("w", encoding="utf-8")


def check(name: str, ok: bool, detail: object = "") -> None:
    print("PASS" if ok else "FAIL", name, f"({detail})" if detail != "" else "", file=report, flush=True)


def keeps_awake() -> list[str]:
    lines = subprocess.run(["pmset", "-g", "assertions"], capture_output=True, text=True).stdout.splitlines()
    return [after.strip() for line, after in zip(lines, lines[1:]) if "coreaudiod" in line and "PreventUserIdleSystemSleep" in line]


try:
    check("can tell battery and screen", not win.saving_power(), f"{win.saving_power()}, {win._power.IOPSGetTimeRemainingEstimate()}")
    resting, live, heard = [False], [True], []
    win.saving_power = lambda: resting[0]

    def listen() -> None:
        for frame in Microphone().frames(lambda: live[0]):
            if frame.any():
                heard.append(time.monotonic())

    threading.Thread(target=listen, daemon=True).start()
    time.sleep(5)
    check("listens", len(heard) > 60, len(heard))
    during = keeps_awake()
    resting[0] = True
    time.sleep(2.5)
    count = len(heard)
    for _ in range(12):
        time.sleep(1)
        after = keeps_awake()
        if not after:
            break
    check("hears nothing while resting", len(heard) == count)
    check("sound no longer keeps the Mac awake", not after, f"before {during}, after {after}")
    resting[0], began = False, time.monotonic()
    time.sleep(4)
    check("listens again", len(heard) > count, f"after {heard[count] - began:.1f} s" if len(heard) > count else "")
except Exception as err:
    check("no unexpected error", False, repr(err))
finally:
    print("done", file=report, flush=True)
    report.close()
    os._exit(0)
