"""Whose voice it is. Works on this computer, from the sound alone and not from the words.

`describe` turns a phrase into a few numbers: how strong each pitch range is on average, how much that changes, and how high
the voice is. `voices.npz` says which mixtures of those numbers tell people apart; it was worked out from the free Kokoro
voices, with noise and other rooms mixed in, and holds nobody's real voice. The owner's voice is a handful of such numbers in
`data/voice/owner.npz`. It can't be turned back into sound, stays on the computer, and goes when they ask him to forget it.
"""

import logging
import re
from difflib import SequenceMatcher, get_close_matches
from pathlib import Path

import numpy as np

from . import config

log = logging.getLogger("jarvis")

RATE = 16_000
SHORTEST = 0.7  # seconds of speech below which nobody can be told apart
SAMPLES = 5  # phrases to learn a voice from
MOST = 20  # phrases that count as much as the next one, so that he can still get used to a cold or another room
_model: dict[str, np.ndarray] | None = None


def _pitch(sound: np.ndarray) -> tuple[float, float]:
    """How high the voice is, and how much that moves, in octaves."""
    size, step = 1024, 320
    if sound.size < size:
        return 0.0, 0.0
    frames = np.lib.stride_tricks.sliding_window_view(sound, size)[::step] * np.hanning(size)
    power = np.abs(np.fft.rfft(frames, 2 * size)) ** 2
    alike = np.fft.irfft(power)[:, :size]
    low, high = RATE // 400, RATE // 65
    strength = alike[:, low:high] / (alike[:, :1] + 1e-9)
    best = strength.argmax(1)
    voiced = (strength.max(1) > 0.45) & (alike[:, 0] > alike[:, 0].max() * 0.02)
    if voiced.sum() < 5:
        return 0.0, 0.0
    octaves = np.log2(RATE / (best[voiced] + low) / 150)
    return float(np.median(octaves)), float(np.percentile(octaves, 80) - np.percentile(octaves, 20))


def describe(sound: np.ndarray, spectrum) -> np.ndarray | None:
    """`spectrum` is Whisper's own first step: 80 pitch ranges, 100 times a second. None: too short to tell."""
    sound = sound.astype(np.float32)
    loud = np.convolve(sound * sound, np.ones(400, np.float32) / 400, "same")
    spoken = np.flatnonzero(loud > loud.max() * 0.003)
    if not spoken.size:
        return None
    sound = sound[spoken[0]: spoken[-1] + 1]
    if sound.size < SHORTEST * RATE:
        return None
    ranges = np.asarray(spectrum(np.pad(sound, (0, 1600))), np.float64)[:, : sound.size // 160]
    energy = ranges.mean(0)
    ranges = ranges[:, energy > np.percentile(energy, 25)]  # what is between the words says nothing about the person
    middle = ranges.mean(1)
    height, movement = _pitch(sound)
    return np.concatenate([middle - middle.mean(), ranges.std(1), [height, movement]])


def _tell_apart(numbers: np.ndarray) -> np.ndarray:
    global _model
    if _model is None:
        with np.load(Path(__file__).with_name("voices.npz")) as file:
            _model = {name: file[name].astype(np.float64) for name in file.files}
    point = (numbers / _model["scale"] - _model["middle"]) @ _model["mix"]
    return point / (np.linalg.norm(point, axis=-1, keepdims=True) + 1e-9)


def likeness(numbers: np.ndarray, owner: np.ndarray) -> float:
    """How much more this sounds like the owner than like others: 0 is anybody, and the owner is around 3 or more."""
    person, me = _tell_apart(numbers), owner / (np.linalg.norm(owner) + 1e-9)
    others = _model["others"]  # unit vectors of the voices it was worked out from
    mine, theirs = float(person @ me), others @ me
    return (mine - float(theirs.mean())) / float(theirs.std() + 1e-6)


class Reading:
    """Follows someone who reads a sentence out loud, by what was understood of it. They may stop to breathe, or begin again."""

    ENOUGH = 0.8  # of its words. Not every one is understood

    def __init__(self, sentence: str) -> None:
        self.words = self._words(sentence)
        self._read: set[int] = set()
        self._said = 0  # words in the pieces so far
        self.fits = self.done = False  # whether the last piece belongs to the sentence, and whether that is complete

    @staticmethod
    def _words(text: str) -> list[str]:
        return [word for word in (re.sub(r"[^a-z0-9]", "", part.lower()) for part in text.split()) if word]

    def follow(self, text: str, ended: bool = False) -> int:
        """How many words of the sentence have been read. `ended`: this piece is over, and more may follow."""
        said = [(get_close_matches(word, self.words, 1, 0.75) or [""])[0] for word in self._words(text)]
        found = {block.a + i for block in SequenceMatcher(None, self.words, said, False).get_matching_blocks() for i in range(block.size)}
        self.fits = len(found) >= 2  # else it is a noise, or about something else
        read = self._read | found if self.fits else self._read
        amount = self._said + len(said) * self.fits
        share, last = len(read) / len(self.words), len(self.words) - 1
        self.done = share >= self.ENOUGH and bool(read & {last, last - 1}) or share >= 0.5 and amount >= 2 * len(self.words)  # or twice, badly heard
        if ended:
            self._read, self._said = read, amount
        if self.done:
            return len(self.words)
        return next((i + 1 for i in sorted(read, reverse=True) if len([k for k in read if k <= i]) >= 0.6 * (i + 1)), 0)


class Owner:
    """The voice he has learned, if any. `sure` says whether a phrase is theirs: True, False, or None when he can't tell.

    Real voices vary far more than the made-up ones this was tried with: from sentence to sentence, and most of all in short
    ones. So only a phrase that is long enough and sounds like someone else altogether is a no. He once took everything
    below the line for a stranger, and didn't do what his owner said.
    """

    LOOSEST, STRICTEST = 1.2, 2.0  # where the line for a sure yes may lie, the only one that approves a step
    STRANGE, LONG_ENOUGH = 0.6, 1.2  # below this it is someone else, if they spoke for that many seconds
    ROOM = 0.7  # and so much below the least that surely was theirs, which moves that line down, but not under 0

    def __init__(self) -> None:
        self.file = config.DATA / "voice" / "owner.npz"
        self.voice: np.ndarray | None = None
        self.line, self.count, self.strange = self.LOOSEST, SAMPLES, self.STRANGE
        try:
            with np.load(self.file) as file:
                self.voice, self.line = file["voice"].astype(np.float64), float(file["line"])
                self.count = int(file["count"]) if "count" in file.files else SAMPLES
                self.strange = float(file["strange"]) if "strange" in file.files else self.STRANGE
        except FileNotFoundError:
            pass  # not learned yet
        except Exception:  # damaged. He has to learn it again, but must start all the same
            log.exception("Could not read the owner's voice")

    @property
    def known(self) -> bool:
        return self.voice is not None

    def learn(self, samples: list[np.ndarray]) -> None:
        points = _tell_apart(np.array(samples))
        own = [likeness(sample, np.delete(points, i, 0).mean(0)) for i, sample in enumerate(samples)]
        self.voice = points.mean(0)
        self.line = float(np.clip(min(own) - 0.6, self.LOOSEST, self.STRICTEST))  # people sound different on other days
        self.count, self.strange = len(samples), self.STRANGE
        self._save()

    def add(self, numbers: np.ndarray | None) -> None:
        """One more phrase that was surely theirs, so that he knows them better with time."""
        if numbers is None or self.voice is None or (alike := likeness(numbers, self.voice)) < 0:  # more like anybody else than like them
            return
        self.strange = max(0.0, min(self.strange, alike - self.ROOM))
        self.voice = (self.voice * self.count + _tell_apart(numbers)) / (self.count + 1)
        self.count = min(self.count + 1, MOST)
        self._save()

    def _save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        fresh = self.file.with_name("owner.new.npz")
        np.savez(fresh, voice=self.voice, line=self.line, count=self.count, strange=self.strange)
        fresh.replace(self.file)

    def forget(self) -> None:
        self.voice = None
        self.file.unlink(missing_ok=True)

    def sure(self, numbers: np.ndarray | None, seconds: float = LONG_ENOUGH) -> bool | None:
        """`seconds`: how long they spoke."""
        if numbers is None or self.voice is None:
            return None
        alike = likeness(numbers, self.voice)
        return True if alike >= self.line else False if alike < self.strange and seconds >= self.LONG_ENOUGH else None
