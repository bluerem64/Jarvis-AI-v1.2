"""Checks what only works with Jarvis's own permissions on this Mac. Run by hand:

    open -n Jarvis.app --args --check live_mac

It shows a small colored window and Jarvis's panel for a few seconds, and writes what it found to data/check.txt.
It doesn't touch the mouse, the keyboard or the microphone.
"""

import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget

from jarvis import config, mac_screen, win

report = (config.ROOT / "data" / "check.txt").open("w", encoding="utf-8")
scratch = Path(tempfile.mkdtemp(prefix="jarvis-test-"))
config.DATA, config.SETTINGS_FILE = scratch, scratch / "settings.json"


def check(name: str, ok: bool, detail: object = "") -> None:
    print("PASS" if ok else "FAIL", name, f"({detail})" if detail != "" else "", file=report, flush=True)


def main() -> None:
    from jarvis.panel import Panel

    app = QApplication([])
    win.full_speed()
    for what in win.PANES:
        check(f"allowed: {what}", win.allowed(what))
    if not win.allowed(win.SCREEN):
        return

    def settle(seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            time.sleep(0.004)

    behind = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
    behind.setStyleSheet("background: #FF00FF")
    behind.setWindowTitle("Jarvis check")
    behind.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    area = app.primaryScreen().availableGeometry()
    behind.setGeometry(area.x() + 200, area.y(), area.width() - 400, 260)
    behind.show()
    settle(0.4)
    panel = Panel(config.Settings())
    started = time.monotonic()
    panel.appear(activate=False)
    check("panel opens quickly", time.monotonic() - started < 0.35, f"{time.monotonic() - started:.2f} s")
    settle(1.0)
    bar = panel._bar.translated(panel.pos())
    box = bar.x(), bar.y(), bar.right() + 1, bar.bottom() + 1

    def share_of(color) -> float:
        shot = np.asarray(mac_screen.picture(box)).astype(int)
        return float((np.abs(shot - color).max(-1) < 40).mean())

    ratio = app.primaryScreen().devicePixelRatio()
    check("sharp pictures", mac_screen.picture(box).size == (round(bar.width() * ratio), round(bar.height() * ratio)),
          mac_screen.picture(box).size)
    check("the panel is not in its own pictures", share_of((255, 0, 255)) > 0.99, f"{share_of((255, 0, 255)):.3f}")
    times = []
    for _ in range(6):
        started = time.monotonic()
        mac_screen.picture(box)
        times.append(time.monotonic() - started)
    check("pictures are quick", sorted(times)[3] < 0.3, f"{sorted(times)[3] * 1000:.0f} ms")

    seen: list[float] = []  # how long the glass takes to show a change behind it

    def follow() -> None:
        spot = panel._spots()[0]
        size = spot.x, spot.y, spot.width, spot.height, spot.ratio
        end = time.monotonic() + 4
        while time.monotonic() < end:
            if changed[0] and mac_screen.grab(*size)[40, 200, 1] > 200:
                seen.append(time.monotonic() - changed[0])
                return
            mac_screen.grab(*size)
            time.sleep(0.004)

    panel.backdrop.rest()
    settle(0.3)
    changed = [0.0]
    looking = threading.Thread(target=follow, name="glass")
    looking.start()
    settle(1.0)
    behind.setStyleSheet("background: #00FF00")
    changed[0] = time.monotonic()
    while looking.is_alive():
        settle(0.02)
    check("the glass follows what is behind it", bool(seen) and seen[0] < 0.15, f"{seen[0] * 1000:.0f} ms" if seen else "never")

    used, clock = time.process_time(), time.monotonic()
    panel.backdrop.watch(panel._spots(), panel.look)
    settle(3)
    check("little work at rest", (time.process_time() - used) / (time.monotonic() - clock) < 0.25,
          f"{(time.process_time() - used) / (time.monotonic() - clock):.0%} of one core, this loop included")
    check("green shows through the glass", panel._panes["bar"].image(200, 40, 20).pixelColor(60, 10).green() > 120)


try:
    main()
except Exception as err:
    check("no unexpected error", False, repr(err))
finally:
    print("done", file=report, flush=True)
    report.close()
    import os

    os._exit(0)
