"""For one run only: why three things are different on GitHub's computers."""

import base64
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]


def show(name, file):
    from PIL import Image

    small = Image.open(file).convert("RGB")
    small.thumbnail((800, 600))
    small.save(buffer := io.BytesIO(), "JPEG", quality=50)
    print(f"PICTURE-{name}", base64.b64encode(buffer.getvalue()).decode())


SPY = '''
import sys, threading, time, traceback
from pathlib import Path
DATA = Path(%r)
if sys.argv[:1] and "jarvis" in " ".join(sys.orig_argv + sys.argv) or getattr(sys, "frozen", False) or "Jarvis" in sys.executable or True:
    began = time.monotonic()
    out = open(DATA / ("spy-%%d.txt" %% __import__("os").getpid()), "a", buffering=1)
    def hook(event, args):
        if event.startswith("socket.") or event == "subprocess.Popen":
            where = " < ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in reversed(traceback.extract_stack()[:-1][-7:]))
            out.write(f"{time.monotonic() - began:.2f} {event} {args!r:.200} | {where}\\n")
    sys.addaudithook(hook)
    def naps():
        time.sleep(10)
        t = time.monotonic()
        for _ in range(50): time.sleep(0.04)
        out.write(f"in this process 50 naps of 0.04 s took {time.monotonic() - t:.2f} s\\n")
    threading.Thread(target=naps, daemon=True).start()
    if (DATA / "no_name").exists():
        import socket
        socket.getfqdn = lambda name="": name or "localhost"
'''


def windows_now():
    import Quartz

    return sorted({f"{w.get('kCGWindowOwnerName')} (layer {w.get('kCGWindowLayer')})" for w in
                   Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, 0)})


def network_question():
    site = next((ROOT / ".venv/lib").glob("python3*/site-packages"))
    (site / "zz_spy.py").write_text(SPY % str(DATA))
    (site / "zz_spy.pth").write_text("import zz_spy\n")
    DATA.mkdir(exist_ok=True)
    (DATA / "settings.json").write_text(json.dumps({"always_listen": False}), "utf-8")
    for name in ("without-name-lookup", "as-it-is"):
        (DATA / "no_name").unlink(missing_ok=True)
        if name.startswith("without"):
            (DATA / "no_name").touch()
        for old in DATA.glob("spy-*"):
            old.unlink()
        began = time.time()
        subprocess.run(["/usr/bin/open", str(ROOT / "Jarvis.app")], check=True)
        time.sleep(16)
        print(f"=== {name}", *windows_now(), sep="\n  ")
        subprocess.run(["/usr/sbin/screencapture", "-x", f"/tmp/{name}.png"])
        show(name, f"/tmp/{name}.png")
        for file in DATA.glob("spy-*"):
            print(f"--- {file.name}", file.read_text(), sep="\n")
        subprocess.run(["/usr/bin/pkill", "-f", "Jarvis.app/Contents/MacOS/Jarvis"])
        seen = subprocess.run(["/usr/bin/log", "show", "--style", "compact", "--info", "--debug", "--last", f"{int(time.time() - began) + 1}s",
                               "--predicate", 'eventMessage CONTAINS[c] "local network" OR eventMessage CONTAINS[c] "localnetwork" OR '
                               '(process == "mDNSResponder" AND eventMessage CONTAINS "Jarvis")'], capture_output=True, text=True).stdout
        print("--- the system's log", *[line[:400] for line in seen.splitlines()[:50]], sep="\n")
        time.sleep(1)
    (site / "zz_spy.pth").unlink()
    (DATA / "no_name").unlink(missing_ok=True)


NAPS = "import time; t = time.monotonic(); [time.sleep(0.04) for _ in range(50)]; print(f'{time.monotonic() - t:.2f} s')"


def timers():
    me = str(ROOT / ".venv/bin/python")
    for name, command in {
        "plain": [me, "-c", NAPS],
        "full_speed": [me, "-c", "from jarvis import win; win.full_speed(); " + NAPS],
        "taskpolicy -l 0": ["/usr/sbin/taskpolicy", "-l", "0", me, "-c", NAPS],
        "taskpolicy -l 0 -t 0": ["/usr/sbin/taskpolicy", "-l", "0", "-t", "0", me, "-c", NAPS],
    }.items():
        done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        print(f"50 naps of 0.04 s, {name}: {(done.stdout + done.stderr).strip()[-300:]}")
    for name, before in {"full_speed": "from jarvis import win; win.full_speed(); ", "plain": ""}.items():
        code = before + "import sys, runpy; sys.path.insert(0, 'tests'); sys.argv = ['test_speech.py']; runpy.run_path('tests/test_speech.py', run_name='__main__')"
        done = subprocess.run([me, "-c", code], cwd=ROOT, capture_output=True, text=True)
        print(f"test_speech, {name}:", done.stderr[-1500:], sep="\n")


def the_mouse():
    import unittest

    import test_pet
    from jarvis import panel
    from PySide6.QtGui import QCursor

    real = panel.Panel.enterEvent
    began = time.monotonic()

    def enter(self, event):
        print(f"   {time.monotonic() - began:.2f} the real mouse at {QCursor.pos().toTuple()} came into the conversation at {self.geometry().getRect()}, "
              f"fading: {self.fading}")
        real(self, event)

    panel.Panel.enterEvent = enter
    print("The mouse is at", QCursor.pos().toTuple(), "on", test_pet.QT.primaryScreen().geometry().getRect())
    for name in ("test_leaves_after_a_call_when_listening_is_turned_off", "test_called_by_name", "test_something_new_ends_the_fading"):
        for _ in range(5):
            result = unittest.TestResult()
            unittest.defaultTestLoader.loadTestsFromName(f"AppTest.{name}", test_pet).run(result)
            print(name, "OK" if result.wasSuccessful() else "FAILED " + (result.failures + result.errors)[0][1].splitlines()[-1])


if sys.platform == "win32":
    the_mouse()
else:
    timers()
    network_question()
