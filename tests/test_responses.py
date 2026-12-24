"""GPT and DeepSeek, run against a stand-in for their servers."""

import sys
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fake_responses import KEY, FakeResponses, do, say, use
from fakes import PICTURE, BrainTestCase, FakeDesktop, FakeUI
from jarvis import responses_api as api
from jarvis.brain import HALTED, make_brain
from jarvis.config import CONNECTIONS, KEY_NAMES, KEY_PROVIDER, Settings
from jarvis.watch import NoAnswer


class ResponsesTest(BrainTestCase):
    def start(self, *replies, approve=True, key=KEY, connection="gpt", **settings):
        self.fake = FakeResponses(*replies)
        self.addCleanup(self.fake.close)
        self.desktop, self.ui = FakeDesktop(), FakeUI(approve)
        self.brain = api.ResponsesBrain(Settings(connection=connection, **settings), self.desktop, self.ui, self.fake.url, key)
        self.addCleanup(self.brain.close)

    def finish(self):
        super().finish()
        self.assertEqual(self.fake.problems, [])

    def answers(self, request=-1):
        """What the model was told after its calls, as (words, number of pictures)."""
        return [(i["output"][0]["text"], len(i["output"]) - 1) for i in self.fake.requests[request]["input"]
                if i["type"] == "function_call_output"]

    def test_plain_answer(self):
        self.start([say("It is a login page.")], address="Boss")
        self.say("What is on my screen?")
        self.assertEqual(self.ui.reply, "It is a login page.")
        request = self.fake.requests[0]
        self.assertEqual(request["model"], "gpt-6.2-sol")
        self.assertIn("'Boss'", request["instructions"])
        words, picture = request["input"][0]["content"]
        self.assertIn("What is on my screen?", words["text"])
        self.assertTrue(picture["image_url"].startswith("data:image/jpeg;base64,"))
        self.assertEqual(picture["detail"], "original")
        self.assertAlmostEqual(self.brain.session_cost, (400 * 2 + 200 * 2.5 + 400 * 0.1 + 100 * 10) / 1e6)

    def test_a_question_about_the_screen_has_no_tools(self):
        self.start([say("no")], [say("yes")], ["failed:server_error"], ["cut"], (401, "invalid_api_key"))
        self.assertEqual([self.brain.glimpse("You watch.", "Has it come?", [PICTURE, PICTURE], first) for first in (True, False)], ["no", "yes"])
        self.assertEqual([r["model"] for r in self.fake.requests], ["gpt-6-luna", "gpt-6.2-sol"])
        self.assertTrue(all("tools" not in r and r["instructions"] == "You watch." for r in self.fake.requests))
        self.assertEqual([part["type"] for part in self.fake.requests[0]["input"][0]["content"]], ["input_text", "input_image", "input_image"])
        self.assertEqual((self.fake.problems, self.brain.running), ([], False))
        for lasting in (False, False, True):
            with self.assertRaises(NoAnswer) as caught:
                self.brain.glimpse("You watch.", "Has it come?", [PICTURE], False)
            self.assertEqual(caught.exception.lasting, lasting)
        self.start([say("yes")], connection="deepseek")
        self.assertEqual([self.brain.glimpse("You watch.", "Has it come?", [PICTURE], first) for first in (True, False)], ["", "yes"])  # it has no small one

    def test_a_sign_in_that_ended_early_is_renewed_while_watching(self):
        self.start([say("yes")], connection="chatgpt_plan", key="")
        with mock.patch.object(api.chatgpt, "access_token", side_effect=lambda rejected="": KEY if rejected == "old" else "old"):
            self.assertEqual(self.brain.glimpse("You watch.", "Has it come?", [PICTURE], False), "yes")

    def test_deepseek(self):
        self.start([use(("left_click", {"coordinate": [10, 20]}))], [say("Done.")], connection="deepseek")
        with mock.patch.object(api, "price", lambda *_: (0.15, 0.6, 0.003)):
            self.say("Click it")
        self.assertEqual(self.desktop.done, [("left_click", {"coordinate": [10, 20]})])
        self.assertEqual(self.fake.requests[0]["model"], "deepseek-flash")
        self.assertNotIn("detail", self.fake.requests[0]["input"][0]["content"][1])
        self.assertEqual(self.ui.reply, "Done.")

    def test_deepseek_costs_twice_at_busy_hours(self):
        deepseek = api.PROVIDERS["deepseek"]
        def at(day, hour): return api.price(deepseek, "deepseek-flash", datetime(2026, 12, day, hour, tzinfo=timezone.utc))
        self.assertEqual(at(22, 2), (0.3, 1.2, 0.006))  # a Tuesday
        self.assertEqual(at(22, 5), (0.15, 0.6, 0.003))
        self.assertEqual(at(26, 2), (0.15, 0.6, 0.003))  # a Saturday
        self.assertEqual(api.price(api.PROVIDERS["gpt"], "gpt-6.2-sol", datetime(2026, 12, 22, 2, tzinfo=timezone.utc)), (2, 10, 0.1))

    def test_actions_run_in_order(self):
        self.start([say("Opening it."), use(("left_click", {"coordinate": [1, 2]}), ("type", {"text": "hi"}), note="Saying hi"),
                    do("open_app", name="Notes")], [say("All done.")])
        self.say("Go")
        self.assertEqual(self.desktop.done, [("left_click", {"coordinate": [1, 2]}), ("type", {"text": "hi"})])
        (first, _), (second, pictures) = self.answers()
        self.assertEqual(first, "1. left_click: OK\n2. type: OK")
        self.assertEqual((second, pictures), ("Opened Notes.", 1))
        self.assertIn(("Saying hi",), self.ui.of("status"))
        self.assertEqual(self.ui.reply, "All done.")
        # its thoughts and words go back exactly as they came
        self.assertEqual([i["type"] for i in self.fake.requests[1]["input"]],
                         ["message", "reasoning", "message", "function_call", "function_call", "function_call_output",
                          "function_call_output"])

    def test_a_failure_halts_the_rest(self):
        self.start([use(("scroll", {}), ("type", {"text": "x"})), do("open_url", url="a.com")], [say("Sorry.")])
        self.desktop.fail_on = "scroll"
        self.say("Go")
        (first, _), (second, _) = self.answers()
        self.assertTrue(first.startswith("Failed: 1. scroll: that failed\n2. type: " + HALTED))
        self.assertIn(HALTED, second)

    def test_nonsense_is_explained_to_the_model(self):
        broken = {"type": "function_call", "name": "computer", "arguments": "{not json"}
        self.start([broken], [do("computer", note="x", actions=[])], [do("dance")], [say("OK.")])
        self.say("Go")
        words = [w for w, _ in self.answers()]
        self.assertIn("computer was not understood", words[0])
        self.assertIn("at least one action", words[1])
        self.assertIn("no tool called dance", words[2])

    def test_stop_keeps_the_conversation(self):
        self.start([say("Let me think."), 3.0, say("too late")], [say("Yes.")])
        self.say("First", wait=False)
        self.until(lambda: "think" in self.ui.reply)
        started = time.monotonic()
        self.brain.stop()
        self.finish()
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertIn(("Stopped",), self.ui.of("status"))
        self.say("Second")
        self.assertEqual(self.ui.reply, "Yes.")

    def test_stop_during_an_action(self):
        self.start([use(("wait", {"duration": 1}), ("type", {"text": "no"}))], [say("Fine.")])
        self.desktop.act = lambda name, args: self.brain.stop() or "OK"
        self.say("Go")
        self.say("And now?")  # the stand-in would object to calls without answers
        self.assertEqual(self.ui.reply, "Fine.")

    def test_follow_up_while_working(self):
        self.start([0.3, use(("key", {"text": "cmd+s"}))], [say("Both done.")])
        self.say("Save it", wait=False)
        self.until(lambda: self.fake.requests)
        self.brain.submit("and close it")
        self.finish()
        self.assertIn("and close it", self.fake.requests[1]["input"][-1]["content"][0]["text"])

    def test_errors(self):
        self.start((429, "insufficient_quota"), (404, "model_not_found"), (500, ""), [say("Fine.")], (500, ""), (500, ""), (500, ""),
                   ["incomplete:content_filter"], ["cut"], ["cut"], [])
        for words in ("a", "b", "c", "d", "e", "f", "g"):
            self.say(words)
        errors = [e[0] for e in self.ui.of("error")]
        self.assertIn("needs credit", errors[0])
        self.assertIn("Pick another model", errors[1])
        self.assertIn("having trouble", errors[2])  # the single 500 before it was retried quietly
        self.assertIn("content_filter", errors[3])
        self.assertIn("Can't reach OpenAI", errors[4])
        self.assertIn("no answer", errors[5])
        self.assertEqual(len(errors), 6)

    def test_keys(self):
        self.start(key="wrong")
        self.say("Hi")
        self.assertIn("OpenAI rejected your API key", self.ui.of("error")[0][0])
        self.start(key="", connection="deepseek")
        with mock.patch.object(api, "get_api_key", lambda _: ""):
            self.say("Hi")
        self.assertIn("Add your DeepSeek API key", self.ui.of("error")[0][0])
        url = self.fake.url
        self.assertEqual(api.check_key(KEY, "gpt-6.2-sol", "gpt", url), "")
        self.assertEqual(api.check_key(KEY, "deepseek-flash", "deepseek", url), "")
        self.assertIn("rejected", api.check_key("wrong", "gpt-6.2-sol", "gpt", url))
        self.assertIn("not for GPT-6.3 Astra", api.check_key(KEY, "gpt-6.3-astra", "gpt", url))
        self.assertIn("doesn't look like a key", api.check_key("kéy\n", "gpt-6.2-sol", "gpt", url))

    def test_the_plan(self):
        self.start([do("open_app", name="Notes")], [say("Open.")], ["failed:subscription_sharing_usage_limit_exceeded"],
                   connection="chatgpt_plan", chatgpt_model="gpt-7-later")
        self.say("Open Notes")
        request = self.fake.requests[0]
        self.assertEqual((request["model"], request["tools"][0]["type"]), ("gpt-7-later", "namespace"))
        self.assertEqual(self.ui.of("usage")[0][0], "ChatGPT plan")
        self.assertEqual(self.brain.session_cost, 0)
        self.say("Again")
        self.assertIn("limit of your ChatGPT plan", self.ui.of("error")[0][0])
        self.start(key="", connection="chatgpt_plan")
        with mock.patch.object(api.chatgpt, "access_token", lambda: ""):
            self.say("Hi")
        self.assertIn("not signed in to ChatGPT", self.ui.of("error")[0][0])

    def test_long_task_rolls_over(self):
        self.start(*[[use(("left_click", {"coordinate": [i, i]}))] for i in range(1, 5)], [say("Finished.")])
        self.brain.max_images = 3
        self.say("Long job")
        first = [r["input"][0]["content"][0]["text"] for r in self.fake.requests]
        self.assertTrue(any("<progress>" in words and "Long job" in words for words in first))
        self.assertEqual(self.ui.reply, "Finished.")

    def test_getting_ready(self):
        """When he is called, the connection opens at once, and the task that follows waits for it."""
        self.start([say("Hello.")])
        self.brain.prepare()
        self.say("Hi")
        self.assertEqual(self.fake.visits, ["/models"])
        self.assertEqual(self.ui.reply, "Hello.")
        self.assertEqual(self.ui.of("error"), [])

    def test_every_connection_has_a_brain(self):
        for connection in CONNECTIONS:
            brain = make_brain(Settings(connection=connection), FakeDesktop(), FakeUI())
            brain.close()
        self.assertEqual(set(KEY_PROVIDER.values()), set(KEY_NAMES))


if __name__ == "__main__":
    unittest.main()
