"""The card with numbers in the conversation: large time and weather, and a fine line under each thing that is measured.

Few signals: one accent, which fills the lines, and ember only for what needs attention.
"""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from .briefing import Report
from .look import DISPLAY, Look, ease_out, fade, font

HEAD, ROW, WIDEST = 66, 33, 340
FILL_MS = 900


class Card(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.report: Report | None = None
        self.look: Look | None = None
        self.moving = True
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._filling = QVariantAnimation(self, duration=FILL_MS, startValue=0.0, endValue=1.0)
        self._filling.setEasingCurve(QEasingCurve.Type.Linear)
        self._filling.valueChanged.connect(lambda _value: self.update())
        self._big, self._small, self._label = font(34, 300, DISPLAY), font(12.5), font(13)

    def show_report(self, report: Report | None) -> None:
        self.report = report
        self._filling.stop()
        if report:
            self.setAccessibleName(". ".join([f"{report.title} {report.under}".strip(), *(f"{r.name}: {r.value} {r.alarm}" for r in report.rows)]))
            if self.moving:
                self._filling.start()

    @property
    def words(self) -> str:
        """What there is to read, for how long it stays."""
        r = self.report
        return " ".join([r.under, r.right_under, *(f"{row.name} {row.value} {row.alarm}" for row in r.rows)]) if r else ""

    def fit(self, width: int) -> int:
        """Takes the room it needs, and gives back how wide that is."""
        r, width = self.report, min(width, WIDEST)
        if r:
            self.setFixedSize(width, (HEAD if r.title else 0) + ROW * len(r.rows) + (4 if r.rows else 0))
        return width if r else 0

    def paintEvent(self, _event) -> None:
        r, look = self.report, self.look
        if not r or not look:
            return
        p, width, y = QPainter(self), self.width(), 0
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        left, right = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if r.title:
            for text, under, side in ((r.title, r.under, left), (r.right, r.right_under, right)):
                p.setFont(self._big)
                p.setPen(look.text)
                p.drawText(QRectF(0, -2, width, 42), side, text)
                p.setFont(self._small)
                p.setPen(look.soft)
                p.drawText(QRectF(0, 38, width, 18), side, under)
            y = HEAD
        done = float(self._filling.currentValue() or 0.0) if self._filling.state() == QVariantAnimation.State.Running else 1.0
        ember = QColor("#FF9A6B" if look.dark else "#A8330D")
        for i, row in enumerate(r.rows):
            p.setFont(self._label)
            p.setPen(look.soft)
            p.drawText(QRectF(0, y, width, 22), left, row.name)
            p.setPen(ember if row.alarm else look.text)
            p.drawText(QRectF(0, y, width, 22), right, f"{row.value}  ·  {row.alarm}" if row.alarm else row.value)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(look.ink(0.16))
            p.drawRoundedRect(QRectF(0, y + 24, width, 2), 1, 1)
            part = max(0.0, min(1.0, row.share)) * ease_out((done * FILL_MS - 90 * i) / 600)
            if part > 0:
                p.setBrush(ember if row.alarm else fade(look.warm, 0.95))
                p.drawRoundedRect(QRectF(0, y + 24, max(2.0, width * part), 2), 1, 1)
            y += ROW