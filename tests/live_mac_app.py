"""Checks the running app on this Mac: the shortcut, Esc, hiding after a call, the keyboard and the glass. Run by hand:

    open -n Jarvis.app --args --check live_mac_app

Quit Jarvis first. It covers most of the screen with a page of its own for about 15 seconds, and presses Option+Space
and Esc, so leave the mouse and keyboard alone. Nothing is sent and the microphone stays off. What it found is written to
data/check.txt, with pictures of the panel over a white, a dark and a colorful page in data/check/.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter
from PySide6.QtWidgets import QApplication, QWidget

PAGES = "white", "dark", "colorful"


class Page(QWidget):
    """The other app. It shows the page whose name is in the file."""

    def __init__(self, file: Path) -> None:
        super().__init__(windowTitle="Jarvis check")
        self.file, self.kind = file, PAGES[0]
        self.setGeometry(QApplication.primaryScreen().availableGeometry())
        self.timer = QTimer(self, interval=30, timeout=self.look)
        self.timer.start()

    def look(self) -> None:
        kind = self.file.read_text()
        if kind != self.kind:
            self.kind = kind
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#17191e" if self.kind == "dark" else "white"))
        if self.kind == "colorful":
            sky = QLinearGradient(0, 0, self.width(), self.height())
            for at, color in ((0, "#ff7a59"), (0.35, "#ffd166"), (0.6, "#2ec4b6"), (1, "#5a4fcf")):
                sky.setColorAt(at, QColor(color))
            p.fillRect(self.rect(), sky)
            p.setPen(Qt.PenStyle.NoPen)
            for i, color in enumerate(("#e63946", "#ffffff", "#1d3557", "#06d6a0", "#f72585", "#ffbe0b")):
                p.setBrush(QColor(color))
                p.drawEllipse(QPointF(380 + i * 145, 60 + (i % 3) * 85), 70, 70)
        p.setPen(QColor("#d8dbe2" if self.kind == "dark" else "#20242a"))
        p.setFont(QFont("Helvetica Neue", 17))
        for row in range(26):
            p.drawText(60, 40 + row * 34, "The quick brown fox jumps over the lazy dog, and the page goes on behind the glass. " * 2)


if "--page" in sys.argv:
    qt = QApplication([])
    page = Page(Path(sys.argv[-1]))
    page.show()
    page.raise_()
    QTimer.singleShot(40_000, qt.quit)
    qt.exec()
    raise SystemExit

from jarvis import app as app_module
from jarvis import claude_plan, config, mac_screen, win

pictures = config.ROOT / "data" / "check"
pictures.mkdir(parents=True, exist_ok=True)
report = (config.ROOT / "data" / "check.txt").open("w", encoding="utf-8")
scratch = Path(tempfile.mkdtemp(prefix="jarvis-test-"))
config.DATA, config.SETTINGS_FILE = scratch, scratch / "settings.json"
config.Settings(speak_replies=False, always_listen=True, shape="bar").save()


def check(name: str, ok: bool, detail: object = "") -> None:
    print("PASS" if ok else "FAIL", name, f"({detail})" if detail != "" else "", file=report, flush=True)


def main() -> None:
    claude_plan.account = lambda: (True, "Signed in.")
    qt = app_module.QApplication([])
    qt.setQuitOnLastWindowClosed(False)
    win.full_speed()
    kind = scratch / "page"
    kind.write_text("white")
    other = subprocess.Popen([str(ROOT / ".venv/bin/python"), __file__, "--page", str(kind)])
    jarvis = app_module.JarvisApp(qt)
    jarvis.start_listening = lambda *_: None  # never the real microphone
    panel = jarvis.panel

    def until(condition, seconds: float = 3.0) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            qt.processEvents()
            if condition():
                return True
            time.sleep(0.005)
        return False

    def settle(seconds: float) -> None:
        until(lambda: False, seconds)

    def press(keys: str) -> None:
        win.press(win.parse_combo(keys))

    def tap(keys: str) -> None:
        """As long as a finger does."""
        codes = win.parse_combo(keys)
        win.keys_down(codes)
        settle(0.08)
        win.keys_up(codes)

    def other_in_front() -> bool:
        return win.window_pid(win.foreground()) == other.pid

    def picture(name: str, menu=None) -> None:
        """The screen as the person sees it: what is behind, with the panel's own picture on top."""
        area = panel.geometry().united(menu.geometry()) if menu else panel.geometry()
        area = area.adjusted(-60, 0, 60, 60).intersected(qt.primaryScreen().geometry())
        behind = mac_screen.picture((area.left(), area.top(), area.right() + 1, area.bottom() + 1)).convert("RGB")
        image = QImage(behind.tobytes(), behind.width, behind.height, behind.width * 3, QImage.Format.Format_RGB888).copy()
        image.setDevicePixelRatio(behind.width / area.width())
        p = QPainter(image)
        for widget in (panel, menu):
            if widget:
                p.drawPixmap(widget.pos() - area.topLeft(), widget.grab())
        p.end()
        image.save(str(pictures / f"{name}.png"))

    try:
        for app in win.AppKit.NSWorkspace.sharedWorkspace().runningApplications():
            if app.processIdentifier() == other.pid:
                app.activateWithOptions_(0)
        if not until(other_in_front, 4):
            raise RuntimeError("the test page did not come to the front")
        settle(0.3)  # the app notes which window is in use

        press("alt+space")
        check("Option+Space opens him", until(panel.isVisible))
        check("and he takes the keyboard", until(lambda: win.foreground() == int(panel.winId())))
        settle(0.7)
        picture("white, waiting")
        press("alt+space")
        check("Option+Space hides him", until(lambda: not panel.isVisible()))
        check("and the other app has the keyboard again", until(other_in_front))

        with mock.patch.object(jarvis.voice, "on", True):
            jarvis.on_voice_state("called")
            settle(0.6)
            check("his name opens him without taking the keyboard", panel.isVisible() and other_in_front())
            panel.start_reply()
            panel.add_reply("Your flight leaves at **18:40** from gate B12. You have time for a coffee, sir.")
            for name in PAGES:
                kind.write_text(name)
                settle(0.8)
                picture(name + ", reply")
            menu = panel.make_menu()
            with mock.patch.object(menu, "exec", lambda corner: menu.popup(corner)):
                bar = panel._bar
                menu.show_at(panel.mapToGlobal(bar.bottomRight() + QPoint(1, 10)))
            settle(0.4)
            picture("colorful, menu", menu)
            menu.close()
            jarvis.on_voice_state("waiting")
            check("he leaves by himself after a call", until(lambda: not panel.isVisible(), 9))

        stops = []
        with mock.patch.object(type(jarvis.brain), "running", new_callable=mock.PropertyMock, return_value=True), \
                mock.patch.object(jarvis, "stop", lambda: stops.append(1)):
            tap("Escape")
            settle(0.25)
            check("Esc once does nothing", not stops)
            tap("Escape")
            check("Esc twice stops him", until(lambda: stops))
        check("the menu bar icon is there", jarvis.tray.isVisible() and jarvis.tray.geometry().width() > 0, jarvis.tray.geometry())
    finally:
        other.terminate()
        jarvis.brain.close()



try:
    main()
except Exception as err:
    import traceback

    check("no unexpected error", False, traceback.format_exc()[-700:])
finally:
    print("done", file=report, flush=True)
    report.close()
    os._exit(0)
