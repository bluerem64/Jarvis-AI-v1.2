"""Checks the pet on the real screen: focus, clicks, displays, games in full screen, and the glass. Run by hand:

    .venv\\Scripts\\python.exe tests\\live_pet.py [folder for pictures]

Close Jarvis first. It covers a display with a page of its own for about 25 seconds and moves the mouse, so leave the mouse
and keyboard alone. Nothing is sent, and the microphone stays off.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter
from PySide6.QtWidgets import QApplication, QWidget


class Page(QWidget):
    """The other app. A file says what it shows: white, dark or colorful, and "full" for the whole display."""

    def __init__(self, file: Path) -> None:
        super().__init__(windowTitle="Jarvis check")
        self.file, self.kind = file, ""
        self.setGeometry(QApplication.primaryScreen().availableGeometry().adjusted(0, 40, 0, 0))
        self.timer = QTimer(self, interval=30, timeout=self.look)
        self.timer.start()

    def look(self) -> None:
        kind = self.file.read_text()
        if kind != self.kind:
            self.kind = kind
            self.showFullScreen() if kind == "full" else self.showNormal()
            self.activateWindow()
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("white" if self.kind == "white" else "#17191e"))
        if self.kind == "colorful":
            sky = QLinearGradient(0, 0, self.width(), self.height())
            for at, color in ((0, "#ff7a59"), (0.35, "#ffd166"), (0.6, "#2ec4b6"), (1, "#5a4fcf")):
                sky.setColorAt(at, QColor(color))
            p.fillRect(self.rect(), sky)
            p.setPen(Qt.PenStyle.NoPen)
            for i, color in enumerate(("#e63946", "#ffffff", "#1d3557", "#06d6a0", "#f72585", "#ffbe0b") * 2):
                p.setBrush(QColor(color))
                p.drawEllipse(QPointF(self.width() - 90 - i * 120, self.height() - 80 - (i % 3) * 95), 60, 60)
        p.setPen(QColor("#20242a" if self.kind == "white" else "#d8dbe2"))
        p.setFont(QFont("Segoe UI", 12))
        for row in range(self.height() // 30):
            p.drawText(40, 40 + row * 30, "The quick brown fox jumps over the lazy dog, and the page goes on behind the glass. " * 4)


if "--page" in sys.argv:
    qt = QApplication([])
    page = Page(Path(sys.argv[-1]))
    page.show()
    QTimer.singleShot(60_000, qt.quit)
    raise SystemExit(qt.exec())

sys.path.insert(0, str(ROOT / "tests"))
from fake_claude import FakeClaude, text, tool

fake = FakeClaude(
    [1.0, text("The page can't reach its **server**. Your connection is fine, so this is on their side. I'd try again in a few minutes.")],
    [tool("ask_confirmation", action="Send this email to Sam", details="Hi Sam, see you Friday.")],
    [text("I left it.")],
)
os.environ["ANTHROPIC_BASE_URL"], os.environ["ANTHROPIC_API_KEY"] = fake.url, "test"

from jarvis import app as app_module
from jarvis import claude_api, config, glass, startup, win

scratch = Path(tempfile.mkdtemp(prefix="jarvis-test-"))
config.DATA, config.SETTINGS_FILE = scratch, scratch / "settings.json"
config.Settings(connection="claude_api", speak_replies=False, always_listen=False).save()  # never the real microphone
config.keyring.get_password = lambda *_: None
startup.SHORTCUT = scratch / "Jarvis.lnk"
pictures = Path(sys.argv[1]) if len(sys.argv) > 1 else None
failures = 0


def check(name: str, ok: bool, detail: object = "") -> None:
    global failures
    failures += not ok
    print("PASS" if ok else "FAIL", name, f"({detail})" if detail != "" else "", flush=True)


def main() -> int:
    qt = app_module.QApplication([])
    qt.setQuitOnLastWindowClosed(False)
    qt.setWindowIcon(app_module.make_icon())
    claude_api.preload()  # which takes some seconds the first time
    kind = scratch / "page"
    kind.write_text("white")
    other = subprocess.Popen([sys.executable, __file__, "--page", str(kind)])
    jarvis = app_module.JarvisApp(qt)
    panel, pet = jarvis.panel, jarvis.pet
    jarvis.voice.on = True  # as if it were: he takes no word from a microphone that is off

    def until(condition, seconds: float = 4.0) -> bool:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            qt.processEvents()
            if condition():
                return True
            time.sleep(0.005)
        return False

    def settle(seconds: float) -> None:
        until(lambda: False, seconds)

    def other_in_front() -> bool:
        return win.window_title(win.foreground()) == "Jarvis check"

    def styles(widget) -> int:
        return win.user32.GetWindowLongPtrW(int(widget.winId()), -20)

    def hidden_from_pictures(widget) -> bool:
        value = win.w.DWORD()
        win.user32.GetWindowDisplayAffinity(win.w.HWND(int(widget.winId())), win.ctypes.byref(value))
        return value.value == 0x11

    def click(at: QPoint) -> None:
        ratio, corner = pet.devicePixelRatio(), pet.screen().geometry().topLeft()
        win.set_cursor(*(corner + (at - corner) * ratio).toTuple())
        settle(0.15)
        win.button("left", True)
        settle(0.05)
        win.button("left", False)

    def picture(name: str) -> None:
        """The screen as the person sees it: what is behind, with his own windows on top."""
        if not pictures:
            return
        pictures.mkdir(parents=True, exist_ok=True)
        area = pet.geometry()
        if panel.isVisible():
            area = area.united(panel.geometry())
            if panel.upward:
                area.setTop(max(area.top(), panel.y() + panel._sheet_area().y() - 50))
        area = area.adjusted(-60, -40, 40, 20).intersected(pet.screen().geometry())
        ratio, corner = pet.devicePixelRatio(), pet.screen().geometry().topLeft()
        start = corner + (area.topLeft() - corner) * ratio
        wide, high = round(area.width() * ratio), round(area.height() * ratio)
        shot = glass.grab(start.x(), start.y(), wide, high, ratio)
        image = QImage(shot.tobytes(), wide, high, wide * 3, QImage.Format.Format_BGR888).convertToFormat(QImage.Format.Format_RGB32)
        image.setDevicePixelRatio(ratio)
        p = QPainter(image)
        for widget in (panel, pet):
            if widget.isVisible():
                p.drawPixmap(widget.pos() - area.topLeft(), widget.grab())
        p.end()
        image.save(str(pictures / f"{name}.png"))

    try:
        until(lambda: win.window_title(win.foreground()) == "Jarvis check", 6)
        win.set_cursor(200, 300)
        area = qt.primaryScreen().availableGeometry()
        check("he is a pet at first", jarvis.settings.shape == "pet")
        jarvis._show_pet()
        settle(0.4)
        solid = pet.solid()
        check("sits in the lower right corner", area.contains(solid) and area.right() - solid.right() < 60 and area.bottom() - solid.bottom() < 60,
              solid.getRect())
        check("takes no focus when he appears", other_in_front())
        check("isn't in screenshots", hidden_from_pictures(pet))

        jarvis.on_voice_state("called")
        settle(0.4)
        check("called, he listens and takes no focus", panel.isVisible() and pet.state == "listening" and other_in_front(), pet.state)
        check("the conversation isn't in screenshots", hidden_from_pictures(panel))
        picture("listening")
        jarvis.on_heard("What does this error mean?", True)
        check("he works", until(lambda: pet.state == "busy"))
        settle(0.6)
        check("the light around the mouse shows", jarvis.ring.isVisible())
        picture("working")
        check("the answer stands beside him", until(lambda: "few minutes" in panel.reply_label.text() and not panel.busy)
              and panel.geometry().left() < pet.solid().left(), panel.reply_label.text()[:30])
        for page_kind in ("white", "dark", "colorful"):
            kind.write_text(page_kind)
            settle(1.2)
            picture(f"answer on {page_kind}")
        check("and the other app still has the keyboard", other_in_front())

        empty = pet.pos() + QPoint(6, 6)
        ratio, corner = pet.devicePixelRatio(), pet.screen().geometry().topLeft()
        win.set_cursor(*(corner + (empty - corner) * ratio).toTuple())
        settle(0.2)
        check("clicks go through the empty part around him", bool(styles(pet) & 0x20))
        jarvis.hide_panel()
        click(pet.solid().center())
        check("a click opens the place to type", until(lambda: panel.isVisible() and panel.bar_open, 2) and not styles(pet) & 0x20)
        settle(0.4)
        check("which can be typed in at once", win.is_own_window(win.foreground()) and panel.input.hasFocus())
        jarvis.on_text("Email Sam")
        check("asks before he sends", until(lambda: panel.question is not None))
        settle(0.6)
        picture("question")
        panel.answer(False)
        until(lambda: not panel.busy)
        click(pet.solid().center())
        check("another click closes it", until(lambda: not panel.isVisible(), 2) and pet.isVisible())

        kind.write_text("full")
        check("makes way for an app in full screen", until(lambda: not pet.isVisible(), 5), win.window_title(win.foreground()))
        jarvis.on_voice_state("called")
        settle(0.3)
        check("but comes when he is called", pet.isVisible() and panel.isVisible())
        jarvis._put_away()
        check("and goes again", until(lambda: not pet.isVisible(), 3))
        kind.write_text("white")
        check("is back when it is over", until(pet.isVisible, 5))

        for screen in qt.screens():
            for across, down in ((0, 0), (1, 1)):
                pet.go_to([app_module.screen_id(screen), across, down])
                settle(0.1)
                panel.appear(activate=False)
                settle(0.3)
                bar = panel._sheet_area().translated(panel.pos())
                check(f"fits on {screen.name()} at {across}, {down}", screen.geometry().contains(pet.solid())
                      and screen.geometry().contains(bar.topLeft()) and screen.geometry().contains(bar.topRight()), pet.solid().getRect())
                panel.hide()
        check("requests were valid", not fake.problems, fake.problems or "")
    finally:
        other.terminate()
        jarvis.quit()
    return failures


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(1 if code else 0)
