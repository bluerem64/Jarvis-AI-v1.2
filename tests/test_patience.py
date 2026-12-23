"""He never thinks without end, stops when told to, and gets over a hiccup. With a pretend AI and a pretend desktop."""

import os
import queue
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fakes import FakeDesktop, FakeUI

from jarvis import brain as brain_module
from jarvis import claude_plan, config
from jarvis.brain import Brain, BrainError, Call
from jarvis.config import Settings
from jarvis.desktop import Stopped


class Busy(Exception):
    def __init__(self, status, wait=None):
        self.status, self.response = status, SimpleNamespace(headers={} if wait is None else {"retry-after": str(wait)})


class PretendBrain(Brain):
    name, quick_warm_up = "Pretend", True

    def __init__(self, *args):
        self.inbox, self.asked, self.hold = queue.Queue(), [], threading.Event()
        super().__init__(*args)

    def _image_count(self):
        return 0

    def _is_answer(self, item):
        return item != "alive"

    def _warm_up(self):
        self.hold.wait(5)

    def _work(self, text):
        self.asked.append(text)
        self._asked()
        while (item := self._next(self.inbox)) != "end":
            if item == "count":
                self._count_step()
        self._finished("Done.")


class PatienceTest(unittest.TestCase):
    def setUp(self):
        self.ui, self.desktop = FakeUI(), FakeDesktop()
        self.brain = PretendBrain(Settings(), self.desktop, self.ui)
        self.brain.hold.set()
        for name, value in (("PATIENCE", {"low": 0.3, "medium": 0.3, "high": 0.3}),
                            ("ALIVE", {"low": 0.6, "medium": 0.6, "high": 0.6}), ("RETRY_AFTER", (0.01, 0.01))):
            self.enterContext(mock.patch.object(brain_module, name, value))

    def wait(self, seconds=5):
        self.brain._thread.join(seconds)
        self.assertFalse(self.brain._thread.is_alive())

    def test_signs_of_life_are_not_an_answer(self):
        """A connection that only says it is alive. He used to think for as long as it did."""
        over = threading.Event()
        self.addCleanup(over.set)

        def go_on():
            while not over.wait(0.02):
                self.brain.inbox.put("alive")

        threading.Thread(target=go_on, daemon=True).start()
        began = time.monotonic()
        self.brain.submit("Hello")
        self.wait()
        self.assertTrue(0.5 < time.monotonic() - began < 2)  # longer than in complete silence
        self.assertIn("didn't answer", self.ui.of("error")[0][0])

    def test_after_a_sleep_the_answer_is_gone(self):
        self.brain._wait_from_now()
        self.brain._be_patient()
        self.brain._clock_at -= 3600
        with self.assertRaisesRegex(BrainError, "asleep"):
            self.brain._be_patient()

    def test_gets_over_a_hiccup(self):
        for errors, works in (([Busy(503)], True), ([Busy(503)] * 3, False), ([Busy(429, 0.01)], True), ([Busy(429, 600)], False),
                              ([Busy(429)], False), ([Busy(400)], False), ([ConnectionError()], True),
                              ([ConnectionError()] * 2, False), ([ValueError()], False)):
            left = list(errors)

            def ask():
                if left:
                    raise left.pop(0)
                return "answer"

            with self.subTest([type(e).__name__ + str(vars(e).get("status", "")) for e in errors]):
                if works:
                    self.assertEqual(self.brain._persist(ask, ConnectionError), "answer")
                else:
                    self.assertRaises(type(errors[0]), self.brain._persist, ask, ConnectionError)

    def test_words_on_the_screen_do_not_come_twice(self):
        def ask():
            self.brain._heard(seen=True)
            raise Busy(503)

        self.assertRaises(Busy, self.brain._persist, ask)

    def test_the_same_step_again_and_again(self):
        self.brain._actions = []
        click, hints = [Call("left_click", {"coordinate": [5, 5]})], []
        for _ in range(11):
            outcomes, stopped = self.brain._execute(click)
            self.assertFalse(stopped)
            hints.append(any("same step" in part for part in outcomes[-1].parts if isinstance(part, str)))
        self.assertEqual([i + 1 for i, hint in enumerate(hints) if hint], [4, 8])
        with mock.patch.object(self.brain, "_confirm", return_value=SimpleNamespace(approved=False, comment="")) as ask:
            self.assertTrue(self.brain._execute(click)[1])
        ask.assert_called_once()

    def test_a_request_instead_of_a_yes_is_not_lost(self):
        answer = SimpleNamespace(approved=False, comment="The user said: What time is it?")
        with (mock.patch.object(self.brain, "_confirm", return_value=answer), mock.patch.object(brain_module, "MAX_STEPS", 2)):
            for item in ("count", "count", "count", "end"):
                self.brain.inbox.put(item)
            self.brain.submit("Something long")
            deadline = time.monotonic() + 5
            while len(self.brain.asked) < 2 and time.monotonic() < deadline:
                time.sleep(0.01)
            self.wait()
        self.assertEqual(self.brain.asked, ["Something long", "What time is it?"])

    def test_lets_go_of_the_mouse_when_stopped(self):
        self.desktop.done.append("left_mouse_down")
        self.brain.submit("Drag it over there")
        time.sleep(0.05)
        self.brain.stop()
        self.wait()
        self.assertEqual(self.desktop.done, ["left_mouse_down", "let go"])

    def refuse_to_go_on(self, words, during=lambda: None):
        """He asks "Keep going?", and this is what he hears. Gives back what the AI was asked."""
        def confirm(*_args, **_more):
            return SimpleNamespace(approved=False, comment=f"The user said: {words}")

        self.brain.asked.clear()
        with mock.patch.object(self.brain, "_confirm", confirm), mock.patch.object(brain_module, "MAX_STEPS", 2), \
                mock.patch.object(self.brain, "_let_go", lambda _stop: during()):
            for item in ("count", "count", "count", "end"):
                self.brain.inbox.put(item)
            self.brain.submit("Something long")
            time.sleep(0.25)
            self.wait()
        while not self.brain.inbox.empty():
            self.brain.inbox.get()
        return self.brain.asked

    def test_a_no_to_going_on_is_no_new_request(self):
        for words in ("No, don't do that", "Not now", "Nah", "No thank you", "Wait", "Never mind", "Stop"):
            self.assertEqual(self.refuse_to_go_on(words), ["Something long"], words)

    def test_stop_also_ends_what_was_said_instead(self):
        self.assertEqual(self.refuse_to_go_on("Open my calendar", during=self.brain.stop), ["Something long"])
        self.assertEqual(self.refuse_to_go_on("Open my calendar"), ["Something long", "Open my calendar"])

    def test_getting_ready_is_not_in_the_way(self):
        self.brain.hold.clear()
        self.brain.prepare()
        self.brain.inbox.put("end")
        self.brain.submit("Hello")
        self.wait(2)
        self.assertEqual(self.brain.asked, ["Hello"])
        self.brain.hold.set()

    def test_stop_works_while_he_gets_ready(self):
        self.brain.quick_warm_up = False
        self.brain.hold.clear()
        self.brain.prepare()
        self.brain.submit("Hello")
        time.sleep(0.1)
        self.brain.stop()
        deadline = time.monotonic() + 1
        while self.brain.running and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertFalse(self.brain.running)
        self.brain.hold.set()
        self.brain.inbox.put("end")
        self.brain.submit("Again")
        self.wait()
        self.assertEqual(self.brain.asked, ["Again"])


class ClaudeCodeTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(config, "DATA", Path(tempfile.mkdtemp())))

    def test_no_action_outlives_its_task(self):
        desktop = FakeDesktop()
        brain = claude_plan.ClaudePlanBrain(Settings(), desktop, FakeUI())
        self.addCleanup(brain.close)
        brain._in_turn, stop, acting = True, brain._stop, threading.Event()
        brain._steps, brain._actions = 0, []

        def act(name, args):
            acting.set()
            time.sleep(0.4)  # it doesn't notice Stop at once
            desktop.done.append(name)

        desktop.act = act
        steps = {"actions": [{"action": "left_click", "coordinate": [1, 1]}, {"action": "key", "text": "Return"}]}
        threading.Thread(target=brain._call_tool, args=("computer", steps), daemon=True).start()
        self.assertTrue(acting.wait(2))
        brain.stop()
        brain._stop = threading.Event()  # the next request is here already
        brain._let_go(stop)  # which the last task does before the next one begins
        desktop.begin()
        time.sleep(0.6)
        self.assertEqual(desktop.done, ["left_click"])
        self.assertFalse(brain._stop.is_set())

    def test_a_program_that_does_not_read_blocks_nothing(self):
        code = claude_plan.ClaudeCode([sys.executable, "-c", "import time; time.sleep(30)"], dict(os.environ))
        began = time.monotonic()
        code.send({"picture": "x" * 2_000_000})
        code.close()
        self.assertLess(time.monotonic() - began, 2)
        self.assertRaises(RuntimeError, code.send, {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
