"""The Mac's own parts, without touching the mouse, the keyboard or the microphone."""

import contextlib
import re
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

if sys.platform != "darwin":
    raise unittest.SkipTest("for the Mac")

import numpy as np
from PySide6.QtWidgets import QApplication

from jarvis import desktop, mac_microphone, mac_screen, win
from jarvis.brain import SYSTEM

ROOT = Path(__file__).resolve().parent.parent

qt = QApplication.instance() or QApplication([])


class KeysTest(unittest.TestCase):
    def test_combinations(self):
        self.assertEqual(win.parse_combo("cmd+shift+4"), [win.COMMAND, win.SHIFT, 21])
        self.assertEqual(win.parse_combo("ctrl + Escape".replace(" ", "")), [win.CONTROL_KEY, win.VK_ESCAPE])
        self.assertEqual(len(win.parse_combo("cmd+C")), 2)  # the C key, without Shift
        self.assertIn(win.SHIFT, win.parse_combo("?"))
        self.assertEqual(win.parse_combo("Delete"), [117])
        self.assertEqual(win.parse_combo("BackSpace"), [51])
        for bad in ("nosuchkey", "", "+cmd+nosuch"):
            with self.assertRaises(ValueError):
                win.parse_combo(bad)

    def test_layouts_with_other_letters_while_command_is_held(self):
        """"Dvorak - QWERTY ⌘": cmd+C was sent as cmd+I."""
        with mock.patch.object(win, "_layout", (time.monotonic() + 100, {"c": (34, False)}, {"c": (8, False)})):
            self.assertEqual((win.parse_combo("cmd+c")[1:], win.parse_combo("c"), win.parse_combo("ctrl+c")[1:]), ([8], [34], [34]))

    def test_shortcut_as_qt_writes_it(self):
        """Qt says "Ctrl" for the Command key."""
        self.assertEqual(win._from_qt("Ctrl+Space"), "cmd+Space")
        self.assertEqual(win._from_qt("Meta+Shift+J"), "ctrl+Shift+J")
        self.assertEqual(win._from_qt("Ctrl++"), "cmd++")
        self.assertEqual(win.hotkey_label("Alt+Space"), "⌥Space")
        self.assertEqual(win.hotkey_label("Ctrl+Shift+J"), "⇧⌘J")

    def test_modifiers_are_let_go_even_if_a_key_fails(self):
        with mock.patch.object(win, "_post", side_effect=OSError):
            with self.assertRaises(OSError):
                win.press(win.parse_combo("cmd+a"))
            with self.assertRaises(OSError):
                win.keys_up(win.parse_combo("cmd+a"))
        self.assertFalse(win._held)

    def test_nothing_is_done_silently_without_permission(self):
        """macOS drops clicks and keys without a word, and the AI would believe that they arrived."""
        with (mock.patch.object(win.Quartz, "CGPreflightPostEventAccess", lambda: False), mock.patch.object(win, "allowed", lambda _what: False),
              mock.patch.object(win.Quartz, "CGEventPost") as post):
            with self.assertRaisesRegex(OSError, "turn on Jarvis"):
                win.set_cursor(5, 5)
            post.assert_not_called()

    def test_clicks_in_a_row_are_counted(self):
        sent = []
        with mock.patch.object(win, "_post", sent.append), mock.patch.object(win, "_where", lambda: (50.0, 50.0)):
            for _ in range(3):
                win.button("left", True)
                win.button("left", False)
        counts = [win.Quartz.CGEventGetIntegerValueField(e, win.Quartz.kCGMouseEventClickState) for e in sent]
        self.assertEqual(counts, [1, 1, 2, 2, 3, 3])


class DesktopTest(unittest.TestCase):
    def test_the_mouse_button_is_not_left_pressed(self):
        """After a Stop in the middle of a drag, the whole Mac acted strangely until the next click."""
        fake, sent = desktop.Desktop.__new__(desktop.Desktop), []
        fake.panel_hwnd = fake.pet_hwnd = fake.lens_hwnd = 0
        with mock.patch.object(win, "button", lambda name, down: sent.append((name, down))):
            fake._pressed = False
            fake.let_go()
            self.assertEqual(sent, [])
            fake._do_left_mouse_down({})
            fake.let_go()
            fake.let_go()
        self.assertEqual(sent, [("left", True), ("left", False)])

    def test_finds_an_app_installed_since_he_started(self):
        fake = desktop.Desktop.__new__(desktop.Desktop)
        fake._apps, fake.cancel, fake._expected = {"Notes": "/Notes.app"}, threading.Event(), None
        with mock.patch.object(win, "installed_apps", lambda: {"Notes": "/Notes.app", "Spotify": "/Spotify.app"}):
            self.assertEqual(fake.find_app("spotify"), "Spotify")
            self.assertRaises(desktop.ActionError, fake.find_app, "Nothing like it")

    def test_opens_nothing_after_a_stop(self):
        """Looking for new apps can take long on Windows."""
        fake = desktop.Desktop.__new__(desktop.Desktop)
        fake._apps, fake.cancel, fake._expected = {"Notes": "/Notes.app"}, threading.Event(), None
        with (mock.patch.object(win, "installed_apps", lambda: time.sleep(1) or {"Spotify": "/Spotify.app"}),
              mock.patch.object(win, "open_app") as opened):
            threading.Timer(0.2, fake.cancel.set).start()
            began = time.monotonic()
            self.assertRaises(desktop.Stopped, fake.open_app, "Spotify")
            self.assertLess(time.monotonic() - began, 0.6)
            opened.assert_not_called()


    def test_a_touch_of_the_mouse_right_before_a_click(self):
        """It clicked where the person had just moved the pointer to."""
        place, pressed = [100, 100], []
        hand = threading.Event()

        def through_panel():  # the last thing before pressing
            place[0] += 90 if hand.is_set() else 0
            return contextlib.nullcontext()

        fake = desktop.Desktop.__new__(desktop.Desktop)
        fake.cancel, fake._expected, fake.speed = threading.Event(), None, "fast"
        with (mock.patch.object(win, "cursor", lambda: tuple(place)), mock.patch.object(win, "set_cursor", lambda *at: place.__setitem__(slice(2), at)),
              mock.patch.object(win, "button", lambda name, down: pressed.append((name, down))), mock.patch.object(win, "key_is_down", lambda _key: False),
              mock.patch.object(fake, "_to_screen", tuple, create=True), mock.patch.object(fake, "_through_panel", through_panel, create=True),
              mock.patch.object(desktop, "USER_IDLE_SECONDS", 0.1)):
            fake.act("left_click", {"coordinate": (300, 200)})
            self.assertEqual(pressed, [("left", True), ("left", False)])
            hand.set()
            for action, args in (("left_click", {"coordinate": (400, 200)}),
                                 ("left_click_drag", {"start_coordinate": (400, 200), "coordinate": (500, 200)})):
                self.assertRaises(desktop.UserTookOver, fake.act, action, args)
            self.assertEqual(len(pressed), 2)
            hand.clear()
            fake.act("left_click", {"coordinate": (300, 200)})  # and then it goes on
            self.assertEqual(len(pressed), 4)


class ProtectionTest(unittest.TestCase):
    def test_terminals_always_ask(self):
        fake = desktop.Desktop.__new__(desktop.Desktop)
        with mock.patch.object(desktop.Desktop, "_target_window", lambda self: 1):
            for app, risky in (("com.apple.terminal", True), ("com.googlecode.iterm2", True), ("com.apple.textedit", False)):
                with mock.patch.object(win, "process_name", lambda _hwnd: app):
                    self.assertEqual(fake.is_risky_input(), risky, app)

    def test_the_ai_knows_it_is_a_mac(self):
        self.assertNotIn("Windows PC", SYSTEM)
        self.assertNotIn("the PC", SYSTEM)
        self.assertIn("user's Mac", SYSTEM)


class AppsTest(unittest.TestCase):
    def test_finds_apps(self):
        apps = win.installed_apps()
        for name in ("Finder", "Safari", "Terminal", "System Settings"):
            self.assertTrue(Path(apps[name]).is_dir(), name)


class ScreenTest(unittest.TestCase):
    @unittest.skipUnless(win.monitors(), "the display is off")
    def test_displays(self):
        first, *_ = win.monitors()
        self.assertTrue(first.primary)
        self.assertEqual((first.left, first.top), (0, 0))
        corner = qt.primaryScreen().geometry()
        self.assertEqual((first.width, first.height), (corner.width(), corner.height()))  # the same units as Qt's

    def test_the_window_does_not_wait_for_a_slow_screen(self):
        """macOS can take seconds to answer. The window, with its Stop, answered to nothing meanwhile."""
        asked = []

        class Never:
            def __getattr__(self, name):
                return lambda *_a: asked.append(name)

        with (mock.patch.object(win, "allowed", lambda _what: True), mock.patch.object(mac_screen.Kit, "SCShareableContent", Never()),
              mock.patch.object(mac_screen, "_known", (-100.0, {})), mock.patch.object(mac_screen, "_break_until", 0.0)):
            began = time.monotonic()
            for _ in range(5):
                self.assertEqual(mac_screen.grab(0, 0, 40, 20, 2.0).shape, (20, 40, 3))
            self.assertLess(time.monotonic() - began, 1.0)
            self.assertEqual(len(asked), 1)

    def test_glass_without_permission(self):
        with mock.patch.object(win, "allowed", lambda _what: False):
            self.assertEqual(mac_screen.grab(10, 10, 200, 100, 2.0).shape, (100, 200, 3))
            with self.assertRaisesRegex(OSError, "turn on Jarvis"):
                mac_screen.picture((0, 0, 10, 10))

    def test_a_display_that_is_only_just_waking(self):
        """It is missing from the list for a moment, which once ended in KeyError: 1."""
        box, awake = (0.0, 0.0, 40.0, 30.0), mock.Mock(**{"pointPixelScale.return_value": 2.0})
        display = mac_screen.Quartz.CGMainDisplayID()
        with mock.patch.object(mac_screen, "WAKING", (0, 0, 0)), mock.patch.object(win, "allowed", lambda _what: True):
            with mock.patch.object(mac_screen, "_filters", side_effect=[{}, {}, {display: awake}]):
                self.assertIs(mac_screen._plan(box, 0, patient=True)[0], awake)
            with mock.patch.object(mac_screen, "_filters", return_value={}) as asked:
                with self.assertRaisesRegex(OSError, "asleep"):
                    mac_screen.picture((0, 0, 40, 30))
                self.assertEqual(asked.call_count, 4)
                self.assertIsNone(mac_screen.glance((0, 0, 40, 30)))
                self.assertEqual(mac_screen.grab(0, 0, 40, 30, 1.0).shape, (30, 40, 3))  # plain glass


class DisplayOffTest(unittest.TestCase):
    def test_he_can_still_answer(self):
        one = desktop.Desktop.__new__(desktop.Desktop)
        one.display_index, one._window_at_shot = 0, 0
        one._target_window = lambda: 0
        with mock.patch.object(win, "monitors", lambda: []):
            self.assertTrue(one.first_look().startswith("/9j/"))
            self.assertIn("off or locked", one.describe())
            with self.assertRaisesRegex(desktop.ActionError, "No display"):
                one.screenshot()
        with mock.patch.object(win, "monitors", lambda: [win.Monitor(0, 0, 100, 80, True)]), \
                mock.patch.object(one, "_grab", side_effect=desktop.ActionError("no permission")):
            with self.assertRaisesRegex(desktop.ActionError, "no permission"):  # any other problem is told
                one.first_look()


class SettleTest(unittest.TestCase):
    """After an action he goes on as soon as the screen is still."""

    def settle(self, pictures, before=0):
        """`pictures`: what a glance shows at which second. Returns how long he waited."""
        clock = [0.0]
        one = desktop.Desktop.__new__(desktop.Desktop)
        one.speed = next(iter(desktop.SETTLE_SECONDS))
        one._before = None if before is None else np.full((9, 9, 3), before, np.uint8)
        one.sleep = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        one._glance = lambda: None if pictures is None else np.full((9, 9, 3), pictures(clock[0]), np.uint8)
        with mock.patch.object(desktop.time, "monotonic", lambda: clock[0]):
            one.settle()
        return clock[0], desktop.SETTLE_SECONDS[one.speed]

    def test_leaves_early_once_it_has_reacted(self):
        waited, usual = self.settle(lambda _now: 200)
        self.assertLess(waited, usual * 0.6)
        self.assertGreaterEqual(waited, desktop.STILL_SECONDS)

    def test_a_button_that_lights_up_is_not_yet_the_answer(self):
        waited, _usual = self.settle(lambda now: 90 if now < 0.3 else 200)  # the page comes after it
        self.assertGreaterEqual(waited, 0.3 + desktop.STILL_SECONDS)

    def test_gives_an_app_that_does_nothing_the_usual_time(self):
        waited, usual = self.settle(lambda _now: 0)
        self.assertAlmostEqual(waited, usual, delta=0.09)

    def test_waits_for_something_that_moves_but_not_for_ever(self):
        waited, usual = self.settle(lambda now: int(now * 1000) % 250)
        self.assertAlmostEqual(waited, max(usual, desktop.MOVING_SECONDS), delta=0.09)

    def test_without_a_glance_it_is_the_usual_time(self):
        for before in (None, 0):
            waited, usual = self.settle(None, before)
            self.assertAlmostEqual(waited, usual, delta=0.01)

    def test_a_blinking_cursor_is_not_a_change(self):
        a = np.zeros((200, 320, 3), np.uint8)
        b = a.copy()
        b[50:58, 40:42] = 255
        self.assertFalse(desktop.changed(a, b))
        b[50:90, 40:140] = 255
        self.assertTrue(desktop.changed(a, b))


class ResamplerTest(unittest.TestCase):
    def test_other_rates_become_16_khz(self):
        for rate in (16_000, 24_000, 44_100, 48_000):
            with self.subTest(rate=rate):
                at = np.arange(rate * 2) / rate
                sound = (np.sin(at * 440 * np.pi * 2) + np.sin(at * 11_000 * np.pi * 2) * (rate > 24_000)).astype(np.float32)
                resample = mac_microphone._Resampler(rate)
                out = np.concatenate([resample(piece) for piece in np.array_split(sound, 37)])
                self.assertAlmostEqual(out.size, 32_000, delta=120)
                strength = np.abs(np.fft.rfft(out[2000:18_000])) / 8000
                self.assertAlmostEqual(strength[440], 1, delta=0.03)  # 1 Hz for each step
                strength[430:450] = 0
                self.assertLess(strength.max(), 0.02)  # what is too high is gone, not folded down


class SoundTest(unittest.TestCase):
    """Up to the point where it would be heard."""

    def test_volume(self):
        for before, by, after in (("50", 12, 62), ("5", -12, 0), ("95", 12, 100), ("missing value", 12, None)):
            asked = []
            with mock.patch.object(win, "_tell_mac", lambda script: asked.append(script) or before):
                self.assertEqual(win.change_volume(by), after)
            self.assertEqual(len(asked), 1 if after is None else 2)
            self.assertIn(f"volume {after}" if after is not None else "get volume", asked[-1])

    def test_media_keys(self):
        with mock.patch.object(win.Quartz, "CGEventPost") as post:
            for name in ("play", "next", "previous"):
                win.media_key(name)
        self.assertEqual(post.call_count, 6)
        self.assertTrue(all(call.args[1] is not None for call in post.call_args_list))

    def test_battery(self):
        for said, expected in (("Now drawing from 'AC Power'\n -InternalBattery-0 (id=1)\t90%; charging;", (90, True)),
                               ("Now drawing from 'Battery Power'\n -InternalBattery-0\t7%; discharging;", (7, False)),
                               ("Now drawing from 'AC Power'\n", (None, True))):
            with mock.patch.object(win.subprocess, "run", return_value=mock.Mock(stdout=said)):
                self.assertEqual(win.battery(), expected)


class HowItIsDoingTest(unittest.TestCase):
    """The Mac's real answers, each compared with another way to find out. Nothing is pressed or locked: .github/borrowed_mac.py does that."""

    def sysctl(self, name):
        return subprocess.run(["/usr/sbin/sysctl", "-n", name], capture_output=True, text=True, check=True).stdout

    def test_processor(self):
        self.assertTrue(0 <= win.processor_load() <= 100)
        for idle, load in (("0.0", 100), ("100.0", 0), ("92.31", 7.69)):
            said = f"CPU usage: 9.9% user, 9.9% sys, 80.2% idle\nCPU usage: 3.84% user, 3.84% sys, {idle}% idle\n"
            with mock.patch.object(win, "_ask", return_value=said):  # the first is about the time since the start
                self.assertAlmostEqual(win.processor_load(), load)
        with mock.patch.object(win, "_ask", return_value=""):
            self.assertRaises(OSError, win.processor_load)

    def test_memory(self):
        used, total = win.memory()
        self.assertEqual(total, int(self.sysctl("hw.memsize")))
        self.assertTrue(0 < used < 100, used)

    def test_running_for(self):
        """It counts the time the Mac slept too."""
        started = int(self.sysctl("kern.boottime").split("sec = ")[1].split(",")[0])
        self.assertAlmostEqual(win.running_for(), time.time() - started, delta=60)

    def test_online(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as way:
            try:
                way.connect(("192.0.2.1", 9))  # only looks for the way, and sends nothing
                there = True
            except OSError:
                there = False
        self.assertEqual(win.online(), there)
        for said, expected in (("   route to: default\n    gateway: 192.168.1.1\n  interface: en0\n", True),
                               ("   route to: default\n  interface: utun4\n      flags: <UP,DONE,CLONING,STATIC>\n", True),  # through a VPN
                               ("", False)):  # "route: writing to routing socket: not in table" is an error
            with mock.patch.object(win, "_ask", return_value=said):
                self.assertEqual(win.online(), expected)

    def test_heaviest(self):
        found = win.heaviest(5)
        self.assertEqual(len(found), 5)
        self.assertEqual(found, sorted(found, key=lambda entry: -entry[1]))
        self.assertTrue(all(name and "/" not in name and 0 < size <= win.memory()[1] for name, size in found), found)
        said = "  2048 /Applications/Some App.app/Contents/MacOS/Some App\n  1024 /sbin/launchd\n" \
               " 4096 /Applications/Some App.app/Contents/Frameworks/Some App Helper.app/Contents/MacOS/Some App Helper\n"
        with mock.patch.object(win, "_ask", return_value=said):
            self.assertEqual(win.heaviest(), [("Some App", 6144 * 1024), ("launchd", 1024 * 1024)])

    def test_heaviest_knows_whole_names(self):
        """`ps` can cut off what doesn't fit in a line of 80 letters."""
        everything = dict(win.heaviest(10_000))
        paths = subprocess.run(["/bin/ps", "-axwwo", "comm="], capture_output=True, text=True).stdout.splitlines()
        whole = {part for path in paths for part in (path.strip().rpartition("/")[2], *re.findall(r"/([^/]+)\.app/", path))}
        self.assertLess(len(set(everything) - whole), 5, sorted(set(everything) - whole))  # some may have ended in between

    def test_lock_and_touch_can_be_asked(self):
        self.assertIs(win.locked(), False)
        self.assertIsInstance(win.touched(), int)
        for about, locked in ((None, False), ({}, False), ({"CGSSessionScreenIsLocked": 1}, True)):
            with mock.patch.object(win.Quartz, "CGSessionCopyCurrentDictionary", lambda: about):
                self.assertIs(win.locked(), locked)


class PowerTest(unittest.TestCase):
    def test_rests_only_on_battery_with_every_screen_off(self):
        for left, asleep, resting in ((-2.0, (True,), False), (3600.0, (False,), False), (3600.0, (True, False), False),
                                      (3600.0, (True, True), True), (-1.0, (True,), True)):  # -1: not known yet
            with mock.patch.object(win, "_power") as power, mock.patch.object(win, "Quartz") as quartz:
                power.IOPSGetTimeRemainingEstimate.return_value = left
                quartz.CGGetOnlineDisplayList.return_value = 0, tuple(range(len(asleep))), len(asleep)
                quartz.CGDisplayIsAsleep.side_effect = lambda display: asleep[display]
                self.assertEqual(win.saving_power(), resting, (left, asleep))

    def test_microphone_ends_the_phrase_rests_and_comes_back(self):
        microphone, resting = mac_microphone.Microphone(), [False]
        sound = np.ones(mac_microphone.FRAME, np.float32)

        def read(_live):
            yield sound
            resting[0] = True

        with mock.patch.object(win, "saving_power", lambda: resting[0]), mock.patch.object(microphone, "_read", read), \
                mock.patch.object(microphone, "_wait_for_permission"), mock.patch.object(mac_microphone, "_let_the_mac_sleep"), \
                mock.patch.object(mac_microphone.time, "sleep", lambda _s: resting.__setitem__(0, False)):
            frames, got = microphone.frames(lambda: True), []
            while sum(frame.any() for frame in got) < 2:
                got.append(next(frames))
        silent = len(got) - 2
        self.assertGreater(silent * mac_microphone.FRAME / mac_microphone.RATE, 10)  # his name is needed again
        self.assertTrue(got[0].any() and got[-1].any())


class MicrophoneTest(unittest.TestCase):
    """The real Microphone with a pretend audio engine."""

    def hear(self, works, seconds=0.0, frames=3):
        """`works` says whether the sound comes, by whether Apple's voice processing is on. Gives back how each try was."""
        tries = []

        class Buffer:
            def frameLength(self): return 1024
            def floatChannelData(self): return [self]
            def as_buffer(self, count): return np.zeros(count, np.float32).tobytes()

        class Node:
            processed, tap = False, None
            def outputFormatForBus_(self, _bus): return mock.Mock(sampleRate=lambda: 48000.0, channelCount=lambda: 1)
            def installTapOnBus_bufferSize_format_block_(self, _bus, _size, _format, tap): self.tap = tap
            def removeTapOnBus_(self, _bus): pass

        class Engine:
            def __init__(self): self.node = Node()
            alloc = classmethod(lambda cls: cls)
            init = classmethod(lambda cls: cls())
            def inputNode(self): return self.node
            def prepare(self): pass
            def stop(self): pass
            def startAndReturnError_(self, _none):
                tries.append(self.node.processed)
                how = works(self.node.processed)
                for _ in range(8 if how == "sound" else 0):
                    self.node.tap(Buffer(), None)
                return how != "fails", None

        def process(node):
            node.processed = True
            return True

        av = mock.Mock(AVAudioEngine=Engine)
        av.AVCaptureDevice.authorizationStatusForMediaType_ = lambda _kind: 3
        microphone, got = mac_microphone.Microphone(), 0
        with (mock.patch.object(mac_microphone, "AV", av), mock.patch.object(mac_microphone, "NSNotificationCenter"),
              mock.patch.object(mac_microphone, "_let_the_mac_sleep"), mock.patch.object(microphone, "_process_voice", process),
              mock.patch.object(win, "saving_power", lambda: False), mock.patch.object(mac_microphone, "NOTHING_SECONDS", 0.2)):
            while got < frames:
                try:
                    for _frame in microphone.frames(lambda: True):
                        got += 1
                        if got >= frames:
                            break
                except OSError:
                    self.assertLess(len(tries), 6)
        return tries, microphone.removes_echo

    def test_with_voice_processing_if_it_works(self):
        self.assertEqual(self.hear(lambda _processed: "sound"), ([True], True))

    def test_without_it_if_it_never_starts_or_stays_silent(self):
        """Some microphones only work without it. He tried the same way forever, and heard nothing."""
        for trouble in ("fails", "silent"):
            self.assertEqual(self.hear(lambda processed: trouble if processed else "sound"), ([True, True, False], False), trouble)


class LookingUp(unittest.TestCase):
    def test_threads_can_use_macos_functions_for_the_first_time_together(self):
        code = """
import sys, threading
from jarvis import mac_screen, win
import Quartz
sys.setswitchinterval(1e-6)
names = ["CGGetActiveDisplayList", "CGDisplayBounds", "CGDisplayIsMain", "CGEventCreate", "CGEventGetLocation", "CGImageGetWidth",
         "CGImageGetHeight", "CGContextFillRect", "CGPathCreateMutable", "CGRectInset", "CGColorCreate", "CGMainDisplayID"]
failed, start = [], threading.Barrier(12)
def look():
    start.wait()
    for name in names:
        try:
            getattr(Quartz, name)
        except BaseException as err:
            failed.append(repr(err))
threads = [threading.Thread(target=look) for _ in range(12)]
[t.start() for t in threads]; [t.join() for t in threads]
print(failed)
"""
        for _ in range(3):
            done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60)
            self.assertEqual(done.stdout.strip(), "[]", done.stderr)


if __name__ == "__main__":
    unittest.main()
