"""Uses the whole app at random, and checks that he always comes to rest by himself: no endless listening or thinking, no crash.

Microphone, AI, voice, mouse and system are stand-ins, so nothing is heard, shown or clicked. It found what no ordinary test did.
For a longer look, or to repeat what failed: set RANDOM_SEED and RANDOM_SECONDS before starting it.
"""

import json
import logging
import os
import random
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from test_pet import QT, spin  # first: it finds jarvis, and keeps everything off the screen
from fakes import FakeDesktop

from jarvis import app as app_module
from jarvis import config, desktop, voice, watch, win
from jarvis.brain import Brain, BrainError
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

SEED = int(os.environ.get("RANDOM_SEED", random.randrange(10_000)))
SECONDS = float(os.environ.get("RANDOM_SECONDS", 15))
PATIENCE = 30  # the pretend microphone runs some 15 times too fast, so this is minutes of sound
ODD = "something odd"
QUIET = np.zeros(voice.FRAME, np.float32)
REQUESTS = ("open Spotify.", "what is this?", "louder.", "set a timer for 5 minutes.", "write a poem.", "that wasn't me.",
            "say that again.", "what time is it?", "mute yourself.", "youtube.com.", "that will be all.", "learn my voice.")
OTHER_WORDS = ("And now?", "I think so.", "Pass the salt please.", "Stop.", "Yes.", "No.", "Mhm.", "Jarvis.")
TYPED = ("hello", "louder", "stop", "cancel the timer", "open spotify", "new tab", "I'm in public", "I'm alone", "learn my voice",
         "forget my voice", "youtube.com")


class Room:
    """What can be heard. Each word has a number, and its frames consist of it."""

    def __init__(self, chance: random.Random):
        self.chance, self.words, self.sound, self.lock, self.deaf = chance, [""], [], threading.Lock(), False

    def say(self, text: str) -> None:
        with self.lock:
            for word in text.split():
                self.words.append(word)
                self.sound += [QUIET + len(self.words) - 1] * 7
            self.sound += [QUIET] * self.chance.choice((3, 10, 20, 45))

    def make_noise(self) -> None:
        """Something that isn't words."""
        with self.lock:
            self.sound += [QUIET + 0.5] * self.chance.randint(4, 60) + [QUIET] * 25

    def frames(self, live):
        while live():
            time.sleep(0.0018)
            if self.deaf:
                continue
            with self.lock:
                frame = self.sound.pop(0) if self.sound else QUIET
            yield frame

    def heard_in(self, sound: np.ndarray) -> str:
        return " ".join(self.words[number] for number in dict.fromkeys(int(n) for n in sound[::voice.FRAME] if n >= 1))


def pretend(room: Room, chance: random.Random) -> dict:
    class Microphone:
        removes_echo = True

        def frames(self, live):
            return room.frames(live)

    class Transcriber:
        class model:
            feature_extractor = staticmethod(lambda sound: np.random.default_rng(0).random((80, max(1, len(sound) // 160))))

        def __init__(self, name, *_):
            self.model_name = name

        def text(self, sound):
            time.sleep(0.004)
            return room.heard_in(sound)

        def name_chance(self, sound):
            return 0.95 if "Jarvis" in room.heard_in(sound) else 0.0

        def stop_chance(self, sound):
            return 0.95 if room.heard_in(sound) == "Stop." else 0.0

    class PretendBrain(Brain):
        def _warm_up(self):
            time.sleep(chance.choice((0, 0.02, 0.3)))

        def _image_count(self):
            return 0

        def glimpse(self, system, words, pictures, first):
            time.sleep(chance.choice((0, 0.05, 0.3)))
            what = chance.random()
            if first or what < 0.3:
                return "" if first else '{"happened": false}'
            if what < 0.45:
                raise watch.NoAnswer("No connection", what < 0.35)
            return json.dumps({"happened": True, "say": chance.choice(("Sam wrote.", "Sam asks when. What should I answer?")), "to": "Sam",
                               "reply": "At *seven*."})

        def _work(self, text):
            self._opening(text)
            self.ui.status("Thinking")
            for _ in range(chance.randint(1, 4)):
                self.desktop.sleep(chance.uniform(0.01, 0.25))
                self.ui.reply_start()
                self.ui.reply_text("Here you are. ")
                what = chance.random()
                if what < 0.12:
                    self._confirm("Send it", "To Sam")
                elif what < 0.20:
                    raise BrainError("No connection")
                elif what < 0.24:
                    raise RuntimeError(ODD)
                elif what < 0.30:
                    self.ui.presence(chance.choice(("hidden", "shown")))
                elif what < 0.36:
                    self.ui.voice(chance.random() < 0.5)
                if self.desktop.cancel.is_set():
                    raise desktop.Stopped

    class Speaker:
        voice, ready = "", True

        def __init__(self, _level, speaking, *_, **_others):
            self.on_speaking, self.until, self.open = speaking, 0.0, False

        speaking = property(lambda self: time.monotonic() < self.until)

        def audible(self):
            return self.speaking

        def say(self, _text, voice="", wait=False):
            was, self.until = self.speaking, time.monotonic() + 0.3
            if not was:
                self.on_speaking(True)
                threading.Thread(target=self._finish, daemon=True).start()

        def _finish(self):
            while self.speaking:
                time.sleep(0.01)
            self.on_speaking(False)

        def begin(self):
            self.open = True

        def add(self, text):
            if self.open:
                self.say(text)

        def flush(self):
            self.open = False

        def stop(self):
            self.open, self.until = False, 0.0

        def prepare(self):
            pass

    class Desktop(FakeDesktop):
        last_user_window = injected_escape_at = panel_hwnd = pet_hwnd = lens_hwnd = 0

        def app_called(self, name):
            return "Spotify" if name.lower() == "spotify" else None

    return {"Microphone": Microphone, "Transcriber": Transcriber, "Brain": PretendBrain, "Speaker": Speaker, "Desktop": Desktop}


def press(widget, key) -> None:
    QApplication.sendEvent(widget, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))


class Errors(logging.Handler):
    def __init__(self):
        super().__init__(logging.ERROR)
        self.found = []

    def emit(self, record):
        if ODD not in str(record.exc_info):
            self.found.append(f"{record.getMessage()} {record.exc_info[1]!r}" if record.exc_info else record.getMessage())


class RandomUseTest(unittest.TestCase):
    def setUp(self):
        self.chance = random.Random(SEED)
        self.room = room = Room(self.chance)
        made = pretend(room, self.chance)
        folder = Path(tempfile.mkdtemp())
        self.replace(config, DATA=folder, SETTINGS_FILE=folder / "settings.json")
        config.Settings(shape=self.chance.choice(("pet", "pet", "bar")), speak_replies=self.chance.random() < 0.5).save()
        for name in ("set_volume", "change_volume", "silence", "media_key", "lock_screen", "chime", "focus", "full_speed",
                     "unregister_hotkey", "wheel"):
            self.replace(win, **{name: mock.Mock(return_value=None)})
        self.replace(win, register_hotkey=mock.Mock(return_value=True))
        self.replace(voice, Microphone=made["Microphone"], Transcriber=made["Transcriber"], DEAF_SECONDS=0.3,
                     SpeechDetector=lambda: lambda frame: 1.0 if frame[0] else 0.0)
        self.replace(app_module, Speaker=made["Speaker"], Desktop=made["Desktop"], make_brain=lambda *a: made["Brain"](*a),
                     QSystemTrayIcon=mock.MagicMock(), _updated=lambda: False)
        self.replace(app_module.speech, installed=lambda: True)
        self.replace(app_module.QCursor, pos=lambda *_: QPoint(5, 500 + int(time.monotonic()) % 2))  # someone is there
        self.replace(app_module, SHORTEST_READ=1, WORDS_PER_SECOND=20, IN_USE_SECONDS=3)
        self.nothing_new, shown = threading.Event(), np.random.default_rng(SEED)
        still = np.zeros((30, 40, 3), np.uint8)
        self.replace(watch, LOOK_SECONDS=0.02, SOONEST=0.2, LATEST=0.5, IN_VAIN=1, RESTLESS=0.1, sharp=lambda _box: "picture",
                     glance=lambda _box, _across: still if self.nothing_new.is_set() else shown.integers(0, 255, (30, 40, 3)).astype(np.uint8))
        self.replace(win, monitors=lambda: [win.Monitor(0, 0, 1920, 1080, True)])
        self.errors, log = Errors(), logging.getLogger("jarvis")
        log.addHandler(self.errors)
        self.addCleanup(log.removeHandler, self.errors)
        self.replace(log, propagate=False)
        self.replace(sys, excepthook=lambda _kind, error, _where: self.errors.found.append(f"event: {error!r}"))
        self.replace(threading, excepthook=lambda error: self.errors.found.append(f"thread: {error.exc_value!r}"))
        self.app = app_module.JarvisApp(QT)
        self.app.watcher.stop()
        self.addCleanup(self.close)
        self.app.start_listening()

    def replace(self, target, **new):
        for name, value in new.items():
            self.enterContext(mock.patch.object(target, name, value))

    def close(self):
        self.app.lookout.stop()
        self.app.lens.hide()
        self.app.stop()
        self.app.voice.stop()
        self.app.panel.hide()
        self.app.pet.hide()
        spin(0.1)

    def actions(self) -> dict:
        app, chance, room = self.app, self.chance, self.room
        return {
            "asks": (9, lambda: room.say("Jarvis, " + chance.choice(REQUESTS))),
            "goes on talking": (6, lambda: room.say(chance.choice(OTHER_WORDS))),
            "leaves the TV on": (1, lambda: room.say(" ".join(["bla"] * chance.randint(20, 90)))),
            "coughs": (3, room.make_noise),
            "clicks the pet": (3, app.on_pet),
            "uses the shortcut": (2, app.on_hotkey),
            "types": (5, lambda: app.on_text(chance.choice(TYPED))),
            "answers by click": (2, lambda: app.panel.answer(chance.random() < 0.5)),
            "uses the microphone button": (1, app.toggle_voice),
            "turns listening on or off": (0.4, app.toggle_always_listen),
            "gives him an hour off": (0.4, app.toggle_rest),
            "changes his shape": (1, lambda: app.on_appearance({"shape": chance.choice(("pet", "bar"))})),
            "starts a new chat": (1, app.new_chat),
            "is reminded": (0.7, lambda: app.on_timer("Time's up.")),
            "presses Esc": (1, lambda: press(app.panel.input, Qt.Key.Key_Escape)),
            "brings back what was typed": (0.5, lambda: press(app.panel.input, chance.choice((Qt.Key.Key_Up, Qt.Key.Key_Down)))),
            "writes and clicks the button": (1, lambda: (app.panel.input.setText(chance.choice(TYPED)), app.panel._send_or_stop())),
            "saves Settings": (0.7, self.save_settings),
            "is with others, or alone": (0.7, lambda: app.set_public(chance.random() < 0.4)),
            "learns his voice": (0.4, app.learn_voice),
            "wants the screen watched": (1.5, self.watch),
            "wants it watched no more": (0.7, lambda: room.say("Jarvis, stop watching my screen.")),
        }

    def watch(self) -> None:
        if len(self.app.lookout.watches) < watch.MOST:
            chance, screen = self.chance, win.Monitor(0, 0, 1920, 1080, True)
            self.app.lookout.start(watch.begin("Sam has written", screen, 1, (0, 0, 1920, 1080), chance.random() < 0.7, chance.random() < 0.5))

    def save_settings(self) -> None:
        s = self.app.settings
        s.connection = self.chance.choice(("claude_plan", "chatgpt_plan", s.connection))
        s.speak_replies, s.pet_stays = self.chance.random() < 0.5, self.chance.random() < 0.7
        self.app.on_settings_saved()

    def unrest(self) -> list[str]:
        """What still goes on."""
        app, ear = self.app, self.app.voice._ear
        self.nothing_new.set()  # while it is quiet on the screen he watches, he is as quiet as ever
        if app.panel.question:
            app.panel.answer(self.chance.random() < 0.5)
        going_on = {
            "shows that he listens": app.panel.microphone == "listening",
            "looks busy": app.panel.busy,
            "works": app.brain.running,
            "hears someone": bool(ear and ear.hearing),
            "waits for words": bool(ear and app.voice.on and ear.attention),
            "stays open after a call": app._called_up and app.panel.isVisible(),
            "leaves an answer on the screen": app.panel.isVisible() and bool(app.panel.words()),
            "waits for a lesson": app._lessons is not None,
            "has news left": bool(app._news) or app._offered is not None or app.offering.isActive(),
            "has lost the sign that he watches": app.lookout.on and not app._hidden and not (app.pet.isVisible() or app.lens.isVisible() or app.panel.isVisible()),
            "shows a sign for nothing": not app.lookout.on and (app.lens.isVisible() or app.pet.watching is not None or app.panel.watching),
            "has sound left": bool(self.room.sound) and app.voice.on and not self.room.deaf,
            "the pet doesn't rest": app.settings.shape == "pet" and app.pet.state not in ("off", "waiting", "notice"),
        }
        return [name for name, still in going_on.items() if still]

    def test_he_always_comes_to_rest(self):
        actions = self.actions()
        names, weights = list(actions), [weight for weight, _act in actions.values()]
        end = time.monotonic() + SECONDS
        while time.monotonic() < end:
            done = []
            self.nothing_new.clear()
            if not self.app.voice.on:
                self.room.sound.clear()  # what was said while nobody listened is gone
            for _ in range(self.chance.randint(1, 7)):
                done += self.chance.choices(names, weights)
                actions[done[-1]][1]()
                spin(self.chance.choice((0.01, 0.05, 0.2, 0.5)))
            if self.chance.random() < 0.1:
                done.append("the microphone goes quiet")
                self.room.deaf = True
            limit = time.monotonic() + PATIENCE
            while self.unrest() and time.monotonic() < limit:
                spin(0.03)
            found = [error for error in self.errors.found if not (self.room.deaf and "gives no sound" in error)]  # that is true
            self.assertEqual((self.unrest(), found), ([], []), f"\nseed {SEED}, after: {', then '.join(done)}")
            self.room.deaf = False
            self.errors.found.clear()


if __name__ == "__main__":
    unittest.main(verbosity=2)
