"""The status report, the weather, notes and dictation. Nothing is asked on the internet, and nothing is typed anywhere."""

import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fakes import FakeDesktop
from jarvis import briefing, config, dictation, notes, win

config.DATA = Path(tempfile.mkdtemp())
TOWNS = {"results": [
    {"name": "Portland", "latitude": 45.5, "longitude": -122.7, "admin1": "Oregon", "country": "United States"},
    {"name": "Portland", "latitude": 43.7, "longitude": -70.3, "admin1": "Maine", "country": "United States"}]}


def sky(degrees=21.6, most=24.2, rain=10, code=2):
    return {"current": {"temperature_2m": degrees, "weather_code": code},
            "daily": {"temperature_2m_max": [most], "precipitation_probability_max": [rain]}}


class BriefingTest(unittest.TestCase):
    def computer(self, load=12.0, memory=(48.0, 16 * 2 ** 30), battery=(None, True), online=True, free=0.4, hours=5):
        briefing._place.cache_clear()
        for name, value in (("processor_load", load), ("memory", memory), ("battery", battery), ("online", online),
                            ("running_for", hours * 3600), ("heaviest", [("chrome", 5 * 2 ** 30), ("code", 2 ** 30)])):
            self.enterContext(mock.patch.object(win, name, mock.Mock(side_effect=value) if isinstance(value, Exception)
                                                else mock.Mock(return_value=value)))
        self.enterContext(mock.patch.object(briefing.shutil, "disk_usage", return_value=mock.Mock(total=10 ** 12, free=free * 10 ** 12)))

    def test_all_is_well(self):
        self.computer()
        report = briefing.status()
        self.assertEqual(report.words, "All systems are running normally.")
        self.assertEqual([row.name for row in report.rows], ["Processor", "Memory", "Disk", "Network"])  # no battery here
        self.assertEqual([row.alarm for row in report.rows], [""] * 4)
        self.assertRegex(report.title, r"^\d+:\d\d [AP]M$")

    def test_says_what_is_wrong(self):
        self.computer(load=97, memory=(93.0, 16 * 2 ** 30), battery=(11, False), online=False, free=0.03, hours=24 * 20)
        words = briefing.status().words
        for part in ("97 percent", "Chrome takes the most of it, 5.0 GB", "disk is nearly full", "down to 11 percent", "no internet",
                     "on for 20 days"):
            self.assertIn(part, words)
        self.assertNotIn("normally", words)

    def test_one_thing_that_cannot_be_found_out(self):
        self.computer(load=OSError("no"), online=OSError("no"))
        self.assertEqual([row.name for row in briefing.status().rows], ["Memory", "Disk"])
        self.assertIn("Most memory: chrome 5.0 GB", briefing.for_the_ai())

    def test_the_weather(self):
        self.computer()
        with mock.patch.object(briefing, "_fetch", side_effect=[TOWNS, sky()]) as fetch:
            seen = briefing.weather("  portland,  Maine ", True)
            self.assertEqual((seen.town, seen.degrees, seen.most), ("Portland", 22, 24))
            self.assertEqual(fetch.call_args_list[0][0][1]["name"], "portland")
            asked = fetch.call_args_list[1][0][1]
            self.assertEqual((asked["latitude"], asked["temperature_unit"]), (43.7, "fahrenheit"))
        self.assertEqual(seen.words(), "The weather in Portland is 22 degrees with scattered clouds. Today it goes up to 24.")
        for code, words in ((0, "and clear"), (48, "with fog"), (63, "with rain"), (99, "with thunderstorms"), (-1, "and clear")):
            self.assertIn(words, briefing.Weather("X", 1, 1, 90, code).words())
        self.assertIn("chance of rain is 60 percent", briefing.Weather("X", 1, 9, 60, 3).words())

    def test_in_the_morning(self):
        self.computer()
        with mock.patch.object(briefing, "_fetch", side_effect=[TOWNS, sky()]):
            report = briefing.briefing("Sir", "Portland", False, ["call your mom at 4:10 PM", "the oven at 6:00 PM"])
        self.assertRegex(report.words, r"^Good (morning|afternoon|evening), Sir\. It's .+ The weather in Portland is 22 degrees")
        self.assertIn("2 reminders: call your mom at 4:10 PM and the oven at 6:00 PM.", report.words)
        self.assertEqual((report.right, report.right_under, report.rows), ("22°", "Portland, scattered clouds", ()))

    def test_without_a_town_nothing_is_asked(self):
        self.computer()
        with mock.patch.object(briefing, "_fetch") as fetch:
            report = briefing.briefing("", " ", False, [])
            fetch.assert_not_called()
        self.assertEqual((report.right, "weather" in report.words), ("", False))

    def test_the_weather_is_no_reason_to_say_nothing(self):
        self.computer()
        with mock.patch.object(briefing, "_fetch", side_effect=OSError("offline")):
            self.assertIn("I couldn't get the weather.", briefing.briefing("", "Portland", False, []).words)
            self.assertRaises(OSError, briefing.outside, "Portland", False)
        with mock.patch.object(briefing, "_fetch", return_value={}):
            self.assertRaises(LookupError, briefing.outside, "Nowhere at all", False)


class NotesTest(unittest.TestCase):
    def setUp(self):
        self.file = config.DATA / "notes.json"
        self.file.unlink(missing_ok=True)

    def test_kept_read_and_brought_back(self):
        self.assertIn("no notes", notes.read())
        self.assertEqual(notes.add("buy  milk"), "Noted: buy milk.")
        notes.add("The plumber comes on Friday.")
        self.assertEqual(notes.read(), "1. Buy milk (today)\n2. The plumber comes on Friday. (today)")
        self.assertTrue(notes.delete(1).startswith("Deleted: Buy milk\n\n"))  # a paragraph of its own
        self.assertEqual(notes.read(), "1. The plumber comes on Friday. (today)")
        self.assertEqual(notes.bring_back(), "It's back: Buy milk")
        self.assertTrue(notes.read().startswith("1. Buy milk"))  # where it was
        self.assertIn("The plumber", notes.delete())
        self.assertEqual(notes.delete(9), "There is no such note.")
        self.assertEqual(notes.add("  "), "There was nothing to note.")

    def test_many(self):
        for i in range(12):
            notes.add(f"number {i}")
        lines = notes.read().splitlines()
        self.assertEqual((lines[0], lines[2], len(lines)), ("The last 10 of 12:", "3. Number 2 (today)", 12))

    def test_a_damaged_file_is_not_written_over(self):
        for nonsense in ("{", "[]", '{"notes": 7, "deleted": []}'):
            self.file.write_text(nonsense, "utf-8")
            with self.assertLogs("jarvis", "ERROR"):
                self.assertIn("damaged", notes.add("something"))
            self.assertEqual(self.file.read_text("utf-8"), nonsense)


class WordsTest(unittest.TestCase):
    """What becomes of the words, without writing them anywhere."""

    def written(self, *phrases):
        text = ""
        for phrase in phrases:
            text += dictation.next_piece(phrase, text)
        return text

    def test_pieces_become_text(self):
        for phrases, expected in (
            (("Dear Sam.", "Thanks for your letter."), "Dear Sam. Thanks for your letter."),
            (("Dear Sam, new line, thanks for your letter.",), "Dear Sam,\nthanks for your letter."),
            (("Dear Sam.", "New paragraph.", "Thanks."), "Dear Sam.\n\nThanks."),
            (("I went to the...", "The store and", "And I met Anna"), "I went to the the store and and I met Anna"),
            (("It was good", "comma", "but late"), "It was good, but late"),
            (("We have a new line of products.",), "We have a new line of products."),
            (("I saw", "Anna"), "I saw Anna"),
            (("I think", "I'm late"), "I think I'm late"),
            (("...",), ""),
        ):
            with self.subTest(phrases):
                self.assertEqual(self.written(*phrases), expected)

    def test_when_it_is_over(self):
        for text in ("Stop dictation.", "Okay, stop dictating, please.", "Stop.", "End the dictation", "That will be all, thank you."):
            self.assertTrue(dictation.ends(text), text)
        for text in ("Goodbye, and see you soon.", "Stop the car.", "I had to stop writing to him.", "Thank you.", "Cancel my order, please."):
            self.assertFalse(dictation.ends(text), text)


class WritingTest(unittest.TestCase):
    def setUp(self):
        self.page, self.window, self.touched = "", 7, 0
        self.said = []
        self.desktop = FakeDesktop()
        for name, stand_in in (("type_char", self.type), ("press", self.press), ("parse_combo", lambda keys: keys),
                               ("foreground", lambda: self.window), ("touched", lambda: self.touched)):
            self.enterContext(mock.patch.object(win, name, stand_in))
        self.dictation = dictation.Dictation(self.desktop, self.said.append)
        self.addCleanup(self.dictation.stop, True)

    def type(self, char):
        self.assertNotIn(char, "\n\t")
        self.page += char
        self.touched += 1

    def press(self, keys):
        self.assertIn(keys, ("shift+Return", "BackSpace"))  # never Enter alone, which sends in many apps
        self.page = self.page + "\n" if keys == "shift+Return" else self.page[:-1]
        self.touched += 1

    def hear(self, *phrases):
        for phrase in phrases:
            self.dictation.hear(phrase)
        end = time.monotonic() + 5
        while (not self.dictation._work.empty() or self._busy()) and time.monotonic() < end:
            time.sleep(0.01)

    def _busy(self):
        before = self.page, len(self.said)
        time.sleep(0.12)
        return before != (self.page, len(self.said))

    def test_writes_and_takes_back(self):
        self.hear("Hello there.", "New line.", "How are you?")
        self.assertEqual(self.page, "Hello there.\nHow are you?")
        self.hear("No, scratch that.")
        self.assertEqual(self.page, "Hello there.\n")
        self.hear("Undo that", "Scratch that", "Goodbye.")
        self.assertEqual((self.page, self.said), ("Goodbye.", []))

    def test_takes_back_nothing_of_theirs(self):
        self.hear("Hello.")
        self.page += " typed by hand"
        self.touched += 5
        self.hear("Scratch that.")
        self.assertEqual(self.page, "Hello. typed by hand")
        self.assertIn("something else happened", self.said[0])
        self.hear("More.")
        self.assertEqual(self.page, "Hello. typed by handMore.")  # it is another place now, so he doesn't know what is before it
        self.window = 8
        self.hear("Scratch that.")
        self.assertTrue(self.page.endswith("More."))

    def test_not_in_a_command_window(self):
        self.desktop.risky = True
        self.hear("Delete everything.")
        self.assertEqual(self.page, "")
        self.assertIn("command window", self.said[0])

    def test_trouble_does_not_end_it(self):
        with mock.patch.object(win, "type_char", side_effect=OSError("Windows blocked the input.")):
            self.hear("Hello.")
        self.assertIn("blocked", self.said[0])
        self.hear("Again.")
        self.assertEqual(self.page, "Again.")

    def test_stops_at_once(self):
        self.dictation.hear("word " * 400)
        time.sleep(0.2)
        self.dictation.stop(at_once=True)
        time.sleep(0.15)
        length = len(self.page)
        time.sleep(0.2)
        self.assertEqual(len(self.page), length)
        self.assertLess(length, 1500)


if __name__ == "__main__":
    unittest.main()