"""Tries the parts of mac.py that can only be tried by pressing keys, clicking and locking the screen, on a Mac that GitHub lends out.

Never run this on someone's own Mac: it presses, clicks and locks it.
"""

import os
import subprocess
import sys
import time
from pathlib import Path

if not os.environ.get("GITHUB_ACTIONS") or sys.platform != "darwin":
    raise SystemExit("Only for a Mac of GitHub's.")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import win

problems = []


def expect(what: str, good: bool) -> None:
    print("OK    " if good else "WRONG ", what)
    if not good:
        problems.append(what)


print("macOS", subprocess.run(["sw_vers", "-productVersion"], capture_output=True, text=True).stdout.strip())
for command in ("route -n get default", "route -n get -inet6 default", "memory_pressure -Q", "sysctl kern.boottime hw.memsize",
                "ps -axo rss=,comm= -r | head -12", "ps -axo rss=,comm= | awk '{print length}' | sort -n | tail -1",
                "ps -axwwo rss=,comm= | awk '{print length}' | sort -n | tail -1", "top -l 2 -n 0 -s 1 | grep CPU",
                "LC_ALL=de_DE.UTF-8 top -l 1 -n 0 | grep CPU"):
    done = subprocess.run(command, shell=True, capture_output=True, text=True)
    print(f"$ {command}\n{(done.stdout + done.stderr).rstrip()}")
for name in ("locked", "touched", "processor_load", "memory", "online", "running_for", "heaviest", "battery", "saving_power"):
    print(f"{name}() = {getattr(win, name)()}")
print("Animations on:", win.animations_on())
began = time.monotonic()
[time.sleep(0.04) for _ in range(50)]
print(f"50 pieces of 0.04 s of sleep took {time.monotonic() - began:.2f} s instead of 2")
print("Allowed to use the mouse and keyboard:", win.allowed(win.CONTROL))


def changes(do) -> bool:
    before = win.touched()
    do()
    time.sleep(0.3)
    return win.touched() != before


def click() -> None:
    win.button("left", True)
    win.button("left", False)


expect("touched() stays the same while nothing happens", not changes(lambda: None))
if win.allowed(win.CONTROL):
    expect("touched() stays the same when only the mouse moves", not changes(lambda: win.set_cursor(700, 500)))
    expect("the mouse went there", win.cursor() == (700, 500))
    expect("touched() notices a key", changes(lambda: win.press(win.parse_combo("f16"))))
    expect("touched() notices typing", changes(lambda: win.type_char("é")))
    expect("touched() notices a click", changes(click))
else:
    print("::warning::This Mac didn't let him press anything, so touched() was only read.")

expect("locked() is False while it isn't", win.locked() is False)
if win.allowed(win.CONTROL):
    win.lock_screen()
    end = time.monotonic() + 20
    while not win.locked() and time.monotonic() < end:
        time.sleep(0.5)
    print(win.Quartz.CGSessionCopyCurrentDictionary())
    expect("locked() notices that it is locked", win.locked() is True)

raise SystemExit(f"{len(problems)} wrong." if problems else 0)
