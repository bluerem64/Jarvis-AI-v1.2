"""The rows in Settings for what macOS only allows once the person says so."""

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel, QPushButton, QWidget, QHBoxLayout

from . import win

ROWS = {
    win.SCREEN: "See the screen",
    win.CONTROL: "Use the mouse and keyboard",
    win.MICROPHONE: "Hear you",
}
NOTE = ("Click Allow. The Mac's own System Settings opens: turn on the switch next to Jarvis there. After “See the screen”, "
        "come back and click Reopen Jarvis.")


class Permission(QWidget):
    """"Allowed", or a button to allow it. It notices by itself when that has happened."""

    def __init__(self, what: str) -> None:
        super().__init__(objectName="cell")
        self.what = what
        self.state = QLabel("Allowed", objectName="note")
        self.asked = False
        self.button = QPushButton("Allow", clicked=self.allow)
        self.again = QPushButton("Reopen Jarvis", clicked=win.start_again)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addStretch(1)
        layout.addWidget(self.state)
        layout.addWidget(self.button)
        layout.addWidget(self.again)
        self._timer = QTimer(self, interval=1000, timeout=self.refresh)
        self._timer.start()
        self.refresh()

    def allow(self) -> None:
        self.asked = True
        win.ask_for(self.what)
        self.refresh()

    def refresh(self) -> None:
        allowed = win.allowed(self.what)
        self.state.setVisible(allowed)
        self.button.setVisible(not allowed)
        self.again.setVisible(self.asked and not allowed and self.what == win.SCREEN)


def add_rows(form) -> None:
    form.section("Permissions on this Mac")
    for what, label in ROWS.items():
        form.addRow(label, Permission(what))
    if win.missing():
        note = QLabel(NOTE, objectName="note", wordWrap=True)
        form.addRow("", note)
