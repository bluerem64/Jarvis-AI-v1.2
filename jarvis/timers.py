"""Timers and reminders. They go by the clock, so they are on time after the computer has slept, and are kept when he quits."""

import json
import logging
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from . import config, win
from .quick import ends_at, spoken

log = logging.getLogger("jarvis")

LONGEST = 7 * 24 * 3600
SOON = 3600  # seconds before a timer rings, from when the computer stays awake for it. Later ones ring when it is woken
LOOK_AGAIN = 20  # seconds. A QTimer alone would be late by as long as the computer slept


class Timers(QObject):
    rang = Signal(str)

    def __init__(self, parent: QObject | None = None, file: Path | None = None) -> None:
        super().__init__(parent)
        self.file = file or config.DATA / "timers.json"
        self.waiting: list[tuple[float, float, str]] = []  # when, how long it was, what about
        try:
            for when, seconds, about in json.loads(self.file.read_text("utf-8")):
                self.waiting.append((float(when), float(seconds), str(about)))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError):
            log.exception("Could not read the timers")
        self._clock = QTimer(self, singleShot=True, timeout=self._look)

    def start(self) -> None:
        """Begin to ring, once the app can show it. Also for those that ended while he was away."""
        self._look()

    def set(self, seconds: float, about: str = "") -> str:
        """Gives back what to say about it."""
        seconds = min(max(1.0, float(seconds)), LONGEST)
        self.waiting.append((time.time() + seconds, seconds, about.strip()[:200]))
        self._changed()
        when = ends_at(seconds)
        return f"I'll remind you at {when}: {about.strip()}." if about.strip() else f"{spoken(seconds).capitalize()}, until {when}."

    def cancel(self) -> str:
        count = len(self.waiting)
        self.waiting.clear()
        self._changed()
        return "There is nothing to cancel." if not count else "Canceled." if count == 1 else f"All {count} are canceled."

    def coming(self) -> list[str]:
        """What there is to remember in the next day, soonest first."""
        now = time.time()
        return [f"{about} at {ends_at(when - now)}" for when, _seconds, about in sorted(self.waiting) if about and when - now < 24 * 3600]

    def left(self) -> str:
        if not self.waiting:
            return "No timer is running."
        return "\n".join(f"{spoken(max(0, when - time.time()))} left" + (f": {about}" if about else "") + "."
                         for when, _seconds, about in sorted(self.waiting))

    def _changed(self) -> None:
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            fresh = self.file.with_suffix(".new")  # in one go: a crash halfway must not lose them
            fresh.write_text(json.dumps(self.waiting), "utf-8")
            fresh.replace(self.file)
        except OSError:
            log.exception("Could not keep the timers")
        self._look()

    def _look(self) -> None:
        now = time.time()
        over = sorted(timer for timer in self.waiting if timer[0] <= now + 0.02)
        if over:
            self.waiting = [timer for timer in self.waiting if timer not in over]
            self._changed()  # which looks again
            words = []
            for when, seconds, about in over:
                late = now - when
                words.append((f"Reminder: {about}." if about else f"Time's up: {spoken(seconds)}.")
                             + (f" That was {spoken(late)} ago." if late > 90 else ""))
            self.rang.emit("\n".join(words))  # together, or each would take the place of the one before
            return
        win.stay_awake(any(when - now < SOON for when, _seconds, _about in self.waiting))
        if self.waiting:
            self._clock.start(int(min(LOOK_AGAIN, min(self.waiting)[0] - now) * 1000) + 1)
        else:
            self._clock.stop()
