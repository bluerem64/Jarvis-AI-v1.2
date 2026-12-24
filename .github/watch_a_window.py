"""Lets him watch a real screen while a message comes up on it, on a computer that GitHub lends out: python watch_a_window.py [picture.png]

Only the AI is a stand-in. It gets the pictures, and they show whether he has seen the message, and none of his own windows.
Never run this where someone works: it covers the screen.
"""

import atexit
import base64
import io
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if not os.environ.get("GITHUB_ACTIONS"):
    raise SystemExit("Only for GitHub's computers.")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image
from PySide6.QtCore import QPoint, QRect, Qt, QTimer
from PySide6.QtWidgets import QApplication, QWidget

BACK, MESSAGE = (64, 72, 96), (240, 200, 40)


def message_place(area: QRect) -> QRect:
    return QRect(area.right() - 380, area.bottom() - 220, 340, 110)


def plain(color: tuple, place: QRect) -> QWidget:
    window = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
    window.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
    window.setStyleSheet("background: rgb(%d, %d, %d)" % color)
    window.setGeometry(place)
    return window


def another_program(switch: Path) -> None:
    """What he watches has to belong to someone else: on a Mac, nothing that his own program shows is in his pictures.
    The message is there as long as the file is."""
    app = QApplication([])
    area = app.primaryScreen().geometry()
    back, message = plain(BACK, area), plain(MESSAGE, message_place(area))
    back.show()
    timer = QTimer(interval=50, timeout=lambda: message.setVisible(switch.exists()))
    timer.start()
    QTimer.singleShot(180_000, app.quit)
    app.exec()


if sys.argv[1:2] == ["--show"]:
    another_program(Path(sys.argv[2]))
    raise SystemExit

from jarvis import lens, pet, watch, win
from jarvis.here import MAC

problems, asked, news = [], [], []


def expect(what: str, good: bool) -> None:
    print("OK    " if good else "WRONG ", what, flush=True)
    if not good:
        problems.append(what)


def spin(seconds: float, until=lambda: False) -> float:
    """Gives back how long it took."""
    begun = time.monotonic()
    while time.monotonic() - begun < seconds and not until():
        app.processEvents()
        time.sleep(0.01)
    return time.monotonic() - begun


def shows(picture: str, at: QPoint, color: tuple) -> bool:
    """Whether the AI's picture has that color there. Colors differ a little from one display to the next."""
    image = Image.open(io.BytesIO(base64.b64decode(picture))).convert("RGB")
    found = image.getpixel((round(at.x() / area.width() * image.width), round(at.y() / area.height() * image.height)))
    print("      ", found, "for", color)
    return all(abs(a - b) < 45 for a, b in zip(found, color))


def ask(_system, _words, pictures, first):
    if first:
        return ""
    asked.append(pictures)
    return '{"happened": true, "say": "A message came.", "to": "", "reply": ""}'


app = QApplication([])
if MAC and not win.allowed(win.SCREEN):
    print("::warning::This Mac didn't let him see the screen, so watching wasn't tried.")
    raise SystemExit(0)
display = win.monitors()[0]
area = app.primaryScreen().geometry()
everything = (display.left, display.top, display.left + display.width, display.top + display.height)
switch = Path(tempfile.mkdtemp()) / "message"
other = subprocess.Popen([sys.executable, __file__, "--show", str(switch)])
atexit.register(other.kill)
spin(6)
mark = lens.Lens()
mark.appear(area.topLeft() + QPoint(300, 300))
spin(1)
expect("the other program is there", other.poll() is None and shows(watch.sharp(everything), area.center(), BACK))

begun = time.monotonic()
for _ in range(10):
    small = watch.small(everything)
print(f"A small picture {small.shape} takes {(time.monotonic() - begun) * 100:.0f} ms. The display: {display}")

lookout = watch.Lookout(ask, lambda: False, news.append, lambda: None)
lookout.start(watch.begin("A message has come", display, 1, everything, again=True))
spin(8)
expect("nothing is asked while nothing happens", not asked)

place = message_place(area)
switch.touch()
took = spin(15, lambda: news)
expect(f"he notices a message, after {took:.1f} seconds", bool(news))
if asked:
    middle = place.center() - area.topLeft()
    expect("the AI's first picture shows how it was before", shows(asked[0][0], middle, BACK))
    expect("its last one shows the message", shows(asked[0][-1], middle, MESSAGE))
    expect("his own sign isn't in it", shows(asked[0][-1], QPoint(300, 300), BACK))

switch.unlink()
spin(watch.SOONEST + 5)  # that it went is a change, too
asked.clear(), news.clear()
switch.touch()
spin(5)  # as long as Windows shows its own
switch.unlink()
spin(watch.SOONEST + 10, lambda: news)
expect("he notices one that goes again by itself", any(shows(picture, place.center() - area.topLeft(), MESSAGE) for pictures in asked for picture in pictures))
lookout.stop()

if len(sys.argv) > 1:  # his sign, as people see it. Usually no picture of the screen shows it
    lens.win.hide_from_capture = pet.win.hide_from_capture = lambda *_: None
    alone, animal = lens.Lens(), pet.Pet("cream", "large")
    alone.appear(area.topLeft() + QPoint(500, 300))
    animal.watch((-0.7, -0.2))
    animal.appear()
    animal.move(area.topLeft() + QPoint(560, 180))
    spin(3)
    if MAC:
        subprocess.run(["/usr/sbin/screencapture", "-x", "-R", f"{area.x() + 420},{area.y() + 140},420,320", sys.argv[1]])
    else:
        from PIL import ImageGrab

        ImageGrab.grab((area.x() + 420, area.y() + 140, area.x() + 840, area.y() + 460)).save(sys.argv[1])
other.kill()
print(*(problems or ["He sees what comes up."]), sep="\n", flush=True)
os._exit(bool(problems))
