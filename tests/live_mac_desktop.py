"""Checks real clicks, typing and scrolling on this Mac, with Jarvis's permissions. Run by hand:

    open -n Jarvis.app --args --check live_mac_desktop

It opens its own small window, as an app of its own, and only clicks and types inside it. It takes the mouse for about
15 seconds, so leave the mouse alone until it closes. What it found is written to data/check.txt.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QPushButton, QSlider, QVBoxLayout, QWidget

TEXT = "Hello, Wörld! 🚀 {a+b}\nline two"


def target(file: str) -> None:
    """The other app: a window that keeps writing down what has happened to it."""
    app = QApplication([])
    window = QWidget(windowTitle="Jarvis self-test")
    window.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
    window.setStyleSheet("QWidget { font-size: 15px }")
    counts = {"clicks": 0}
    button = QPushButton("Click target", clicked=lambda: counts.update(clicks=counts["clicks"] + 1))
    slider = QSlider(Qt.Orientation.Horizontal, maximum=100)
    editor = QPlainTextEdit()
    pages = QPlainTextEdit("\n".join(f"Row {i}" for i in range(200)), readOnly=True)
    layout = QVBoxLayout(window)
    for widget in (button, slider, editor, pages):
        layout.addWidget(widget)
    window.resize(460, 420)
    area = app.primaryScreen().availableGeometry()
    window.move(area.center().x() - 230, area.center().y() - 170)
    window.show()
    window.raise_()

    def write() -> None:
        places = {}
        for name, widget in (("button", button), ("slider", slider), ("editor", editor), ("pages", pages)):
            corner = widget.mapToGlobal(widget.rect().topLeft())
            places[name] = [corner.x(), corner.y(), widget.width(), widget.height()]
        state = {"places": places, "clicks": counts["clicks"], "slider": slider.value(), "text": editor.toPlainText(),
                 "selected": editor.textCursor().selectedText(), "scrolled": pages.verticalScrollBar().value()}
        Path(file + ".new").write_text(json.dumps(state))
        os.replace(file + ".new", file)

    timer = QTimer(interval=40, timeout=write)
    timer.start()
    QTimer.singleShot(60_000, app.quit)
    app.exec()


if "--target" in sys.argv:
    target(sys.argv[-1])
    raise SystemExit

from jarvis import config, win
from jarvis.desktop import ActionError, Desktop, Stopped, UserTookOver

report = (config.ROOT / "data" / "check.txt").open("w", encoding="utf-8")


def check(name: str, ok: bool, detail: object = "") -> None:
    print("PASS" if ok else "FAIL", name, f"({detail})" if detail != "" else "", file=report, flush=True)


class Bridge(QObject):
    cover = Signal(object)
    finished = Signal()


def main() -> None:
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    win.full_speed()
    desktop, bridge = Desktop(), Bridge()
    desktop.speed = "fast"
    file = Path(tempfile.mkdtemp(prefix="jarvis-test-"), "state.json")
    other = subprocess.Popen([str(ROOT / ".venv/bin/python"), __file__, "--target", str(file)])

    # A stand-in for Jarvis's panel, covering the button: clicks must go through it.
    cover = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
    cover.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    cover.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
    cover.setStyleSheet("background: #00FF00")

    def show_cover(place) -> None:
        cover.setGeometry(*place)
        cover.show()
        win.hide_from_capture(int(cover.winId()))
        desktop.panel_hwnd = int(cover.winId())

    bridge.cover.connect(show_cover)
    bridge.finished.connect(app.quit)

    def state() -> dict:
        time.sleep(0.25)
        return json.loads(file.read_text())

    def at(name: str, x: float = 0.5, y: float = 0.5) -> list[int]:
        left, top, width, height = places[name]
        return list(desktop._to_shot(round(left + width * x), round(top + height * y)))

    def in_front() -> bool:
        return win.window_pid(win.foreground()) == other.pid

    def keyboard(name: str, args: dict) -> None:
        """Never send keys anywhere but the test window."""
        if not in_front():
            raise RuntimeError("the test window lost focus, so the test stopped")
        desktop.act(name, args)

    def work() -> None:
        nonlocal places
        end = time.monotonic() + 15
        while not file.exists() and time.monotonic() < end:
            time.sleep(0.05)
        places = state()["places"]
        bridge.cover.emit(places["button"])
        time.sleep(0.6)
        desktop.act("left_click", {"coordinate": at("button")})
        now = state()
        check("a click passes through the panel, once", now["clicks"] == 1, now["clicks"])
        desktop.act("left_click", {"coordinate": at("editor")})
        time.sleep(0.3)
        check("a click brings its app to the front", in_front(), win.window_title(win.foreground()))
        keyboard("type", {"text": TEXT})
        now = state()
        check("typing, with accents and emoji", now["text"] == TEXT, repr(now["text"]))
        keyboard("key", {"text": "cmd+Up"})
        keyboard("key", {"text": "cmd + Down"})
        keyboard("key", {"text": "x", "repeat": 3})
        keyboard("key", {"text": "shift+a"})
        keyboard("key", {"text": "question"})
        now = state()
        check("keys and shortcuts", now["text"] == TEXT + "xxxA?", repr(now["text"]))
        keyboard("key", {"text": "cmd+a"})
        now = state()
        check("select all", len(now["selected"]) >= len(TEXT), len(now["selected"]))
        desktop.act("double_click", {"coordinate": at("editor", 0.06, 0.16)})
        now = state()
        check("double click picks a word", now["selected"] in ("Hello", "line"), repr(now["selected"]))
        desktop.act("left_click_drag", {"start_coordinate": at("slider", 0.02), "coordinate": at("slider", 0.75)})
        now = state()
        check("dragging", 55 < now["slider"] < 95, now["slider"])
        desktop.act("scroll", {"coordinate": at("pages"), "scroll_direction": "down", "scroll_amount": 5})
        time.sleep(0.4)
        down = state()["scrolled"]
        check("scrolling down", down > 3, f"{down} rows for 5 steps")
        desktop.act("scroll", {"coordinate": at("pages"), "scroll_direction": "up", "scroll_amount": 5})
        time.sleep(0.4)
        now = state()
        check("and back up", now["scrolled"] < down, now["scrolled"])
        place = at("pages")
        desktop.act("mouse_move", {"coordinate": place})
        check("the mouse is where it was sent", desktop.act("cursor_position", {}) == f"X={place[0]},Y={place[1]}")
        check("a screenshot has the right size", bool(desktop.screenshot()), desktop.shot_size())

        here = win.cursor()
        win.set_cursor(here[0] + 60, here[1] + 40)
        try:
            desktop.act("left_click", {"coordinate": at("pages")})
            check("gives way to the person's mouse", False)
        except UserTookOver:
            check("gives way to the person's mouse", True)
        desktop.cancel.set()
        try:
            desktop.act("type", {"text": "must not appear"})
            check("stop blocks actions", False)
        except Stopped:
            check("stop blocks actions", "must" not in state()["text"])
        check("finds installed apps", len(desktop._apps) > 20, f"{len(desktop._apps)} apps")
        for name in ("notes", "textedit", "calculator", "system settings"):
            try:
                check(f"knows {name}", True, desktop.find_app(name))
            except ActionError as err:
                check(f"knows {name}", False, err)

    places: dict = {}

    def run() -> None:
        try:
            work()
        except Exception as err:  # report it rather than hang
            check("no unexpected error", False, repr(err))
        bridge.finished.emit()

    threading.Thread(target=run, daemon=True).start()
    QTimer.singleShot(50_000, app.quit)
    app.exec()
    other.terminate()


try:
    main()
except Exception as err:
    check("no unexpected error", False, repr(err))
finally:
    print("done", file=report, flush=True)
    report.close()
    os._exit(0)
