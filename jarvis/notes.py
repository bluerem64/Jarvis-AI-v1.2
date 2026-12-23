"""Notes the person dictates in passing: "Take a note: the plumber comes on Friday." Kept in data/notes.json, on this computer.

A note that is deleted can be brought back, as a word is easily misheard.
"""

import json
import logging
import threading
import time
from datetime import datetime

from . import config

log = logging.getLogger("jarvis")

LONGEST, MOST, SHOWN = 2000, 1000, 10
_lock = threading.Lock()  # the AI reads and writes them too, from its own thread


def _load() -> tuple[list, list]:
    """What there is, and what was deleted. Each note is when, and the words."""
    try:
        raw = json.loads((config.DATA / "notes.json").read_text("utf-8"))
        return tuple([[float(when), str(words)] for when, words in raw[part]] for part in ("notes", "deleted"))
    except FileNotFoundError:
        return [], []


def _save(notes: list, deleted: list) -> None:
    file = config.DATA / "notes.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    fresh = file.with_suffix(".new")  # in one go: a crash halfway must not lose them
    fresh.write_text(json.dumps({"notes": notes[-MOST:], "deleted": deleted[-50:]}, indent=1, ensure_ascii=False), "utf-8")
    fresh.replace(file)


def _guarded(work):
    """A damaged file is left as it is, for the person to repair, and never written over."""
    def run(*args) -> str:
        with _lock:
            try:
                return work(*args)
            except (OSError, ValueError, TypeError, KeyError):
                log.exception("Could not use the notes")
                return "I can't get at your notes. The file data/notes.json may be damaged."
    return run


@_guarded
def add(words: str) -> str:
    words = " ".join(words.split())[:LONGEST].strip()
    if not words:
        return "There was nothing to note."
    notes, deleted = _load()
    _save([*notes, [time.time(), words[0].upper() + words[1:]]], deleted)
    return f"Noted: {words}" + ("" if words[-1] in ".!?" else ".")


@_guarded
def read(count: int = SHOWN) -> str:
    notes, _deleted = _load()
    if not notes:
        return "There are no notes yet. Say “take a note”, and what it is."
    first = max(0, len(notes) - count)
    lines = [f"{number}. {words} ({_day(when)})" for number, (when, words) in enumerate(notes[first:], first + 1)]
    return (f"The last {count} of {len(notes)}:\n\n" if first else "") + "\n".join(lines)


@_guarded
def delete(number: int = 0) -> str:
    """The last one, or the one with this number."""
    notes, deleted = _load()
    if not 0 <= number <= len(notes) or not notes:
        return "There is no such note." if notes else "There are no notes."
    gone = notes.pop(number - 1)
    _save(notes, [*deleted, gone])
    return f"Deleted: {gone[1]}\n\nSay “bring back that note” if you want it after all."


@_guarded
def bring_back() -> str:
    notes, deleted = _load()
    if not deleted:
        return "No note was deleted."
    back = deleted.pop()
    _save(sorted([*notes, back]), deleted)
    return f"It's back: {back[1]}"


def _day(when: float) -> str:
    then, now = datetime.fromtimestamp(when), datetime.now()
    days = (now.date() - then.date()).days
    return "today" if days == 0 else "yesterday" if days == 1 else f"{then:%B} {then.day}" + ("" if then.year == now.year else f", {then.year}")