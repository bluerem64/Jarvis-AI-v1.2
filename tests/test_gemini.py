"""The Gemini connection, run against a stand-in for Google's server."""

import json
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fake_gemini import KEY, FakeGemini, do, say
from fakes import PICTURE, BrainTestCase, FakeDesktop, FakeUI
from jarvis import brain, gemini
from jarvis.brain import HALTED
from jarvis.config import Settings
from jarvis.desktop import ActionError
from jarvis.watch import NoAnswer
from jarvis.win import parse_combo


class GeminiTest(BrainTestCase):
    def start(self, *replies, approve=True, key=KEY, **settings):
        self.fake = FakeGemini(*replies)
        self.addCleanup(self.fake.close)
        self.desktop, self.ui = FakeDesktop(), FakeUI(approve)
        self.brain = gemini.GeminiBrain(Settings(**settings), self.desktop, self.ui, self.fake.url, key)
        self.addCleanup(self.brain.close)

    def finish(self):
        super().finish()
        self.assertEqual(self.fake.problems, [])

    def results(self, request=-1):
        """What Gemini was told after its calls, as (report, number of images)."""
        steps = [s for s in self.fake.requests[request]["input"] if s["type"] == "function_result"]
        return [(json.loads(s["result"][0]["text"]), len(s["result"]) - 1) for s in steps]

    def test_plain_answer(self):
        self.start([say("It is a login page.")], address="Boss")
        self.say("What is on my screen?")
        self.assertEqual(self.ui.reply, "It is a login page.")
        request = self.fake.requests[0]
        self.assertEqual(request["model"], "gemini-helium")
        self.assertIn("'Boss'", request["system_instruction"])
        content = request["input"][0]["content"]
        self.assertIn("What is on my screen?", content[0]["text"])
        self.assertEqual(content[1]["mime_type"], "image/jpeg")
        self.assertAlmostEqual(self.brain.session_cost, (600 * 1.5 + 400 * 0.075 + 100 * 7.5) / 1e6)

    def test_a_question_about_the_screen_has_no_tools(self):
        self.start([say("no")], [say("yes")], 503, 404)
        self.assertEqual([self.brain.glimpse("You watch.", "Has it come?", [PICTURE, PICTURE], first) for first in (True, False)], ["no", "yes"])
        self.assertEqual([r["model"] for r in self.fake.requests], ["gemini-3.5-flash-lite", "gemini-helium"])
        self.assertTrue(all("tools" not in r and r["system_instruction"] == "You watch." for r in self.fake.requests))
        self.assertEqual([part["type"] for part in self.fake.requests[0]["input"][0]["content"]], ["text", "image", "image"])
        self.assertEqual((self.fake.problems, self.brain.running), ([], False))
        self.assertGreater(self.brain.session_cost, 0)
        for lasting in (False, True):
            with self.assertRaises(NoAnswer) as caught:
                self.brain.glimpse("You watch.", "Has it come?", [PICTURE], False)
            self.assertEqual(caught.exception.lasting, lasting)

    def test_an_area_to_watch_is_translated(self):
        self.start([do("watch_screen", what="Sam has written", area=[500, 0, 1000, 500])], [say("I'll tell you.")])
        with mock.patch("jarvis.brain.begin"):
            self.say("Tell me when Sam writes")
        self.assertEqual(self.desktop.watched, (1, [683, 0, 1366, 384]))

    def test_actions_are_translated(self):
        self.start(
            [do("click", x=500, y=250, intent="Open the menu"), do("move", x=999, y=999),
             do("drag_and_drop", start_x=0, start_y=0, end_x=100, end_y=100), do("type", text="hi", press_enter=True)],
            [do("hotkey", keys=["Control", "a"]), do("press_key", key="ArrowDown"), do("press_key", key=" "),
             do("scroll", x=500, y=500, direction="DOWN", magnitude_in_pixels=500), do("wait", seconds=2)],
            [do("zoom", region=[0, 0, 500, 500])],
            [say("Done.")],
        )
        self.say("Go")
        self.assertEqual(self.desktop.done, [
            ("left_click", {"coordinate": [683, 192]}), ("mouse_move", {"coordinate": [1365, 767]}),
            ("left_click_drag", {"start_coordinate": [0, 0], "coordinate": [137, 77]}), ("type", {"text": "hi\n"}),
            ("key", {"text": "Control+a"}), ("key", {"text": "ArrowDown"}), ("key", {"text": "space"}),
            ("scroll", {"coordinate": [683, 384], "scroll_direction": "down", "scroll_amount": 4}), ("wait", {"duration": 2.0}),
        ])
        for _, args in self.desktop.done:  # every key name must mean something to Windows
            if set(args) == {"text"} and args["text"] != "hi\n":
                parse_combo(args["text"])
        self.assertEqual(self.desktop.zoomed, [0, 0, 683, 384])
        self.assertIn(("Open the menu",), self.ui.of("status"))
        self.assertEqual([images for _, images in self.results(1)], [1, 1, 1, 1])  # Google wants one with every result

    def test_every_result_has_a_picture(self):
        """Without one, or with a JPEG, Google refuses everything that follows. The stand-in checks it too."""
        self.start([do("remember", note="Likes jazz")], [do("zoom", region=[0, 0, 500, 500]), do("click", x=1, y=1)],
                   [do("click", x=1, y=1), do("zoom", region=[0, 0, 9, 9])], [say("Noted.")])
        self.say("Remember that I like jazz")
        self.assertEqual([images for _, images in self.results()], [1, 1, 1, 1, 2])  # the last: enlarged, and the screen
        self.assertEqual(self.ui.of("error"), [])

        self.start([do("remember", note="Likes jazz")], [say("Noted.")])
        looks = iter([self.desktop.first_look()])  # the screen can't be seen any more after the first one
        self.desktop.first_look = lambda: next(looks, None) or self.fail_to_see()
        self.say("Remember that I like jazz")
        self.assertEqual(self.ui.reply, "Noted.")

    def fail_to_see(self):
        raise ActionError("no permission")

    def test_words_appear_while_they_arrive(self):
        self.start([say("Looking."), do("wait")], [say("One moment, "), 0.6, say("done.")])
        self.say("Go", wait=False)
        self.until(lambda: self.ui.reply.startswith("One moment, "))
        self.assertNotIn("done", self.ui.reply)
        self.assertTrue(self.brain.running)
        self.finish()
        self.assertEqual(self.ui.reply, "One moment, \n\ndone.")
        said = [s for s in self.fake.requests[1]["input"] if s["type"] in ("thought", "model_output", "function_call")]
        self.assertEqual(said[0]["signature"], "sig1")  # what came in pieces goes back in one
        self.assertEqual(said[1]["content"], [{"type": "text", "text": "Looking."}])
        self.assertEqual(said[2]["arguments"], {})

    def test_an_error_in_the_middle(self):
        with mock.patch("jarvis.brain.RETRY_AFTER", (0.01, 0.01)):
            self.start(["gateway_timeout"], [say("Here.")], ["resource_exhausted"])
            self.say("Hi")
            self.assertEqual((self.ui.reply, self.ui.of("error")), ("Here.", []))
            self.say("Again")
        self.assertIn("limit", self.ui.of("error")[0][0])

    def test_a_long_wait_is_shown_and_ends(self):
        with mock.patch.object(brain, "SLOW_SECONDS", 1), mock.patch.dict(brain.PATIENCE, medium=2.2):
            self.start([4.0, say("late")], [say("Back.")])
            started = time.monotonic()
            self.say("Hi")
            self.assertLess(time.monotonic() - started, 3.5)
            self.assertEqual(self.ui.of("status"), [("Thinking",), ("Still thinking, 1 s",), ("Still thinking, 2 s",)])
            self.assertIn("Gemini didn't answer for 2 seconds", self.ui.of("error")[0][0])
            self.say("And now?")
        self.assertEqual(self.ui.reply, "Back.")

    def test_failure_and_bad_arguments(self):
        self.start([do("click", x=1, y=1), do("type", text="x")], [do("click", x=5)], [do("fly")], [say("Sorry.")])
        self.desktop.fail_on = "left_click"
        self.say("Go")
        reports = [report["error"] for report, _ in self.results()]
        self.assertEqual(reports[:2], ["that failed", HALTED])
        self.assertIn("missing or wrong argument", reports[2])
        self.assertIn("no tool called fly", reports[3])
        self.assertEqual(self.desktop.done, [])

    def test_google_safety_check(self):
        sensitive = {"decision": "require_confirmation", "explanation": "Accept the cookie banner?"}
        self.start([do("click", x=1, y=1, safety_decision=sensitive)], [say("Accepted.")])
        self.say("Accept it")
        self.assertEqual(self.ui.of("confirm"), [("Allow this step?", "Accept the cookie banner?")])
        self.assertIs(self.results()[0][0]["safety_acknowledgement"], True)
        self.assertEqual(len(self.desktop.done), 1)

        self.start([do("click", x=1, y=1, safety_decision=sensitive)], [say("Hello.")], approve=False)
        self.say("Accept it")
        self.assertEqual((self.desktop.done, len(self.fake.requests)), ([], 1))  # declined: the task ends
        self.assertIn("left that step undone", self.ui.reply)
        self.say("Hi")
        self.assertIn("left that step undone", self.fake.requests[1]["input"][0]["content"][0]["text"])

        self.start([do("click", x=1, y=1, safety_decision={"decision": "blocked", "explanation": "Harmful."})])
        self.say("Go")
        self.assertEqual((self.desktop.done, self.ui.of("confirm")), ([], []))
        self.assertIn("Harmful.", self.ui.reply)

    def test_own_tools(self):
        marks = [{"kind": "circle", "x": 500, "y": 500, "radius": 100, "text": "Here"}]
        self.start([do("open_app", name="Spotify"), do("show_on_screen", marks=marks)],
                   [do("ask_confirmation", action="Send", details="To Sam")], [say("OK.")], approve=False)
        self.say("Show me")
        mark = self.ui.of("marks")[0][0][0]
        self.assertEqual((mark["x"], mark["y"]), (683, 384))
        self.assertAlmostEqual(mark["radius"], 136.6)
        self.assertIn("declined", self.results()[-1][0]["output"])

    def test_terminal_needs_approval_in_code(self):
        self.start([do("type", text="del *", press_enter=True)], [say("Fine.")], approve=False)
        self.desktop.risky = True
        self.say("Clean up")
        self.assertEqual(self.desktop.done, [])
        self.assertIn("did not allow", self.results()[0][0]["error"])

    def test_stop_is_immediate_and_the_next_task_works(self):
        self.start([2.0, say("late")], [say("Second answer.")])
        self.say("First", wait=False)
        self.until(lambda: self.fake.requests)
        started = time.monotonic()
        self.brain.stop()
        self.finish()
        self.assertLess(time.monotonic() - started, 0.5)
        self.say("Second")
        self.assertEqual(self.ui.reply, "Second answer.")
        self.assertIn("User: First", self.fake.requests[1]["input"][0]["content"][0]["text"])

    def test_steering_mid_task(self):
        self.start([0.3, do("wait")], [0.3, say("Switched.")], [say("Bold too.")])
        self.say("Open Word", wait=False)
        self.until(lambda: self.fake.requests)
        self.brain.submit("Actually, open Excel")
        self.until(lambda: len(self.fake.requests) == 2)
        self.brain.submit("And make it bold")
        self.finish()
        self.assertIn("Actually, open Excel", self.fake.requests[1]["input"][-1]["content"][0]["text"])
        self.assertIn("And make it bold", self.fake.requests[2]["input"][-1]["content"][0]["text"])
        self.assertEqual(self.ui.reply, "Bold too.")

    def test_errors_are_explained_and_recovered_from(self):
        with mock.patch("jarvis.brain.RETRY_AFTER", (0.01, 0.01)):
            self.start(429, 404, 503, [say("Back.")], 500, 500, 500, [], [say("Fine.")])
            for words in "abcdef":
                self.say(words)
        errors = [e[0] for e in self.ui.of("error")]
        self.assertIn("limit", errors[0])
        self.assertIn("Pick another model", errors[1])
        self.assertIn("having trouble", errors[2])  # the single 503 before it was retried quietly
        self.assertIn("no answer", errors[3])
        self.assertEqual(len(errors), 4)
        self.assertEqual(self.ui.reply, "Fine.")

    def test_limits_say_what_to_do(self):
        def told(message):
            return gemini.GeminiError(429, message).explain("gemini-helium")

        self.assertIn("isn't free", told("Rate limit exceeded for model x (limit: 0 input tokens per minute on Free Tier)."))
        self.assertIn("today", told("Rate limit exceeded for model x (limit: 20 requests per day on Free Tier)."))
        self.assertIn("Wait a little", told("Rate limit exceeded for model x (limit: 10 requests per minute on Free Tier)."))

    def test_wrong_and_missing_keys(self):
        self.start(key="wrong")
        self.say("Hi")
        self.assertIn("rejected your Gemini API key", self.ui.of("error")[0][0])
        self.start(key="")
        with mock.patch.object(gemini, "get_api_key", lambda _: ""):
            self.say("Hi")
        self.assertIn("Add your Gemini API key", self.ui.of("error")[0][0])
        self.assertEqual(gemini.check_key(KEY, "gemini-helium", self.fake.url), "")
        self.assertIn("rejected", gemini.check_key("wrong", "gemini-helium", self.fake.url))
        self.assertIn("can't use Gemini Carbon", gemini.check_key(KEY, "gemini-4-carbon", self.fake.url))
        self.assertIn("doesn't look like a key", gemini.check_key("kéy\n", "gemini-helium", self.fake.url))

    def test_long_task_rolls_over(self):
        self.start(*[[do("click", x=i, y=i)] for i in range(1, 5)], [say("Finished.")])
        self.brain.max_images = 3
        self.say("Long job")
        first = [r["input"][0]["content"][0]["text"] for r in self.fake.requests]
        self.assertTrue(any("<progress>" in words and "Long job" in words for words in first))
        self.assertEqual(self.ui.reply, "Finished.")

    def test_spend_pause(self):
        self.start([do("click", x=1, y=1)], [say("never")], approve=False, pause_every_usd=0.001)
        self.say("Go")
        self.assertEqual(len(self.fake.requests), 1)
        self.assertEqual(self.ui.of("confirm")[0][0], "Keep going?")


if __name__ == "__main__":
    unittest.main()
