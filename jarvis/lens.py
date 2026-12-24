"""The sign that he is watching the screen: a small lens with light in it.

The pet has it at its side. The bar goes when it isn't needed, and leaves the lens in its place, so that nobody forgets that he watches.
"""

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QGuiApplication, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from . import win
from .look import ACCENT, Spring, animations_on, fade, mix

SIZE, RADIUS = 44, 9.5  # of the window, and of the lens in it


def draw(p: QPainter, at: QPointF, radius: float, color: QColor, amount: float, breath: float = 0.5) -> None:
    """`amount` is how far it is there, from 0 to 1. It has a shadow and a dark body, so it shows on every page."""
    if amount < 0.01:
        return
    p.save()
    p.setOpacity(p.opacity() * min(1.0, amount * 1.4))
    p.translate(at)
    p.scale((0.5 + 0.5 * amount) * radius / 10, (0.5 + 0.5 * amount) * radius / 10)  # from here on, it is 10 in radius
    p.setPen(Qt.PenStyle.NoPen)

    def disc(size: float, brush, middle: QPointF = QPointF(0, 0)) -> None:
        p.setBrush(brush)
        p.drawEllipse(middle, size, size)

    def soft(size: float, middle: QPointF, *stops) -> QRadialGradient:
        light = QRadialGradient(middle, size)
        for place, tone, alpha in stops:
            light.setColorAt(place, fade(tone, alpha))
        return light

    black, white = QColor("black"), QColor("white")
    disc(13.5, soft(13.5, QPointF(0, 1.8), (0, black, 0.4), (0.66, black, 0.3), (0.84, black, 0.09), (1, black, 0)), QPointF(0, 1.8))
    metal = QLinearGradient(-7, -8, 7, 8)  # its ring, with the lamp at the upper left
    for place, tone in ((0, "#FFFFFF"), (0.28, "#C9D2DA"), (0.55, "#59636D"), (0.8, "#8D98A3"), (1, "#E3E9EE")):
        metal.setColorAt(place, QColor(tone))
    disc(10, QBrush(metal))
    disc(8.6, soft(8.6, QPointF(0, 0), (0, QColor("#1B242C"), 1), (0.7, QColor("#0B1015"), 1), (1, QColor("#020304"), 1)))
    glow = 0.72 + 0.28 * breath
    iris = QConicalGradient(0, 0, 118)  # brighter on the far side from the lamp, as in real glass
    for place, part in ((0, 0.45), (0.5, 1.0), (1, 0.45)):
        iris.setColorAt(place, fade(mix(color, white, 0.12), part * glow))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QBrush(iris), 2.1))
    p.drawEllipse(QPointF(0, 0), 5.2, 5.2)
    p.setPen(Qt.PenStyle.NoPen)
    disc(7.6, soft(7.6, QPointF(0, 0), (0, color, 0.5 * glow), (0.45, color, 0.2 * glow), (1, color, 0)))
    disc(1.9, soft(1.9, QPointF(0, 0), (0, white, glow), (0.5, mix(color, white, 0.6), 0.85 * glow), (1, color, 0)))
    p.setBrush(fade(white, 0.85))
    p.drawEllipse(QRectF(-5.6, -6.4, 4.2, 2.7))
    p.restore()


class Lens(QWidget):
    """Alone, where the bar will be when it is called. A click calls it."""

    clicked = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Jarvis lens")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Jarvis is watching the screen")
        self.setFixedSize(SIZE, SIZE)
        self._there = Spring(rate=12)
        self._clock = QTimer(self, interval=16, timeout=self._frame)

    def appear(self, middle: QPoint) -> None:
        """At this place on the screen. It lights up, and then it is still: it takes no power, and doesn't ask for attention."""
        self.move(middle - QPoint(SIZE // 2, SIZE // 2))
        if self.isVisible():
            return
        self._there.jump(0.0 if animations_on() else 1.0)
        self._there.target = 1.0
        win.hide_from_capture(int(self.winId()))
        self.show()
        win.hide_from_capture(int(self.winId()))
        self._clock.start()

    def _frame(self) -> None:
        if not self._there.step(0.016):
            self._clock.stop()
        self.update()

    def solid(self) -> QRect:
        """Where it can be clicked, on the screen."""
        half = round(RADIUS + 4)
        return QRect(self.geometry().center() - QPoint(half, half), self.geometry().center() + QPoint(half, half))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        draw(p, QPointF(SIZE / 2, SIZE / 2), RADIUS, ACCENT, self._there.value)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def closeEvent(self, event) -> None:
        event.ignore()


def beside(bar: QRect) -> QPoint:
    """Where it goes when the bar would be there: in its middle, and on the screen."""
    screen = QGuiApplication.screenAt(bar.center()) or QGuiApplication.primaryScreen()
    area = screen.availableGeometry().adjusted(SIZE // 2, SIZE // 2, -SIZE // 2, -SIZE // 2)
    at = bar.center()
    return QPoint(max(area.left(), min(at.x(), area.right())), max(area.top(), min(at.y(), area.bottom())))
