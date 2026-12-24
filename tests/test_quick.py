"""What he does at once, without the AI: which sentences count, and what then happens. Touches nothing on the computer."""

import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QCoreApplication

from fakes import BrainTestCase, FakeDesktop, FakeUI
from jarvis import quick, win
from jarvis.brain import Brain
from jarvis.config import Settings
from jarvis.desktop import Desktop
from jarvis.timers import Timers

QT = QCoreApplication.instance() or QCoreApplication([])
APPS = {name: name for name in (
    "Spotify", "Google Chrome", "Notes", "Safari", "Visual Studio Code", "System Settings", "Calendar", "Music", "Word", "WordPad", "Photo Booth", "Font Book",
    "Script Editor", "Adobe Acrobat 2026")}


class Apps(Desktop):
    def __init__(self):
        self._apps = APPS


def order(text):
    found = quick.understand(text, Apps().app_called)
    return found and (found.kind, found.value)


class WordingTest(unittest.TestCase):
    def test_what_he_does_at_once(self):
        for text, expected in {
            "Jarvis, open Spotify.": ("app", "Spotify"),
            "Can you open Chrome please?": ("app", "Google Chrome"),
            "Hey Jarvis, launch the calendar app": ("app", "Calendar"),
            "Open Word": ("app", "Word"),
            "open YouTube": ("site", ("youtube", "youtube.com")),
            "Go to github.com.": ("site", ("github", "github.com")),
            "Google best pizza near me": ("search", ("google", "best pizza near me")),
            "Search YouTube for lofi beats": ("search", ("youtube", "lofi beats")),
            "Look up Ada Lovelace on Wikipedia.": ("search", ("wikipedia", "Ada Lovelace")),
            "Google C++ tutorial, please": ("search", ("google", "C++ tutorial")),
            "Jarvis, search the web for AT&T stock.": ("search", ("google", "AT&T stock")),
            "Remind me in an hour to call Dr. Smith.": ("timer", (3600, "call Dr. Smith")),
            "Search Google for Google stock": ("search", ("google", "Google stock")),
            "Set a timer for 1 hour and 30 minutes.": ("timer", (5400, "")),
            "Timer for two and a half minutes": ("timer", (150, "")),
            "Timer for an hour and a half": ("timer", (5400, "")),
            "Timer for one minute and thirty seconds": ("timer", (90, "")),
            "Remind me in 1 hour 15 minutes to call Sam": ("timer", (4500, "call Sam")),
            "Go to Reddit, com.": ("site", ("reddit", "reddit.com")),
            "Paws": ("media", "play"),
            "Pull up YouTube": ("site", ("youtube", "youtube.com")),
            "Open my downloads": ("folder", "Downloads"),
            "Open the desktop folder": ("folder", "Desktop"),
            "Go to the next tab": ("keys", ("ctrl+Tab", "Next tab.")),
            "What's my battery at?": ("battery", None),
            "Thank you, Jarvis.": ("thanks", None),
            "Great, thanks so much!": ("thanks", None),
            "Go to the top": ("keys", quick.KEYS[r"scroll (?:all the way )?(?:to the )?top|go to the top"]),
            "Open my notes": ("app", "Notes"),
            "Turn off the sound": ("silent", True),
            "Turn it down a little.": ("louder", -12),
            "Louder": ("louder", 12),
            "Set the volume to 30%.": ("volume", 30),
            "Mute the sound": ("silent", True),
            "Pause the music.": ("media", "play"),
            "Skip this song": ("media", "next"),
            "What time is it?": ("time", None),
            "Set a timer for 5 minutes.": ("timer", (300, "")),
            "Set a 10 minute timer": ("timer", (600, "")),
            "Timer for one hour": ("timer", (3600, "")),
            "Remind me in ten minutes to call my mom.": ("timer", (600, "call your mom")),
            "Remind me to stretch in half an hour": ("timer", (1800, "stretch")),
            "Cancel the timer": ("no timers", None),
            "How much time is left?": ("timers", None),
            "Scroll down a bit": ("scroll", ("down", 3)),
            "Lock my computer.": ("lock", None),
            "Take a screenshot.": ("picture", None),
            "Say that again.": ("again", None),
            "That wasn't me.": ("not me", None),
            "I'm in public": ("public", True),
            "I'm alone now.": ("public", False),
            "Learn my voice": ("learn", None),
            "Put on your scarf.": ("looks", {"outfit": "scarf"}),
            "Wear the silk bow": ("looks", {"outfit": "bow"}),
            "Take off the headphones": ("looks", {"outfit": "collar"}),
            "Turn into a panda!": ("looks", {"finish": "bamboo"}),
            "Be a black cat": ("looks", {"finish": "onyx"}),
            "Only listen to me": ("only me", True),
            "Status report.": ("status", None),
            "Jarvis, run a diagnostic.": ("status", None),
            "How's my computer doing?": ("status", None),
            "Good morning, Jarvis.": ("briefing", None),
            "Give me my morning briefing": ("briefing", None),
            "What's the weather like today?": ("weather", None),
            "Take dictation, please.": ("dictate", None),
            "What can you do for me?": ("help", None),
            "Read me what I copied.": ("clipboard", None),
            "Take a note: the plumber comes on Friday at Dr. Lee's.": ("note", "the plumber comes on Friday at Dr. Lee's"),
            "Make a note to call Sam": ("note", "call Sam"),
            "Take a note.": ("note", ""),
            "Read my notes": ("notes", None),
            "Delete my last note.": ("no note", 0),
            "Delete note number three": ("no note", 3),
            "Bring back that note": ("note back", None),
            "Be the core.": ("looks", {"finish": "core"}),
            "Turn into the arc reactor": ("looks", {"finish": "arc"}),
            "Be yourself again": ("looks", {"finish": "core"}),
            **({} if win.__name__.endswith("mac") or not hasattr(win, "arrange_window") else {
                "Minimize this window.": ("window", ("minimize", "Out of the way.")),
                "Maximize this": ("window", ("maximize", "As large as it gets.")),
                "Snap this to the left.": ("window", ("left", "On the left.")),
                "Put this window on the right side of the screen": ("window", ("right", "On the right.")),
                "Move this to my other monitor": ("window", ("over", "It's on the other screen.")),
                "Minimize all the windows": ("window", ("all away", "All out of the way.")),
                "Bring everything back.": ("window", ("all back", "Everything is back.")),
            }),
            "Forget my voice.": ("forget voice", None),
            **dict.fromkeys(("Stop watching.", "Jarvis, stop watching my screen.", "You can stop watching now.", "Stop monitoring the second screen",
                             "Stop keeping an eye on my screen", "Stop watching it", "Cancel the watch"), ("no watch", None)),
            **dict.fromkeys(("What are you watching?", "Are you still watching my screen?", "What are you watching for?"), ("watching", None)),
        }.items():
            with self.subTest(text):
                self.assertEqual(order(text), expected)

    def test_what_the_ai_has_to_do(self):
        for text in (
            "Open Spotify and play some jazz.", "Open the file on my desktop", "Open the settings of this app", "Open it",
            "What time is it in Tokyo?", "Play Bohemian Rhapsody", "Delete this", "Close all windows", "Google is slow today",
            "Search for it", "Turn off the lights", "Remind me tomorrow to call", "Remind me to buy milk", "Find the error on this page",
            "Pause the download", "What does this say?", "Go to the second tab", "Undo the last three changes I made",
            "Copy this to my notes", "Find my homework", "Play the video about cats", "Set the volume to 300", "Close the window",
            "Lock the file", "Time to go", "Forget that I said I like tea and remember coffee", "Set a timer for zero minutes",
            "youtube.com", "Google.com", "YouTube-dl", "Turn off the computer", "Turn off my PC", "Turn on the computer now please",
            "Open the photo", "Open the book", "Open the script", "Open that code", "Open my email from amazon.com",
            "Open the last file example.com", "Google it", "Google that", "YouTube it", "Read it to me", "Read that",
            "No thanks", "Yes, thank you", "Thank you, now write a poem", "Thank Sam for the gift", "Show me the desktop",
            "Write a note to my teacher", "Write a note saying I'm sorry", "Add a note to the presentation", "Make a note to Sam that I'm late",
            "Restore this", "Restore everything", "Make a note that this is due on Friday", "Start dictation in Word", "Read my notes for biology",
            "Good morning everyone", "Good morning, can you open my mail?", "Make a note of this page", "Take a note about what's on the screen",
            "Add a note in Word", "Write down the numbers on this page", "Move this file to the other folder", "Put this on the left", "Read this to me",
            "What's the weather in Tokyo?", "What's the status of my order?", "Delete this note", "Delete all my notes", "Minimize the risk",
            "Bring that back", "Be yourself and write an essay", "Restore this file", "What did I copy into the document yesterday?",
            "Open the document", "Switch to Claude", "Google my name and tell me what you find", "Search YouTube for jazz and play the first one",
            "Open Photoshop", "Put on some music", "Put on the news", "Switch to Panda", "Turn into a PDF", "Take off the second line",
            "Stop watching YouTube", "Stop watching the movie", "Stop watching for Sam", "Watch my screen", "Watch this video", "Keep watching my screen",
            "Are you watching the game?", "Watch the second screen and tell me when the download is done", "Stop the stopwatch",
            "Put on my playlist called scarf songs", "Be a teacher and quiz me", "Say that again in Spanish", "Send it", "Install Spotify", "Type hello", "x" * 5000,
        ):
            with self.subTest(text[:60]):
                self.assertIsNone(order(text))

    def test_which_need_no_waiting(self):
        for text, whole in (("Jarvis, open Spotify.", True), ("Set a timer for 5 minutes.", True), ("Google cats.", False),
                            ("Remind me in ten minutes.", False), ("Write a poem.", False)):
            self.assertEqual(quick.complete(text, Apps().app_called), whole, text)

    def test_an_app_wins_over_a_site_and_two_that_fit_are_neither(self):
        self.assertEqual(order("open music"), ("app", "Music"))
        with mock.patch.dict(APPS, {"Notes Pro": "", "Quick Notes": ""}):
            self.assertEqual(order("open notes"), ("app", "Notes"))
        self.assertEqual(order("open acrobat"), ("app", "Adobe Acrobat 2026"))
        with mock.patch.dict(APPS, {"One Paint": "", "Two Paint": ""}):
            self.assertIsNone(order("open paint"))

    def test_lengths_of_time(self):
        for seconds, words in ((5, "5 seconds"), (60, "1 minute"), (90, "1 minute and 30 seconds"), (3600, "1 hour"),
                               (5400, "1 hour and 30 minutes"), (0.2, "0 seconds")):
            self.assertEqual(quick.spoken(seconds), words)


class PretendBrain(Brain):
    """Only what isn't done at once gets to it."""

    def __init__(self, *args):
        self.asked, self.preparing = [], 0.0
        super().__init__(*args)

    def _warm_up(self): time.sleep(self.preparing)
    def _image_count(self): return 0
    def _work(self, text): self.asked.append(self._opening(text)); self._started = True


class AtOnceTest(BrainTestCase):
    def setUp(self):
        self.desktop, self.ui = FakeDesktop(), FakeUI()
        self.brain = PretendBrain(Settings(), self.desktop, self.ui)
        self.sound = {name: mock.Mock(return_value=None) for name in
                      ("set_volume", "change_volume", "silence", "media_key", "lock_screen", "wheel")}
        for name, stand_in in self.sound.items():
            patch = mock.patch.object(win, name, stand_in)
            patch.start()
            self.addCleanup(patch.stop)

    def ask(self, text):
        self.ui.idle.clear()
        self.brain.submit(text, quick.understand(text, Apps().app_called))
        self.finish()

    def test_does_it_without_the_ai_and_tells_it_later(self):
        self.ask("Open Spotify")
        self.assertEqual((self.ui.reply, self.brain.quick, self.brain.asked), ("Opening Spotify.", "app", []))
        self.ask("Now play some jazz on it")
        self.assertEqual(self.brain.quick, "")
        self.assertIn("Open Spotify", self.brain.asked[0])
        self.ask("And louder jazz")
        self.assertNotIn("Open Spotify", self.brain.asked[1])

    def test_does_not_wait_until_the_ai_is_ready(self):
        self.brain.preparing = 0.6
        self.brain.prepare()
        started = time.monotonic()
        for text in ("Volume up", "Turn it down", "Pause the music"):
            self.ask(text)
        self.assertLess(time.monotonic() - started, 0.4)
        self.assertEqual(self.sound["change_volume"].call_args_list, [mock.call(12), mock.call(-12)])
        self.ask("What is this?")  # but this has to
        self.assertGreater(time.monotonic() - started, 0.55)
        self.assertEqual(len(self.brain.asked), 1)

    def test_after_a_stop_he_can_speak_again(self):
        self.brain.stop()
        self.brain.prepare()
        canceled = []
        with mock.patch.object(self.ui, "reply_start", lambda: canceled.append(self.desktop.cancel.is_set())):
            self.ask("What time is it?")
        self.assertEqual(canceled, [False])

    def test_what_fails_goes_to_the_ai(self):
        for trouble in (OSError("no sound device"), RuntimeError("something else")):
            self.sound["set_volume"].side_effect = trouble
            self.ask("Volume to 20")
        self.assertEqual((len(self.brain.asked), self.ui.of("error")), (2, []))

    def test_no_keys_in_a_command_window(self):
        self.ask("Copy that")
        self.assertEqual(self.desktop.done, [("key", {"text": quick.KEYS[r"copy(?: (?:that|this|it))?"][0]})])
        self.desktop.risky = True
        self.ask("Copy that")
        self.ask("Scroll down")
        self.assertEqual((len(self.desktop.done), len(self.brain.asked)), (1, 2))
        self.sound["wheel"].assert_not_called()

    def test_every_answer(self):
        for text, answer in (("What time is it", r"It's \d+:\d\d [AP]M\."), ("What day is it", r"It's \w+day, \w+ \d+\."),
                             ("How much battery do I have left", r"\d+ percent, .+|This computer has no battery\."),
                             ("Go to reddit", r"Opening reddit\."), ("Search google for cats & dogs", r"Searching Google for “cats & dogs”\."),
                             ("Volume 40", r"Volume at 40 percent\."), ("Mute the sound", r"The sound is off\.")):
            with self.subTest(text):
                self.ask(text)
                self.assertRegex(self.ui.reply, re.compile(f"^(?:{answer})$"))
        self.assertEqual(self.brain.asked, [])

    @unittest.skipUnless(hasattr(win, "arrange_window"), "the AI does it on a Mac")
    def test_windows(self):
        with mock.patch.object(win, "arrange_window") as arrange, mock.patch.object(win, "all_windows") as everything, \
                mock.patch.object(win, "window_class", return_value="Notepad") as kind, \
                mock.patch.object(win, "monitors", return_value=[1]) as displays:
            self.ask("Snap this window to the left")
            arrange.assert_called_once_with(7, "left")
            self.ask("Move this to the other screen")
            self.assertEqual((self.ui.reply, arrange.call_count), ("There is only one screen.", 1))
            displays.return_value = [1, 2]
            self.ask("Move this to the other screen")
            arrange.assert_called_with(7, "over")
            self.ask("Bring everything back")
            everything.assert_called_once_with(False)
            self.assertEqual(self.brain.asked, [])
            kind.return_value = "WorkerW"  # nothing but the desktop is there
            self.ask("Maximize this window")
            arrange.side_effect, kind.return_value = OSError("The window didn't react."), "Notepad"
            self.ask("Maximize this window")
        self.assertEqual(len(self.brain.asked), 2)

    def test_the_ai_can_note_and_look_at_the_computer(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(quick.win, "heaviest", return_value=[("chrome", 2 ** 31)]):
            from jarvis import config

            with mock.patch.object(config, "DATA", Path(folder)):
                self.assertIn("Noted", self.brain._tool_notes({"do": "add", "text": "Milk"}))
                self.assertIn("1. Milk", self.brain._tool_notes({"do": "read"}))
            self.assertIn("chrome 2.0 GB", self.brain._tool_check_computer({}))

    def test_taken_back(self):
        self.ask("Open Spotify")
        self.brain.happened("Buy a boat", "Doing it.")
        self.brain.take_back()
        self.ask("Hello")
        self.assertNotIn("boat", self.brain.asked[0].split("<meanwhile>")[0])

    def test_the_ai_can_set_timers_too(self):
        self.assertIn("rings at", self.brain._tool_set_timer({"minutes": 1.5, "about": "tea"}))
        self.brain._tool_set_timer({"cancel_all": True})
        self.assertEqual(self.ui.of("timer"), [(90.0, "tea"), (0, "")])
        for minutes in (0, -3, 1e9):
            self.assertRaises(Exception, self.brain._tool_set_timer, {"minutes": minutes})


class TimersTest(unittest.TestCase):
    def setUp(self):
        self.file = Path(tempfile.mkdtemp()) / "timers.json"

    def timers(self):
        timers = Timers(file=self.file)
        timers.rang.connect(lambda words: self.rung.append(words))
        self.rung = []
        return timers

    def wait(self, seconds):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            QT.processEvents()
            time.sleep(0.005)

    def test_rings_once_and_on_time(self):
        timers = self.timers()
        self.assertRegex(timers.set(1, "tea"), r"I'll remind you at .+: tea\.")
        timers.set(300)
        self.wait(0.8)
        self.assertEqual(self.rung, [])
        self.wait(0.4)
        self.assertEqual(self.rung, ["Reminder: tea."])
        self.assertRegex(timers.left(), r"^4 minutes and 5\d seconds left\.$")
        self.assertEqual((timers.cancel(), timers.cancel(), timers.left()),
                         ("Canceled.", "There is nothing to cancel.", "No timer is running."))

    def test_kept_when_he_quits(self):
        self.timers().set(3600, "the oven")
        entries = json.loads(self.file.read_text("utf-8"))
        entries.append([time.time() - 600, 300, ""])
        self.file.write_text(json.dumps(entries), "utf-8")
        timers = self.timers()
        timers.start()
        self.assertEqual(self.rung, ["Time's up: 5 minutes. That was 10 minutes ago."])
        self.assertIn("the oven", timers.left())

    def test_several_at_once_come_together(self):
        """After the computer has slept. One by one, each would take the place of the one before."""
        self.file.write_text(json.dumps([[time.time() - 7200, 600, "the medicine"], [time.time() - 5, 600, "the call"]]), "utf-8")
        timers = self.timers()
        timers.start()
        self.assertEqual(self.rung, ["Reminder: the medicine. That was 2 hours ago.\nReminder: the call."])
        self.assertEqual(json.loads(self.file.read_text("utf-8")), [])

    def test_the_computer_stays_awake_for_one_that_rings_soon(self):
        with mock.patch.object(win, "stay_awake") as awake:
            timers = self.timers()
            timers.set(3 * 3600, "much later")
            self.assertEqual(awake.call_args[0], (False,))
            timers.set(0.5, "soon")
            self.assertEqual(awake.call_args[0], (True,))
            self.wait(1.3)
            self.assertEqual((len(self.rung), awake.call_args[0]), (1, (False,)))

    def test_nonsense_in_the_file(self):
        for nonsense in ("{", "[[1]]", "7", '[["a", "b", "c"]]'):
            self.file.write_text(nonsense, "utf-8")
            with self.assertLogs("jarvis", "ERROR"):
                self.assertEqual(self.timers().left(), "No timer is running.")


if __name__ == "__main__":
    unittest.main()
