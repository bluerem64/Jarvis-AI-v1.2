"""What only the Windows version does: a quick look at the screen, full-screen apps and the volume. The volume isn't changed."""

import ctypes
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis.here import MAC

if MAC:
    raise unittest.SkipTest("for Windows")

import winreg

import numpy as np

from jarvis import desktop, win

win.make_dpi_aware()
CAPTION, POPUP = 0x00CF0000, 0x80000000  # a window with a title, and one without anything


class FolderTest(unittest.TestCase):
    def test_finds_them_where_windows_has_them(self):
        """OneDrive moves the desktop, documents and pictures into its own folder. The registry says where to."""
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            for name, entry in (("Desktop", "Desktop"), ("Documents", "Personal"), ("Pictures", "My Pictures"),
                                ("Downloads", "{374DE290-123F-4565-9164-39C4925E467B}")):
                try:
                    wanted = os.path.expandvars(winreg.QueryValueEx(key, entry)[0])
                except OSError:  # never moved
                    wanted = Path.home() / name
                with self.subTest(name):
                    self.assertEqual(win.folder(name), Path(wanted))

    def test_a_picture_of_the_screen_goes_there(self):
        with tempfile.TemporaryDirectory() as place, mock.patch.object(win, "folder", lambda name: Path(place) / name):
            name = desktop.Desktop().save_picture()
            self.assertTrue((Path(place) / "Pictures" / f"{name}.png").is_file())

    def test_opens_the_right_one(self):
        with tempfile.TemporaryDirectory() as place, mock.patch.object(win, "folder", lambda _name: Path(place)), \
                mock.patch.object(os, "startfile") as opened:
            desktop.Desktop().open_folder("Documents")
            opened.assert_called_once_with(Path(place))


class GlanceTest(unittest.TestCase):
    def test_every_display_can_be_looked_at_quickly(self):
        for d in win.monitors():
            small = win.glance((d.left, d.top, d.left + d.width, d.top + d.height))
            self.assertEqual(small.shape, (round(win.GLANCE * d.height / d.width), win.GLANCE, 3))
            self.assertEqual(small.dtype, np.uint8)
            self.assertEqual(win.glance((d.left, d.top, d.left + 600, d.top + 300), 200).shape, (100, 200, 3))


class SettleTest(unittest.TestCase):
    """After an action he goes on as soon as the screen is still."""

    def settle(self, pictures, before=0, one=None):
        """`pictures`: what a glance shows at which second. Returns how long he waited."""
        clock = [0.0]
        one = one or desktop.Desktop.__new__(desktop.Desktop)
        one.speed = next(iter(desktop.SETTLE_SECONDS))
        one._before = None if before is None else np.full((9, 9, 3), before, np.uint8)
        one.sleep = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        one._glance = lambda: None if pictures is None else np.full((9, 9, 3), pictures(clock[0]), np.uint8)
        with mock.patch.object(desktop.time, "monotonic", lambda: clock[0]):
            one.settle()
        return clock[0], desktop.SETTLE_SECONDS[one.speed]

    def test_leaves_early_once_it_has_reacted(self):
        waited, usual = self.settle(lambda _now: 200)
        self.assertLess(waited, usual * 0.65)
        self.assertGreaterEqual(waited, desktop.STILL_SECONDS)

    def test_a_button_that_lights_up_is_not_yet_the_answer(self):
        waited, _usual = self.settle(lambda now: 90 if now < 0.3 else 200)  # the page comes after it
        self.assertGreaterEqual(waited, 0.3 + desktop.STILL_SECONDS)

    def test_gives_an_app_that_does_nothing_the_usual_time(self):
        waited, usual = self.settle(lambda _now: 0)
        self.assertAlmostEqual(waited, usual, delta=0.09)

    def test_does_not_wait_for_a_video_every_time(self):
        def video(now):
            return int(now * 1000) % 250

        one = desktop.Desktop.__new__(desktop.Desktop)
        waited, usual = self.settle(video, one=one)
        self.assertAlmostEqual(waited, desktop.MOVING_SECONDS, delta=0.09)
        waited, _usual = self.settle(video, one=one)  # by now he knows that it doesn't stop
        self.assertAlmostEqual(waited, usual, delta=0.09)
        self.settle(lambda _now: 200, one=one)
        waited, _usual = self.settle(lambda now: int(now * 1000) % 250 if now < 0.7 else 0, one=one)  # a page that slides in
        self.assertGreater(waited, 0.7)

    def test_without_a_glance_it_is_the_usual_time(self):
        for before in (None, 0):
            waited, usual = self.settle(None, before)
            self.assertAlmostEqual(waited, usual, delta=0.01)

    def test_a_blinking_cursor_is_not_a_change(self):
        a = np.zeros((180, 320, 3), np.uint8)
        b = a.copy()
        b[50:58, 40:42] = 255
        self.assertFalse(desktop.changed(a, b))
        b[50:70, 40:90] = 255  # but a menu is
        self.assertTrue(desktop.changed(a, b))


class FullScreenTest(unittest.TestCase):
    def look(self, rect, style=POPUP, zoomed=False, kind="Game", own=False, at=(0, 0)):
        def put(pointer, box):
            pointer._obj.left, pointer._obj.top, pointer._obj.right, pointer._obj.bottom = box
            return 1

        def about(_monitor, info):
            r = info._obj.rcMonitor
            r.left, r.top, r.right, r.bottom = 0, 0, 1920, 1080
            return 1

        user32 = mock.Mock(GetWindowRect=lambda _hwnd, pointer: put(pointer, rect), GetMonitorInfoW=about, IsZoomed=lambda _hwnd: zoomed,
                           GetWindowLongPtrW=lambda *_: style)
        with (mock.patch.object(win, "user32", user32), mock.patch.object(win, "foreground", lambda: 5),
              mock.patch.object(win, "is_own_window", lambda _hwnd: own), mock.patch.object(win, "window_class", lambda _hwnd: kind)):
            return win.full_screen(at)

    def test_tells_a_game_from_other_windows(self):
        everything = 0, 0, 1920, 1080
        self.assertTrue(self.look(everything))
        self.assertTrue(self.look(everything, zoomed=True))  # some browsers' videos
        self.assertFalse(self.look((0, 0, 1920, 1040)))
        self.assertFalse(self.look((-8, -8, 1928, 1088), CAPTION, zoomed=True))  # maximized, over a taskbar that hides
        self.assertFalse(self.look(everything, kind="WorkerW"))  # the desktop itself
        self.assertFalse(self.look(everything, own=True))
        self.assertFalse(self.look(everything, at=(-1920, 0)))  # the pet is on another display


class VolumeTest(unittest.TestCase):
    def test_the_speakers_can_be_asked(self):
        def read(speakers):
            now = ctypes.c_float(-1)
            win.call(speakers, 9, ctypes.pointer(now))
            return round(now.value * 100)

        try:
            self.assertIn(win._loudspeaker(read), range(101))
        except OSError:
            self.skipTest("no speakers here")

    def test_goes_by_the_keys_when_there_is_no_other_way(self):
        with mock.patch.object(win, "_loudspeaker", side_effect=OSError), mock.patch.object(win, "press") as pressed:
            win.set_volume(30)
            self.assertEqual([c.args[0] for c in pressed.call_args_list], [[0xAE]] * 50 + [[0xAF]] * 15)
            pressed.reset_mock()
            self.assertIsNone(win.change_volume(-10))
            self.assertEqual([c.args[0] for c in pressed.call_args_list], [[0xAE]] * 5)
            pressed.reset_mock()
            win.silence(True)
            self.assertEqual(pressed.call_args.args[0], [0xAD])


if __name__ == "__main__":
    unittest.main()
