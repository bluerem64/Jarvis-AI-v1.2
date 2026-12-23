"""Checks dictation, the window commands, the status report and the core on the real screen. Run by hand:

    .venv\\Scripts\\python.exe tests\\live_extras.py [--weather] [folder for pictures]

Close Jarvis first. For about 20 seconds it opens a small text window of its own, writes in it and moves it around, so leave the mouse
and keyboard alone. Nothing is sent and the microphone stays off. Only with --weather, it asks open-meteo.com about Malibu.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

if "--editor" in sys.argv:  # another program, as he never writes in his own windows
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QPlainTextEdit

    file, order = Path(sys.argv[-1]), Path(sys.argv[-1] + ".page")
    app = QApplication([])
    editor = QPlainTextEdit("日本 🙂 🚀 ï °")  # shown once first: Qt mixes up letters that arrive while it is still loading a font for them
    editor.resize(560, 360)
    writing = QTimer(interval=60, singleShot=True, timeout=lambda: file.write_text(editor.toPlainText(), "utf-8"))

    def ready() -> None:
        editor.clear()
        editor.textChanged.connect(writing.start)  # not with every letter: it would fall behind, which other editors don't
        editor.setWindowTitle("Jarvis writing check")

    QTimer.singleShot(700, ready)

    def look() -> None:
        wanted = order.read_text() if order.exists() else "white"
        if wanted != editor.property("page"):
            editor.setProperty("page", wanted)
            editor.setStyleSheet(f"QPlainTextEdit {{ background: {wanted}; color: {'black' if wanted == 'white' else 'white'}; font-size: 15px; }}")

    timer = QTimer(interval=50, timeout=look)
    timer.start()
    editor.show()
    QTimer.singleShot(60_000, app.quit)
    raise SystemExit(app.exec())

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from jarvis import briefing, desktop, dictation, pet, quick, win

pictures = next((Path(a) for a in sys.argv[1:] if not a.startswith("--")), None)
failures = 0


def check(name: str, ok: bool, detail: object = "") -> None:
    global failures
    failures += not ok
    print("PASS" if ok else "FAIL", name, f"({detail})" if detail != "" else "", flush=True)


def main() -> int:
    qt = QApplication([])
    if win.locked():
        print("The screen is locked, so this can't be checked now.")
        return 1
    text = Path(tempfile.mkdtemp(prefix="jarvis-test-")) / "text.txt"
    text.write_text("", "utf-8")
    other = subprocess.Popen([sys.executable, __file__, "--editor", str(text)])

    def until(condition, seconds: float = 4.0) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            qt.processEvents()
            if condition():
                return True
            time.sleep(0.01)
        return False

    def settle(seconds: float) -> None:
        until(lambda: False, seconds)

    def mine() -> bool:
        return win.window_title(win.foreground()) == "Jarvis writing check"

    def written() -> str:
        try:
            return text.read_text("utf-8")
        except OSError:
            return ""

    try:
        if not until(mine, 10):
            check("the text window is in front", False, win.window_title(win.foreground()))
            return 1
        hwnd = win.foreground()
        pc = desktop.Desktop()
        pc.last_user_window = hwnd
        said = []
        writer = dictation.Dictation(pc, said.append)
        for phrase in ("Dear Sam.", "New line.", "It's 7 °C here, naïve café, 日本 🙂.", "This goes."):
            writer.hear(phrase)
        whole = "Dear Sam.\nIt's 7 °C here, naïve café, 日本 🙂. This goes."
        check("writes every letter, and a new line", until(lambda: written() == whole), repr(written()))
        settle(0.2)
        x, y = win.cursor()
        win.set_cursor(x + 9, y + 9)  # a nudge is no reason to forget what he wrote
        settle(0.1)
        writer.hear("Scratch that.")
        check("takes back the last piece and no more", until(lambda: written() == whole.removesuffix(" This goes.")), repr(written()))
        settle(0.2)
        win.type_char("x")  # as if by hand
        settle(0.2)
        writer.hear("Scratch that.")
        check("leaves what it didn't write", until(lambda: bool(said)) and written().endswith("🙂.x"), said)
        writer.stop()

        if hasattr(win, "arrange_window"):
            def say(words: str) -> str:
                return quick.do(quick.understand(words, lambda name: None), pc)

            middle = win.window_center
            areas = [(a.left, a.right) for a in win._work_areas()]
            home = next(i for i, (left, right) in enumerate(areas) if left <= middle(hwnd)[0] < right)
            left, right = areas[home]
            say("Snap this window to the left")
            check("on the left", until(lambda: abs(middle(hwnd)[0] - (left + (right - left) // 4)) < 25), middle(hwnd))
            say("Snap this window to the right")
            check("on the right", until(lambda: abs(middle(hwnd)[0] - (left + 3 * (right - left) // 4)) < 25), middle(hwnd))
            answer = say("Move this to the other screen")
            if len(areas) > 1:
                there = areas[(home + 1) % len(areas)]
                check("on the other screen", until(lambda: there[0] <= middle(hwnd)[0] < there[1]), middle(hwnd))
            else:
                check("there is no other screen", "only one" in answer)
            say("Maximize this")
            check("large", until(lambda: bool(win.user32.IsZoomed(hwnd))))
            say("Restore this window")
            check("its size again", until(lambda: not win.user32.IsZoomed(hwnd)))
            say("Minimize this window")
            check("out of the way", until(lambda: bool(win.user32.IsIconic(hwnd))))
            win.arrange_window(hwnd, "restore")
            win.focus(hwnd)
            until(mine, 2)

        small = pet.Pet("core", "large")
        small.refresh_motion()
        place = qt.primaryScreen().availableGeometry().topLeft() + QPoint(500, 320)
        if hasattr(win, "arrange_window"):  # under him, whatever display it was on
            win.user32.SetWindowPos(hwnd, None, 300, 200, 700, 500, 0x4)
        small.move(place)
        small.appear()
        for page, bright in (("white", True), ("#101216", False), ("white", True)):
            Path(str(text) + ".page").write_text(page)

            def seen() -> bool:
                small.look_behind()
                return small._page_bright is bright

            check(f"the core on {page}", until(seen, 4))
            settle(0.6)
            if pictures:
                small.grab().save(str(pictures / f"core live {page.strip('#')}.png"))
        took = time.perf_counter()
        for _ in range(50):
            small.repaint()
        took = (time.perf_counter() - took) / 50 * 1000
        check("drawn quickly", took < 12, f"{took:.1f} ms")
        small.hide()

        report = briefing.status()
        check("a status report", len(report.rows) >= 4 and bool(report.words), " | ".join(f"{r.name} {r.value}" for r in report.rows))
        if "--weather" in sys.argv:
            sky = briefing.weather("Malibu", True)
            check("the weather", sky.town == "Malibu" and -20 < sky.degrees < 130, sky.words())
    finally:
        other.kill()
    print(f"{failures} failed")
    return min(1, failures)


if __name__ == "__main__":
    raise SystemExit(main())