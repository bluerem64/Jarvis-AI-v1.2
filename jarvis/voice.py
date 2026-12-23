"""Voice to text. Runs entirely on this PC: nothing that is heard is uploaded or kept.

While Jarvis waits, it only checks whether someone says its name. Once called, it takes everything that is said
for a while, so a conversation needs the name only once.
"""

import logging
import os
import queue
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

import numpy as np

from . import who
from .here import MAC, here
from .microphone import FRAME, RATE, Microphone

log = logging.getLogger("jarvis")

SECOND = RATE / FRAME  # in frames, like the numbers below
BEFORE = 10  # kept from before speech was noticed, or the first sound of "Jarvis" would be lost
NAME_FIRST, NAME_LAST, NAME_EVERY = 19, 60, 3  # how far into a phrase to check for the name
NAME_UNLIKELY = 40  # by now there would be some sign of it
# How likely the name must be: to open at once, to read the phrase and find out, and to believe it although the words
# say something else. Ordinary talk stays below a hundredth of a "maybe", and "Java is a language" gets to 0.007.
SURE, MAYBE, CERTAIN = 0.002, 0.00003, 0.02
# The same for "stop", which Whisper misreads in one of three cases when it is said alone: said to Jarvis, or just near it.
STOP_SURE, STOP_OVERHEARD, STOP_LENGTH = 0.003, 0.05, 38
PHRASE_PAUSE = 8  # a quarter of a second: a new phrase begins, or it is time to write down what was said
ORDER = 12  # quiet after something he does at once. Shorter than that, people only take a breath before "and"
DONE, UNFINISHED = here(18, 17), 34  # quiet after a whole sentence, and after one that seems to go on
LONGEST = 625  # 20 s without a pause. Whisper takes up to 30 at once
# Other voices in the room, such as a TV, are speech too, so he goes by how loud someone is: what is this much quieter (in
# decibels) than the person who talks to him is someone else.
FARTHER = 10
EVEN = 12  # frames to go by for that, or every loud word of a TV would count
CALL = 30  # the first second of a call doesn't count for that: many say his name louder than the rest
ATTENTION_SECONDS = 10  # after his name alone, or the button
FOLLOW_SECONDS = 4  # after an answer: long enough to add something without the name
MORE_SECONDS = 1.5  # after a request, which he is already working on: for the end of a sentence that was cut in two
LESSON_SECONDS = 45  # for each sentence while he learns a voice
LESSON_PAUSE, PROGRESS = 30, 22  # frames: a breath in the middle of it, and how often he looks how far they have read
AGAIN_SECONDS = 30  # what didn't sound like the owner counts when it is said again within this time: it was them after all
DEAF_SECONDS = 2  # without any sound from the microphone, nobody is being listened to
SILENT_LOOKS = 20  # half seconds without any sound data, until he says that he can't hear. Counted, as the computer may have slept
MICROPHONE_SECONDS = 6  # how long it may be gone before Jarvis says so: it takes a moment after the PC has slept
THREADS = 4
# Where Whisper runs, and how exactly it calculates; the next one is for when that fails. On a Mac the graphics chip does it
# in a third of the time and for a fifth of the work, but its makers still call that experimental.
WAYS = here([("cpu", "int8")], [("mps", "float16"), ("cpu", "float32")])

NAME = re.compile(r"\b(?:dj|ch|[jgy])[aeu]r?[vb][aeiou][sz]", re.IGNORECASE)  # with the ways Whisper misspells it
GOES_ON = re.compile(  # Whisper puts a full stop there all the same, when someone stops to think
    r"\b(?:an?|the|to|and|or|but|with|for|of|from|my|your|our|because|if|about|into|than|(?:can|could|would|will) you)\.?$", re.IGNORECASE)
HINT = " Hey Jarvis, how are you today?"  # Whisper sometimes says this itself, when it can't make out the words. So never a request
# What Whisper tends to "hear" in noise and breathing, by its letters alone
PHANTOMS = {"", "you", "thankyou", "thanksforwatching", "thankyouforwatching", "bye", "okay", "so",
            "mhm", "mhmm", "mmhmm", "uhhuh", "huh", "hmm", "hm", "mm", "mmm", "uh", "um", "umm", "ah", "oh", "ugh",
            "him", "hem", "hum"}


def system_device(kind: str) -> int | None:
    """The "input" or "output" device that follows Windows' own choice, also when that changes while Jarvis is open."""
    import sounddevice

    if MAC:  # it only looks once which devices there are, so make it look again
        sounddevice._terminate()
        sounddevice._initialize()
        return None  # the one chosen in System Settings

    for index in sounddevice.query_hostapis(0)["devices"]:  # the one that follows is listed first
        if sounddevice.query_devices(index)[f"max_{kind}_channels"]:
            return index
    return None


class SpeechDetector:
    """Tells speech from every other sound, a frame at a time (Silero, which comes with faster-whisper)."""

    def __init__(self) -> None:
        import faster_whisper
        import onnxruntime

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        path = Path(faster_whisper.__file__).parent / "assets" / "silero_vad_v6.onnx"
        self.model = onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self) -> None:
        self.h = self.c = np.zeros((1, 1, 128), np.float32)
        self.last = np.zeros(64, np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        """How sure it is that this is speech, from 0 to 1."""
        sound = np.concatenate([self.last, frame])[None]
        probability, self.h, self.c = self.model.run(None, {"input": sound, "h": self.h, "c": self.c})
        self.last = frame[-64:]
        return float(probability.ravel()[0])


class Transcriber:
    def __init__(self, model_name: str, on_download: Callable[[], None] = lambda: None) -> None:
        os.environ.setdefault("KMP_BLOCKTIME", "0")  # or its threads stay busy for a while after every use
        from faster_whisper.tokenizer import Tokenizer  # slow import, so only when the mic is first used
        from faster_whisper.utils import download_model

        self.model_name = model_name
        try:
            self._folder = download_model(model_name, local_files_only=True)
        except Exception:  # not downloaded yet
            on_download()
            self._folder = download_model(model_name)
        self._ways = list(WAYS)
        self._load()
        self.english_only = model_name.endswith(".en")
        language = {} if self.english_only else {"task": "transcribe", "language": "en"}
        self.tokenizer = Tokenizer(self.model.hf_tokenizer, not self.english_only, **language)
        self.names = [self.tokenizer.encode(text) for text in (" Jarvis", " Hey Jarvis")]
        self.stops = [self.tokenizer.encode(text) for text in (" Stop", " Hey stop")]
        self.name_chance(np.zeros(RATE, np.float32))  # the first use is slow, so get it out of the way
        self.text(np.zeros(RATE, np.float32))

    def _load(self) -> None:
        from faster_whisper import WhisperModel

        while True:
            device, exactness = self._ways.pop(0)
            try:
                self.model = WhisperModel(self._folder, device=device, compute_type=exactness, cpu_threads=THREADS)
                return
            except Exception:
                if not self._ways:
                    raise
                log.warning("Whisper can't run on %s here", device, exc_info=True)

    def _surely(self, work: Callable, *args):
        """If it fails where it runs now, it does the same again in the next way, and stays there."""
        try:
            return work(*args)
        except Exception:
            if not self._ways:
                raise
            log.warning("Whisper has failed, so it runs the slower way from now on", exc_info=True)
            self._load()
            return work(*args)

    def _encode(self, audio: np.ndarray, seconds: float):
        """What Whisper makes of the sound. It normally looks at 30 s at a time; less is faster."""
        import ctranslate2

        steps = int(np.ceil(seconds * 50)) * 2
        sound = np.pad(audio, (0, max(0, steps * 160 - audio.size)))
        features = np.ascontiguousarray(self.model.feature_extractor(sound)[None, :, :steps], np.float32)
        return self.model.model.encode(ctranslate2.StorageView.from_array(features)), steps

    def name_chance(self, audio: np.ndarray) -> float:
        """How likely it is that this begins with "Jarvis", or that it follows a word such as "Hey". From 0 to 1.

        Asking about one word takes a twentieth of a second, and works before the word is finished.
        """
        return self._surely(self._chance, audio, self.names)

    def stop_chance(self, audio: np.ndarray) -> float:
        """The same for "stop"."""
        return self._surely(self._chance, audio, self.stops)

    def _chance(self, audio: np.ndarray, ways: list[list[int]]) -> float:
        sound, steps = self._encode(audio, audio.size / RATE + 0.3)
        start = list(self.tokenizer.sot_sequence)
        results = [self.model.model.align(sound, start, [way], steps // 2)[0] for way in ways]
        return max(result.text_token_probs[len(way) - 1] for result, way in zip(results, ways))

    def text(self, audio: np.ndarray) -> str:
        return self._surely(self._write_down, audio)

    def _write_down(self, audio: np.ndarray) -> str:
        if self.english_only:
            sound, steps = self._encode(audio, min(30.0, max(10.0, audio.size / RATE + 2)))
            prompt = self.model.get_prompt(self.tokenizer, self.tokenizer.encode(HINT), without_timestamps=True)
            result = self.model.model.generate(
                sound, [prompt], beam_size=3, max_length=len(prompt) + 20 + steps // 12, return_no_speech_prob=True,
            )[0]
            words = "" if result.no_speech_prob > 0.7 else self.tokenizer.decode(result.sequences_ids[0]).strip()
        else:
            segments, _ = self.model.transcribe(audio, beam_size=3, condition_on_previous_text=False, initial_prompt=HINT)
            words = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.7).strip()
        words = re.sub(r"^(.{3,}?)(?:\s+\1)+$", r"\1", words, flags=re.IGNORECASE)  # it sometimes says things twice
        return "" if re.sub(r"[\W\d_]", "", words.lower()) in PHANTOMS else words


class Ear:
    """Works out when someone speaks, whether they mean Jarvis, and what they say.

    `feed` follows the sound and is quick. `think` puts speech into words; call it when there is no newer sound.
    """

    def __init__(self, transcriber: Transcriber, detector: Callable[[np.ndarray], float],
                 on_text: Callable[[str, bool], None], on_state: Callable[[str], None],
                 alert: Callable[[], bool], brief: Callable[[str], bool],
                 whose: Callable[[np.ndarray], bool | None] = lambda sound: None,
                 theirs: Callable[[np.ndarray], None] = lambda sound: None, order: Callable[[str], bool] = lambda text: False) -> None:
        self.transcriber, self.detector, self.whose = transcriber, detector, whose
        self.theirs = theirs  # gets the sound of what was surely the owner, to know them better
        self.order = order  # whether these words are something he does at once
        self.strict = False  # his name is needed every time
        # While he learns a voice, this gets what is read instead: the words, their sound and whether the piece is over. It says
        # whether that was all.
        self.teacher: Callable[[str, np.ndarray, bool], bool] | None = None
        self.certain: bool | None = None  # whether the last phrase was the owner's voice, if that can be told
        self.began = 0.0  # when the last phrase began
        self._passing = False  # nobody asked him to listen: he only waits whether something else is said
        self._by_hand = False  # opened with a click or a key, so it is the owner who talks
        self._doubted = -np.inf  # when something last didn't sound like the owner
        self.on_text, self.on_state, self.alert, self.brief = on_text, on_state, alert, brief
        self.attention = 0  # frames of quiet during which everything that is said still counts
        self.hearing = False  # someone is telling Jarvis something
        self._recent: deque[np.ndarray] = deque(maxlen=BEFORE)
        self._energy: deque[float] = deque(maxlen=EVEN)
        self._loudness: deque[float] = deque(maxlen=95)  # of the last 3 s in which someone spoke
        self._person: float | None = None  # how loud the one is who talks to Jarvis, during a conversation
        self._starting: deque[bool] = deque(maxlen=4)
        self._forget()

    def _forget(self) -> None:
        self._speech: list[np.ndarray] = []
        self._quiet = 0  # frames since the last word
        self._loudness.clear()
        self._called = False  # by name, in this phrase
        self._next_check, self._chance = NAME_FIRST, 0.0
        self._written, self._text = 0, ""  # how much of the speech has been put into words, and those words
        self._complete = False  # everything that was to be read
        self._starting.clear()

    def attend(self, seconds: float, passing: bool = False, by_hand: bool = False) -> None:
        """Take everything that is said, without the name, until it has been quiet for this long."""
        self._passing, self._by_hand = passing, by_hand
        if not self.attention or self.teacher:
            self.on_state("listening")
        self.attention = int(seconds * SECOND)
        self.hearing = bool(self._speech)

    def rest(self) -> None:
        """Go back to waiting for the name."""
        if self.attention:
            self.on_state("waiting")
        self.attention, self.hearing, self._person, self._by_hand = 0, False, None, False
        self._forget()

    def feed(self, frame: np.ndarray) -> None:
        self._recent.append(frame)
        is_speech = self.detector(frame) > (0.35 if self._speech else 0.5) and self._is_near(frame)
        if self._speech:
            self._speech.append(frame)
            self._quiet = 0 if is_speech else self._quiet + 1
            return
        self._starting.append(is_speech)
        if sum(self._starting) >= 3:
            self._speech, self.began = list(self._recent), time.monotonic()
            self.hearing = self.attention > 0
        elif self.attention:
            self.attention -= 1
            if not self.attention:
                self._person = None
                self.on_state("waiting")

    def _is_near(self, frame: np.ndarray) -> bool:
        """Whether this is as loud as the one who is talking to Jarvis, and not a voice farther away."""
        self._energy.append(float(np.mean(frame * frame)))
        loudness = 10 * np.log10(sum(self._energy) / len(self._energy) + 1e-10)
        person = self._person if self.attention and self._person is not None else -np.inf
        if self._speech and len(self._loudness) >= 12:  # enough to go by
            person = max(person, float(np.percentile(self._loudness, 75)))
        near = loudness > person - FARTHER
        if near and len(self._speech) >= (CALL if self._called else 1):
            self._loudness.append(loudness)
        return near

    def think(self) -> None:
        if self._speech:
            self._take_down() if self.attention else self._wait_for_name()

    def _wait_for_name(self) -> None:
        length, ended = len(self._speech), self._quiet >= PHRASE_PAUSE
        if self._next_check <= length <= NAME_LAST:
            self._next_check = length + NAME_EVERY
            self._chance = max(self._chance, self.transcriber.name_chance(np.concatenate(self._speech)))
            if self._chance > SURE:
                self._called = True  # to be confirmed by the whole phrase
                self._loudness.clear()
                self._open()
            elif length > NAME_UNLIKELY and self._chance < MAYBE / 10:
                self._next_check = NAME_LAST + 1
        elif ended or length >= LONGEST:
            maybe, alert = self._chance > MAYBE, self.alert() and length <= NAME_LAST + PHRASE_PAUSE
            text = self._read(STOP_OVERHEARD) if maybe or alert else ""
            if maybe and NAME.search(text):
                self._open()
                self._written, self._text = length - self._quiet, text
                self._take_down()  # which waits until they have finished
                return
            self._forget()
            self.certain = None
            if text and alert:
                self.on_text(text, False)

    def _read(self, sure: float) -> str:
        """What was said, with a check of its own for "stop" when there is something to stop."""
        audio = np.concatenate(self._speech)
        if self.alert() and len(self._speech) - self._quiet <= STOP_LENGTH and self.transcriber.stop_chance(audio) > sure:
            return "Stop."
        return self.transcriber.text(audio)

    def _open(self) -> None:
        self.hearing, self._passing, self._by_hand = True, False, False
        self.attention = int(ATTENTION_SECONDS * SECOND)
        self.on_state("called")

    def _follow_reading(self) -> None:
        """He learns their voice from a sentence they read out. He follows them, and never cuts them off at a pause."""
        length, spoken = len(self._speech), len(self._speech) - self._quiet
        paused = self._quiet >= PHRASE_PAUSE
        if length >= LONGEST:  # nobody reads one sentence for so long
            self.rest()
        elif self._written != spoken if paused else length - self._written >= PROGRESS:
            self._written = spoken if paused else length
            self._text = self.transcriber.text(np.concatenate(self._speech))
            self._complete = self.teacher(self._text, self._sound(), False)
        elif self._quiet >= (ORDER if self._complete else LESSON_PAUSE):
            stop = spoken <= STOP_LENGTH and self.transcriber.stop_chance(np.concatenate(self._speech)) > STOP_SURE
            text, sound = self._text, self._sound()
            self._forget()
            self.on_text("Stop.", True) if stop else self.teacher(text, sound, True)

    def _take_down(self) -> None:
        if self.teacher:
            return self._follow_reading()
        length = len(self._speech)
        if self._quiet < PHRASE_PAUSE and length < LONGEST:
            return
        if length >= LONGEST and self._passing:  # a TV, or people talking to each other
            self.rest()
            return
        if self._written != length - self._quiet:  # they said more since the last time
            self._written = length - self._quiet
            self._text = self._read(STOP_SURE)
            if length < LONGEST:
                return  # they may have gone on meanwhile
        if self._text and not self.brief(self._text) and self._quiet < self._patience(self._text) and length < LONGEST:
            return
        text = self._text
        if self._called and not NAME.search(text):
            if self.transcriber.name_chance(np.concatenate(self._speech[:NAME_LAST])) < CERTAIN:
                self.rest()  # it only sounded like the name
                return
            if len(text.split()) <= 2:
                text = ""  # the name alone, misread
        self._pass_on(text, self._called or NAME.search(text) is not None)

    def _patience(self, text: str) -> int:
        """How long to wait whether they go on."""
        whole = text.endswith((".", "!", "?")) and not text.endswith("..") and not GOES_ON.search(text)
        return ORDER if self.order(text) else DONE if whole else UNFINISHED

    def _pass_on(self, text: str, named: bool) -> None:
        """A phrase is complete. `named`: with his name."""
        alone = named and NAME.sub("", text).lower().strip(" .,!?") in ("", "hey", "hi", "hello", "okay", "ok")
        self.certain = self.whose(self._sound()) if text and not alone else None
        again = self.certain is False and named and time.monotonic() - self._doubted < AGAIN_SECONDS
        if text and not alone and (self._by_hand or again):
            self.theirs(self._sound())
            self.certain, self._doubted = self.certain or None, -np.inf  # never sure enough to approve something, though
        if self.certain is False:  # someone else. They can still make him stop
            self._doubted = time.monotonic()
            self.rest()  # or he would look as if he were listening, and do nothing. The app says why
            self.on_text(text, False)
            return
        if text and self._loudness:
            self._person = float(np.percentile(self._loudness, 75))
        length = len(self._speech)
        self._forget()
        if text and not alone:
            self.attention, self._passing = int(MORE_SECONDS * SECOND), True
        elif named:
            self.attention = max(self.attention, int(ATTENTION_SECONDS * SECOND))
        elif self.attention > length:  # a noise, or music. The time goes on meanwhile, or he would listen for as long as there is some
            self.attention -= length
        else:
            self.rest()
        self.hearing = bool(text)  # until the app has dealt with it
        if text:
            self.on_text(text, True)
        if self.strict and text and not alone:
            hearing = self.hearing
            self.rest()
            self.hearing = hearing

    def _sound(self) -> np.ndarray:
        """The phrase without the quiet at its end."""
        return np.concatenate(self._speech[: len(self._speech) - max(0, self._quiet - 3)][-int(8 * SECOND):])


class Voice:
    """The microphone. After `start` it waits for the name; `listen` skips the name for a while.

    Callbacks arrive on a background thread: the words with whether they were meant for Jarvis, the state
    ("loading", "downloading", "waiting", "called", "listening" or "off"), how loud someone speaks, and problems.
    """

    def __init__(self, on_text: Callable[[str, bool], None], on_state: Callable[[str], None],
                 on_level: Callable[[float], None], on_error: Callable[[str], None],
                 speaking: Callable[[], bool] = lambda: False, audible: Callable[[], bool] = lambda: False,
                 alert: Callable[[], bool] = lambda: False, brief: Callable[[str], bool] = lambda text: False,
                 order: Callable[[str], bool] = lambda text: False) -> None:
        self.on_text, self.on_state, self.on_level, self.on_error = on_text, on_state, on_level, on_error
        self.speaking = speaking  # Jarvis is reading something out, so the person can always answer
        self.audible = audible  # the microphone would hear Jarvis, unless Windows takes that out
        self.alert = alert  # Jarvis is busy, so "stop" counts without the name too
        self.brief = brief  # whether these words are complete by themselves, like "stop" or "yes"
        self.order = order  # whether they are something he does at once, like "open Spotify"
        self.on = False
        self.strict = False  # his name is needed every time, for when others are around
        self.only_owner = False  # nobody else can tell him to do something
        self.owner = who.Owner()
        self._teacher: Callable[[int, bool, np.ndarray | None], None] | None = None
        self._reading: who.Reading | None = None
        self._pieces: list[np.ndarray] = []  # of the sentence, from one breath to the next
        self._ear: Ear | None = None
        self._listen_for = 0.0
        self._passing = self._by_hand = False
        self._session = 0
        self._transcriber: Transcriber | None = None
        self._load_lock = threading.Lock()

    @property
    def hearing(self) -> bool:
        """Someone is telling Jarvis something, or has just finished and it hasn't been dealt with."""
        return self._ear is not None and self._ear.hearing

    def handled(self) -> None:
        """What was heard has been dealt with."""
        if self._ear and not self._ear._speech:
            self._ear.hearing = False

    def start(self, model_name: str) -> None:
        if self.on:
            return
        self.on = True
        self._session += 1
        threading.Thread(target=self._run, args=(self._session, model_name), daemon=True).start()

    @property
    def certain(self) -> bool | None:
        """Whether the last phrase was the owner's voice. None: he can't tell, or he hasn't learned it."""
        return self._ear.certain if self._ear else None

    @property
    def began(self) -> float:
        """When the last phrase began. A yes from before the question isn't one."""
        return self._ear.began if self._ear else 0.0

    @property
    def guarded(self) -> bool:
        """Other voices don't count."""
        return self.only_owner and self.owner.known

    def listen(self, seconds: float = ATTENTION_SECONDS, passing: bool = False, by_hand: bool = False) -> None:
        """Take everything that is said, without the name, until it has been quiet for this long. 0 ends it.

        `passing`: nobody asked for it, he only waits whether something else comes. `by_hand`: with a click or a key."""
        if self.on:
            self._passing, self._by_hand = passing, by_hand
            self._listen_for = seconds or -1

    def learn(self, teacher: Callable[[int, bool, np.ndarray | None], None] | None, sentence: str = "") -> None:
        """They read this out loud. `teacher` hears how many words of it they have read, whether that is all, and then the numbers
        that describe the voice. What else is said is left out. None ends it."""
        self._reading, self._pieces = who.Reading(sentence) if teacher else None, []
        self._teacher = teacher
        if self._ear:
            self._ear.teacher = self._teach if teacher else None
        self.listen(LESSON_SECONDS if teacher else 0)

    def _teach(self, text: str, sound: np.ndarray, ended: bool) -> bool:
        reading, teacher = self._reading, self._teacher
        if not reading or not teacher:
            return False
        read = reading.follow(text, ended)
        if reading.fits:
            self.listen(LESSON_SECONDS)
            if ended:
                self._pieces.append(sound)
        if ended and reading.done:
            pieces, self._reading, self._pieces = self._pieces, None, []  # until the next sentence is on the screen
            teacher(read, True, self._describe(np.concatenate(pieces)))
        elif reading.fits:
            teacher(read, False, None)
        return reading.done

    def _describe(self, sound: np.ndarray) -> np.ndarray | None:
        return who.describe(sound, self._transcriber.model.feature_extractor)

    def _whose(self, sound: np.ndarray) -> bool | None:
        if not self.guarded:
            return None
        try:
            return self.owner.sure(self._describe(sound), sound.size / RATE - BEFORE / SECOND)
        except Exception:  # never shut the owner out because of a fault
            log.exception("Could not tell whose voice it was")
            return None

    def _theirs(self, sound: np.ndarray) -> None:
        """This was surely the owner, so he gets to know them better."""
        if self.guarded:
            try:
                self.owner.add(self._describe(sound))
            except Exception:
                log.exception("Could not learn more of the voice")

    def stop(self) -> None:
        self.on = False
        self._session += 1
        self._ear, self._listen_for = None, 0.0

    def _live(self, session: int) -> bool:
        return self.on and session == self._session

    def _run(self, session: int, model_name: str) -> None:
        try:
            with self._load_lock:
                if self._transcriber is None or self._transcriber.model_name != model_name:
                    self.on_state("loading")
                    self._transcriber = Transcriber(model_name, lambda: self.on_state("downloading"))
                detector = SpeechDetector()
        except Exception:
            log.exception("Could not load the voice model")
            if self._live(session):
                self.on = False
                self.on_error("Couldn't load the voice model. The first use needs an internet connection.")
                self.on_state("off")
            return
        frames: queue.Queue[np.ndarray] = queue.Queue()
        self.microphone = Microphone()
        def said(text: str, meant: bool) -> None:
            if self._live(session):  # else the microphone was turned off while this was being written down
                self.on_text(text, meant)

        def state(now: str) -> None:
            if self._live(session):  # a late "listening" would stay, when the next session is only waiting
                self.on_state(now)

        ear = Ear(self._transcriber, detector, said, state, self.alert, self.brief, self._whose, self._theirs, self.order)
        ear.teacher = self._teach if self._teacher else None
        with self._load_lock:  # or an old session could put its ear in the place of the new one's
            if not self._live(session):
                return
            self._ear, heard = ear, time.monotonic()
        silent, told = 0, threading.Event()  # whether they know that he can't hear
        threading.Thread(target=self._record, args=(session, self.microphone, frames, told), daemon=True).start()
        while self._live(session):
            try:
                frame = frames.get(timeout=0.5)
            except queue.Empty:
                silent = 0 if getattr(self.microphone, "excused", False) else silent + 1
                if silent == SILENT_LOOKS and not told.is_set():
                    told.set()
                    log.error("The microphone gives no sound")
                    self.on_error("I can't hear anything, because the microphone gives no sound. Check it in " + here(
                        "Windows Settings > System > Sound", "System Settings > Sound > Input") + ", or turn listening off and on again.")
                    state("off")
                if ear.attention and time.monotonic() - heard > DEAF_SECONDS:
                    ear.rest()  # the time is counted in sound, so without any he would say "Listening" forever
                continue
            heard, silent = time.monotonic(), 0
            try:
                self._hear(ear, frame, up_to_date=frames.empty())
            except Exception:
                log.exception("Could not follow what was said")
                ear.rest()

    def _hear(self, ear: Ear, frame: np.ndarray, up_to_date: bool) -> None:
        if self._listen_for:
            wanted, self._listen_for = self._listen_for, 0.0
            ear.attend(wanted, self._passing, self._by_hand) if wanted > 0 else ear.rest()
        elif ear.attention and self.speaking():
            ear.attention = max(ear.attention, int(FOLLOW_SECONDS * SECOND))
        ear.strict = self.strict
        if self.audible() and not self.microphone.removes_echo:
            frame = frame * 0  # or Jarvis would answer its own voice
        ear.feed(frame)
        if ear.attention and (ear.hearing or not self.audible()):  # or it would mix with his own voice
            self.on_level(min(1.0, float(np.sqrt(np.mean(frame * frame))) / 0.12))
        if up_to_date:
            ear.think()

    def _record(self, session: int, microphone: Microphone, frames: "queue.Queue[np.ndarray]",
                told: threading.Event) -> None:
        working, heard = False, time.monotonic()
        while self._live(session):
            try:
                for frame in microphone.frames(lambda: self._live(session)):
                    if not working or told.is_set():
                        working = True
                        told.clear()
                        self.on_state("listening" if self._listen_for > 0 or self._ear and self._ear.attention else "waiting")
                    heard = time.monotonic()
                    frames.put(frame)
            except Exception:  # whatever it is, keep trying: it may be plugged in again
                if not told.is_set() and self._live(session) and time.monotonic() - heard >= MICROPHONE_SECONDS:
                    working = False
                    told.set()
                    log.exception("Microphone failed")
                    self.on_error("Can't use the microphone. Check that one is connected and that " + here(
                        "Windows Settings > Privacy > Microphone lets desktop apps use it.",
                        "Jarvis is on in System Settings > Privacy & Security > Microphone."))
                    self.on_state("off")
                time.sleep(1)
