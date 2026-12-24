"""Reads replies out loud with Kokoro, a free AI voice that runs on this PC. Nothing is uploaded.

One thread turns sentences into sound and another plays them, so the next
sentence is ready when the last one ends. When the person starts talking, Jarvis
goes quiet at once, and picks up where it was if they had nothing to say to it.
"""

import hashlib
import logging
import queue
import re
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager

import numpy as np

from . import config
from .here import MAC
from .voice import system_device

log = logging.getLogger("jarvis")

RATE = 24_000
CHUNK = 960  # 40 ms
MAX_SPOKEN = 700  # characters of one reply; the screen has the rest
BREATH_SECONDS = 0.25  # between two sentences
ECHO_SECONDS = 0.2  # how long the room may still echo the last word; longer would miss a quick "yes"
LOUDNESS = 0.125  # like speech in other apps
GONE_SECONDS = 3  # a sound card that doesn't take any sound for so long is gone, like headphones that were taken off
GONE = "My voice was cut off, because the headphones or speakers went away. The text is here."
# Long sentences are spoken in parts, split at a comma if there is one, so that the first words come soon.
PART = re.compile(r".{1,160}$|.{40,160}[,;:–—](?=\s)|.{40,160}(?=\s)|.{1,160}")
FIRST = re.compile(r".{24,100}?[,;:–—](?=\s)")  # the first words of a long sentence, which come sooner by themselves

FOLDER = config.ROOT / "data" / "voice"
SOURCE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
FILES = {  # name -> (bytes, SHA-256)
    "kokoro-v1.0.onnx": (325_505_369, "beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a"),
    "voices-v1.0.bin": (28_214_398, "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
}


def installed() -> bool:
    return all((FOLDER / name).exists() for name in FILES)


def spoken(text: str) -> str:
    """Text as it should be heard: no Markdown, web addresses shortened to their site."""
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://(?:www\.)?([^/\s)]+)\S*", r"\1", text)
    text = re.sub(r"(?m)^\s*(?:#+|[-*•]|>)\s+", "", text)
    text = re.sub(r"\*+|`+|__|[\u2600-\u27bf\ufe0f\U0001f000-\U0001faff]", "", text)
    text = re.sub(r"\s*\|\s*", ", ", text).replace("→", " to ")
    text = " ".join(text.split()).strip(" ,")
    return text if re.search(r"\w", text) else ""


class Speaker:
    """Speaks sentences in order. Call it from the app's own thread.

    Callbacks arrive on background threads: how loud the speech is, whether
    sound is playing, and short messages for the person ("" clears the last one).
    Nothing is played for as long as `person_talking` says so.
    """

    def __init__(self, on_level: Callable[[float], None], on_playing: Callable[[bool], None],
                 on_message: Callable[[str], None], person_talking: Callable[[], bool] = lambda: False,
                 engine: "Engine | None" = None) -> None:
        self.on_level, self.on_playing, self.on_message = on_level, on_playing, on_message
        self.person_talking = person_talking
        self.voice = config.Settings.speak_voice
        self._engine = engine or Engine(on_message)
        self._reply: str | None = None  # the part of a streaming reply not yet queued; None: not reading one
        self._length = 0
        self._round = 0  # goes up on stop, which cancels everything queued before
        self._left = 0  # sentences of this round still to be heard
        self._lock = threading.Lock()
        self._texts: queue.Queue[tuple[int | None, str, str]] = queue.Queue()
        self._clips: queue.Queue[tuple[int | None, np.ndarray | Exception | None]] = queue.Queue()
        self._ready = self._started = self._sounding = False
        self._echo_until = 0.0
        self._player: threading.Thread | None = None  # who plays. One that got stuck in the sound card is replaced
        self._stuck: threading.Thread | None = None
        self._asked_card = 0.0  # since when the sound card has been busy with something

    @property
    def ready(self) -> bool:
        """Whether the voice has been loaded."""
        return self._ready

    @property
    def speaking(self) -> bool:
        """True from the first queued sentence until the last one has been heard."""
        return self._left > 0

    def audible(self) -> bool:
        """True while a microphone in the room would pick this up."""
        return self._sounding or time.monotonic() < self._echo_until

    # --- a reply that arrives in pieces ------------------------------------------------

    def begin(self) -> None:
        self.flush()
        self._reply, self._length = "", 0

    def add(self, text: str) -> None:
        """More of the reply. Each sentence is spoken as soon as it is complete."""
        if self._reply is None:
            return
        self._reply += text
        while end := re.search(r"(?<=.{12})(?:[.!?…][\"'”’)*_]*\s+|:\s*\n|\n)", self._reply, re.DOTALL):
            sentence, self._reply = self._reply[: end.end()], self._reply[end.end():]
            self._say_part(sentence)

    def flush(self) -> None:
        """Speak what there is, because the reply has ended or paused."""
        if self._reply:
            rest, self._reply = self._reply, ""
            self._say_part(rest)

    def _say_part(self, text: str) -> None:
        if self._length > MAX_SPOKEN:
            return
        self._length += len(text)
        self.say(text if self._length <= MAX_SPOKEN else "The rest is on your screen.")

    # --- speaking --------------------------------------------------------------------------

    def say(self, text: str, voice: str = "", wait: bool = False) -> None:
        """Without `wait`, stays silent while the voice is still loading: late speech is confusing."""
        text = spoken(text)
        if text and (self._ready or wait):
            with self._lock:
                if not self._left:
                    self._clips.put((self._round, None))  # open the speakers already: some swallow the first moment of sound
                first = FIRST.match(text) if not self._left and len(text) > 90 else None
                parts = [first[0], *PART.findall(text[first.end():].strip())] if first else PART.findall(text)
                for part in parts:
                    self._left += 1
                    self._texts.put((self._round, part.strip(), voice or self.voice))
            self._start()

    def prepare(self) -> None:
        """Load the voice, which downloads it the first time."""
        self._texts.put((None, "", self.voice))
        self._start()

    def stop(self) -> None:
        """Go quiet at once, and skip the rest of the current reply."""
        self._reply = None
        with self._lock:
            self._round += 1
            self._left = 0

    def _start(self) -> None:
        if not self._started:
            self._started = True
            self._player = threading.Thread(target=self._play, daemon=True)
            self._player.start()
            for work in (self._make, self._watch):
                threading.Thread(target=work, daemon=True).start()

    def _watch(self) -> None:
        """A net under `_put`: whatever else hangs in the sound card, he must not look as if he spoke, and listen, without end."""
        while True:
            time.sleep(min(0.5, GONE_SECONDS / 4))
            since = self._asked_card
            if not since or time.monotonic() - since < 2 * GONE_SECONDS:
                continue
            with self._lock:
                if self._asked_card != since:
                    continue  # it has just answered
                log.error("The sound card doesn't answer")
                self._asked_card = 0.0
                self._stuck, self._player = self._player, threading.Thread(target=self._play, daemon=True)
            self.stop()
            if self._sounding:
                self._set_sounding(False)
            self._player.start()
            self.on_message(GONE)

    def _playing(self) -> bool:
        return self._player is threading.current_thread()

    @contextmanager
    def _card(self):
        """Around everything that waits for the sound card."""
        self._asked_card = time.monotonic()
        try:
            yield
        finally:
            if self._playing():
                self._asked_card = 0.0

    def _make(self) -> None:
        """Turn sentences into sound, ahead of the playing."""
        while True:
            round_, text, voice = self._texts.get()
            if round_ not in (None, self._round):
                continue
            try:
                self._engine.load()
                self._ready = True
                if text:
                    self._clips.put((round_, self._engine.sound(text, voice)))
            except Exception as err:
                self._clips.put((round_, err))

    def _play(self) -> None:
        stream = None
        while self._playing():
            try:
                round_, clip = self._clips.get(timeout=0.1 if stream else None)
            except queue.Empty:
                if not self.speaking:  # stopped between two sentences
                    stream = self._close(stream)
                continue
            try:
                if isinstance(clip, Exception):
                    raise clip
                if round_ != self._round:
                    continue
                if clip is None:
                    before, stream = stream, None  # it is closed even if no new one can be opened
                    stream = self._open(before)
                    continue
                self._play_clip(stream, round_, clip)
                if not self._playing():
                    break
                with self._lock:
                    if round_ == self._round:
                        self._left -= 1
                if not self.speaking:
                    stream = self._close(stream)
            except Exception as err:  # the text is still on screen
                if not self._playing():
                    break
                log.error("Could not speak", exc_info=err)
                self.stop()
                stream = self._close(stream)
                self.on_message(_explain(err))
        if stream is not None:
            stream.close()  # by the thread that was stuck in it. If another one did, it would crash

    def _open(self, stream):
        stream = self._close(stream)
        if not self._playing():
            return stream
        if self._stuck:
            self._stuck.join(1)
            if self._stuck.is_alive():  # to look for devices again now would pull the sound card from under its feet
                raise OSError("The sound card still hangs")
            self._stuck = None
        import sounddevice

        with self._card():
            stream = sounddevice.OutputStream(samplerate=RATE, channels=1, dtype="int16", device=system_device("output"))
            if not self._playing():
                return stream
            try:
                stream.start()
                self._put(stream, np.zeros(RATE // 4, np.int16))
            except Exception:
                stream.close()
                raise
        return stream

    def _put(self, stream, sound: np.ndarray) -> None:
        """A Mac's sound card never comes back from `write` if its device goes away, so ask first whether it has room."""
        for at in range(0, sound.size, CHUNK):
            piece, since = sound[at:at + CHUNK], time.monotonic()
            with self._card():
                while MAC and stream.write_available < piece.size:
                    if time.monotonic() - since > GONE_SECONDS:
                        raise _Gone("The sound card doesn't take any sound")
                    time.sleep(0.004)
                stream.write(piece.reshape(-1, 1))

    def _play_clip(self, stream, round_: int, clip: np.ndarray) -> None:
        if self._sounding:
            clip = np.concatenate([np.zeros(int(RATE * BREATH_SECONDS), np.int16), clip])
        at = 0
        while at < clip.size and round_ == self._round:
            if self.person_talking():
                if self._sounding:
                    with self._card():
                        stream.abort()  # drops what is still in the sound card
                    at = _phrase_start(clip, at - int(stream.latency * RATE))
                    self._set_sounding(False)
                time.sleep(0.02)
                continue
            if not self._sounding:
                if stream.stopped:
                    with self._card():
                        stream.start()
                self._set_sounding(True)
            piece = clip[at:at + CHUNK]
            self._put(stream, piece)
            if not self._playing():
                return
            self.on_level(min(1.0, float(np.sqrt(np.mean((piece / 32768.0) ** 2))) / 0.2))
            at += CHUNK
        if round_ != self._round:
            with self._card():
                stream.abort()

    def _close(self, stream):
        """Gives the stream back if this thread got stuck in it and was replaced: it then closes it at its end."""
        if stream is not None:
            with self._card():
                if not stream.stopped:
                    self._finish(stream)
                if not self._playing():
                    return stream
                stream.close()
        if self._sounding:
            self._set_sounding(False)

    @staticmethod
    def _finish(stream) -> None:
        """Wait until the last word has been played. `stop` does that, but on a Mac it would wait forever for a device that is gone."""
        if not MAC:
            return stream.stop()
        room, same, end = -1, 0, time.monotonic() + 1
        while same < 8 and time.monotonic() < end:  # until no more of it is taken out
            time.sleep(0.01)
            room, before = stream.write_available, room
            same = same + 1 if room == before else 0
        stream.abort()

    def _set_sounding(self, sounding: bool) -> None:
        self._sounding = sounding
        if not sounding:
            self._echo_until = time.monotonic() + ECHO_SECONDS
            self.on_level(0.0)
        self.on_playing(sounding)


class Engine:
    """The Kokoro voice model. Slow: used from the speaker's own thread."""

    def __init__(self, on_message: Callable[[str], None]) -> None:
        self.on_message = on_message
        self._kokoro = None

    def load(self) -> None:
        if self._kokoro is not None:
            return
        import onnxruntime
        from kokoro_onnx import Kokoro

        for name in FILES:
            if not (FOLDER / name).exists():
                self._download(name)
        self.on_message("")
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 6
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")  # as fast, for a third less work
        session = onnxruntime.InferenceSession(str(FOLDER / "kokoro-v1.0.onnx"), options, providers=["CPUExecutionProvider"])
        self._kokoro = Kokoro.from_session(session, str(FOLDER / "voices-v1.0.bin"))
        self.sound("Ready.", config.Settings.speak_voice)  # the first sentence is slow, so get it out of the way

    def sound(self, text: str, voice: str) -> np.ndarray:
        """16-bit samples at RATE."""
        samples, _rate = self._kokoro.create(text, voice=voice, lang="en-gb" if voice.startswith("b") else "en-us")
        return (_even(np.asarray(samples, np.float32).ravel()) * 32767).astype(np.int16)

    def _download(self, name: str) -> None:
        import httpx2 as httpx

        size, digest = FILES[name]
        FOLDER.mkdir(parents=True, exist_ok=True)
        part, received, check, shown = FOLDER / f"{name}.part", 0, hashlib.sha256(), -1
        with httpx.stream("GET", SOURCE + name, follow_redirects=True, timeout=30.0) as response, part.open("wb") as file:
            response.raise_for_status()
            for block in response.iter_bytes(1 << 20):
                file.write(block)
                check.update(block)
                received += len(block)
                percent = received * 100 // size
                if percent >= shown + 5:
                    shown = percent
                    self.on_message(f"Getting my voice. The first time, this is a {size / 1e6:.0f} MB download: {percent}%")
        if check.hexdigest() != digest:
            part.unlink()
            raise RuntimeError(f"{name} did not arrive intact")
        part.replace(FOLDER / name)


def _phrase_start(clip: np.ndarray, at: int) -> int:
    """The last short pause at least half a second before `at`: where to pick up after an interruption."""
    step = RATE // 50
    pieces = clip[: max(0, at) // step * step].astype(np.int32).reshape(-1, step)
    quiet = np.abs(pieces).max(axis=1, initial=0) < 400
    for i in range(quiet.size - 25, 2, -1):
        if quiet[i - 3:i].all():
            return (i - 1) * step
    return 0


def _even(samples: np.ndarray) -> np.ndarray:
    """Bring speech to LOUDNESS. Kokoro is quieter than other apps, and each of its voices differs."""
    power = np.mean(samples[: samples.size // 480 * 480].reshape(-1, 480) ** 2, axis=1)
    voiced = power[power > 1e-5]
    if voiced.size:
        samples = samples * min(4.0, LOUDNESS / float(np.sqrt(voiced.mean())))
    size = np.abs(samples)
    return np.where(size <= 0.8, samples, np.sign(samples) * (0.8 + 0.2 * np.tanh((size - 0.8) / 0.2)))  # round off peaks


class _Gone(OSError):
    """The headphones or speakers were taken away."""


def _explain(err: Exception) -> str:
    if isinstance(err, _Gone):
        return GONE
    if isinstance(err, ModuleNotFoundError):
        return "My voice isn't installed yet, so read my replies here."
    if type(err).__module__.startswith("httpx") or "intact" in str(err):
        return "Couldn't download my voice. Check your internet connection, then turn spoken replies on again."
    return "I can't speak right now, so read my replies here. Check that your speakers are connected."
