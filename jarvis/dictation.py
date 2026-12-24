"""Writing down what the person says, into whatever they are working in.

It only ever adds text. It never presses Enter, which would send a message in many apps: a new line is Shift+Enter. It doesn't write in
a command window, and "scratch that" takes back only what it has just written itself, while nobody has touched anything since.
"""

import logging
import queue
import re
import threading
import time
from collections.abc import Callable

from . import win
from .desktop import Desktop
from .here import here
from .wording import leaving, plain

log = logging.getLogger("jarvis")

SECONDS = 45  # of silence until it ends by itself
SIGNS = {"period": ".", "full stop": ".", "comma": ",", "question mark": "?", "exclamation mark": "!", "exclamation point": "!",
         "colon": ":", "semicolon": ";"}  # said alone, after a pause
_END = re.compile(r"(?:(?:okay|ok|alright|please|now|and) )*(?:(?:stop|end|finish|quit|cancel)(?: the| this| my)? "
                  r"(?:dictation|dictating|writing|typing)|stop|dictation (?:off|over|end))(?: (?:please|now|thanks|thank you))*")
_BACK = re.compile(r"(?:no |wait |oh )*(?:scratch|strike|delete|undo|erase) that|take that back")
_LINE = re.compile(r"(?:^|(?<=[.,!?;:…]))\s*(?:(?:and|then) )?new (line|paragraph)\s*(?:[.,!?;:…]+\s*|$)", re.IGNORECASE)


def ends(text: str) -> bool:
    """Whether they are done. "Goodbye" and "stop the car" may well be part of what they dictate."""
    return _END.fullmatch(plain(text)) is not None or leaving(text)


def next_piece(text: str, before: str) -> str:
    """What to write for these words, after what is there already. A pause in the middle of a sentence doesn't end it."""
    said = plain(text)
    if said in SIGNS:
        return SIGNS[said]
    text = " ".join(text.split())
    text = _LINE.sub(lambda m: "\n\n" if m[1].lower() == "paragraph" else "\n", text)
    text = re.sub(r"(?:\.{2,}|…)$", "", text)  # they are thinking
    if not text:
        return ""
    going_on = before and not before.endswith("\n") and not re.search(r"[.!?:]$", before)
    if going_on and re.match(r"[A-Z][a-z']*\b", text) and not re.match(r"(?:I|I'\w+)\b", text) and _common(text.split()[0]):
        text = text[0].lower() + text[1:]
    space = " " if before and not before.endswith("\n") and text[0] not in "\n.,!?;:" else ""
    return space + text


def _common(word: str) -> bool:
    """A word that is only large because Whisper takes each phrase for a sentence, and not a name."""
    return word.lower().strip(".,!?;:") in {
        "a", "an", "the", "and", "or", "but", "so", "because", "that", "which", "who", "when", "where", "while", "if", "then", "than", "with",
        "without", "to", "of", "in", "on", "at", "for", "from", "by", "as", "is", "are", "was", "were", "be", "have", "has", "had", "will",
        "would", "can", "could", "should", "not", "it", "he", "she", "we", "you", "they", "this", "these", "those", "my", "your", "his", "her",
        "our", "their", "about", "also", "maybe", "just", "please", "do", "does", "did", "there", "how", "what", "why"}


class Dictation:
    def __init__(self, desktop: Desktop, tell: Callable[[str], None]) -> None:
        self.desktop, self.tell = desktop, tell
        self.before = ""  # all it has written since the last time someone else did something
        self._written: list[str] = []
        self._window = self._touched = 0
        self._over = threading.Event()
        self._work: queue.Queue[str | None] = queue.Queue()  # None takes the last piece back
        threading.Thread(target=self._run, daemon=True, name="dictation").start()

    def hear(self, text: str) -> None:
        self._work.put(None if _BACK.fullmatch(plain(text)) else text)

    def stop(self, at_once: bool = False) -> None:
        """What was said before is still written, unless it is to end `at_once`."""
        if at_once:
            self._over.set()
        self._work.put("")

    def _run(self) -> None:
        while not self._over.is_set():
            try:
                text = self._work.get(timeout=0.025)
            except queue.Empty:
                win.touched()  # or a short click would be missed
                continue
            if text == "":
                return
            try:
                self._take_back() if text is None else self._write(text)
            except Exception as err:
                log.info("Dictation: %s", type(err).__name__)  # never what it was
                self.tell("I couldn't write that here. " + str(err)[:120])

    def _still_mine(self) -> bool:
        """Nobody has clicked, typed or changed the window since."""
        return bool(self._written) and win.foreground() == self._window and win.touched() == self._touched

    def _write(self, text: str) -> None:
        if self.desktop.is_risky_input():
            self.tell("I don't write in a command window. Click where it should go.")
            return
        self.desktop._return_focus()
        if not self._still_mine():
            self.before, self._written = "", []
        piece = next_piece(text, self.before)
        for i, char in enumerate(piece):
            if i % 10 == 0 and self._over.is_set():
                return
            win.press(win.parse_combo("shift+Return")) if char == "\n" else win.type_char(char)
            time.sleep(0.004)
        self.before += piece
        self._written.append(piece)
        self._remember()

    def _take_back(self) -> None:
        if not self._still_mine():
            self.tell("I can't tell what to take back, as something else happened since. " + here("Ctrl+Z", "Command+Z") + " may do it.")
            return
        piece = self._written.pop()
        for _ in piece:
            win.press(win.parse_combo("BackSpace"))
            time.sleep(0.004)
        self.before = self.before[:len(self.before) - len(piece)]
        self._remember()

    def _remember(self) -> None:
        time.sleep(0.05)  # until the system has taken note of the last key
        self._window, self._touched = win.foreground(), win.touched()