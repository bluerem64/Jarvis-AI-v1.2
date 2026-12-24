"""The pet, its conversation and how the app moves between them. Nothing is shown and no sound is made."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

from jarvis import app as app_module
from jarvis import briefing, config, glass, look, notes, overlay, panel, pet, sheet, win
from jarvis.brain import Confirmation
from jarvis.config import Settings
from jarvis.here import MAC
from jarvis.pet import FINISHES
from jarvis.watch import News, Watch

QT = QApplication.instance() or QApplication([])
FOLDER = Path(tempfile.mkdtemp())
config.DATA, config.SETTINGS_FILE = FOLDER, FOLDER / "settings.json"
glass.grab = lambda x, y, w, h, ratio: np.full((h, w, 3), 90, np.uint8)
for part in (overlay, panel, pet, sheet):
    part.animations_on = lambda: True  # whatever this computer is set to. Without them is a test of its own
CORNERS = {"lower right": [1, 1], "lower left": [0, 1], "upper right": [1, 0], "upper left": [0, 0]}


def turn():
    QT.processEvents()
    time.sleep(0.002)


def spin(seconds=0.05):
    """For so long. On a computer that has much to do, a single turn can take all of that, so he also gets enough of them."""
    end, turns = time.monotonic() + seconds, max(5, round(seconds / 0.04))
    while time.monotonic() < end or turns > 0:
        turn()
        turns -= 1


def until(condition, seconds=4.0):
    """For what comes after a while, which is longer on a computer that has much to do."""
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        turn()


def mouse(widget, kind, at: QPoint, button=Qt.MouseButton.LeftButton):
    kinds = {"press": QEvent.Type.MouseButtonPress, "move": QEvent.Type.MouseMove, "release": QEvent.Type.MouseButtonRelease,
             "double": QEvent.Type.MouseButtonDblClick}
    held = Qt.MouseButton.NoButton if kind == "release" else button
    QApplication.sendEvent(widget, QMouseEvent(kinds[kind], QPointF(at - widget.pos()), QPointF(at), button, held,
                                               Qt.KeyboardModifier.NoModifier))


def drag(widget, start: QPoint, end: QPoint):
    mouse(widget, "press", start)
    for i in range(1, 6):
        mouse(widget, "move", start + (end - start) * i / 5)
    mouse(widget, "release", end)


class PetTest(unittest.TestCase):
    def setUp(self):
        self.pet = pet.Pet()
        self.addCleanup(self.pet.hide)
        self.area = QGuiApplication.primaryScreen().availableGeometry()

    def test_every_finish_in_every_mood(self):
        moods = [pet.Mood(), pet.Mood(open=0, asleep=1), pet.Mood(joy=1, wave=1), pet.Mood(listening=1), pet.Mood(speaking=1),
                 pet.Mood(working=1), pet.Mood(asking=1), pet.Mood(raised=1, tilt=20)]
        for finish in pet.FINISHES:
            pictures = [pet.picture(finish, mood, 0.5, 1.0, level=0.5) for mood in moods]
            self.assertEqual(len({bytes(p.constBits()) for p in pictures}), len(moods), finish)
            self.assertEqual(pictures[0].pixelColor(1, 1).alpha(), 0)

    def test_every_outfit(self):
        for finish, about in pet.FINISHES.items():
            for mood in (pet.Mood(), pet.Mood(open=0, asleep=1), pet.Mood(joy=1, wave=1), pet.Mood(listening=1)):
                held = [pet.picture(finish, mood, 0.5, 1.0, outfit=outfit) for outfit in pet.OUTFITS]  # their bits go with them
                pictures = {bytes(picture.constBits()) for picture in held}
                self.assertEqual(len(pictures), 1 if about.kind in ("droid", "core") else len(pet.OUTFITS), finish)

    def test_stays_on_the_screen(self):
        for name, (across, down) in CORNERS.items():
            self.pet.go_to(["", across, down])
            self.assertTrue(self.area.contains(self.pet.solid()), name)
        self.pet.go_to(["a display that is gone", 0.5, 0.5])
        self.assertLess((self.pet.geometry().center() - self.area.center()).manhattanLength(), 4)
        place = self.pet.place()
        self.pet.go_to([])
        self.pet.go_to(place)
        self.assertLess((self.pet.geometry().center() - self.area.center()).manhattanLength(), 4)

    def test_the_right_edge_is_not_the_next_display(self):
        area = self.area
        seen = []
        with mock.patch.object(self.pet, "_inside", side_effect=lambda corner: seen.append(corner) or corner):
            self.pet.go_to(["", 1, 1])
        self.assertTrue(area.contains(seen[0] + self.pet.rect().center()))

    def test_two_displays_of_the_same_model(self):
        def display(x):
            return mock.Mock(**{"name.return_value": "U2720Q", "geometry.return_value": QRect(x, 0, 100, 100)})

        left, right = display(0), display(100)
        with mock.patch.object(pet.QGuiApplication, "screens", lambda: [left, right]), \
                mock.patch.object(pet.QGuiApplication, "primaryScreen", lambda: left):
            self.assertIs(pet.screen_of(pet.screen_id(right)), right)
            self.assertIs(pet.screen_of("U2720Q @ 900,0"), left)
            self.assertIs(pet.screen_of("gone @ 0,0"), left)

    def test_click_and_drag(self):
        clicked, dropped = mock.Mock(), mock.Mock()
        self.pet.clicked.connect(clicked)
        self.pet.dropped.connect(dropped)
        self.pet.go_to(["", 0.5, 0.5])
        at = self.pet.geometry().center()
        mouse(self.pet, "press", at)
        mouse(self.pet, "move", at + QPoint(2, 1))  # an unsteady hand
        mouse(self.pet, "release", at + QPoint(2, 1))
        self.assertEqual((clicked.call_count, dropped.call_count), (1, 0))
        before = self.pet.pos()
        drag(self.pet, at, at + QPoint(-90, 40))
        self.assertEqual(self.pet.pos(), before + QPoint(-90, 40))
        self.assertEqual((clicked.call_count, dropped.call_count), (1, 1))
        drag(self.pet, self.pet.geometry().center(), QPoint(-3000, -3000))
        self.assertTrue(self.area.contains(self.pet.solid()))

    def test_likes_to_be_stroked(self):
        self.pet.appear()
        at = self.pet.solid().center()
        for i in range(4):  # just passing
            mouse(self.pet, "move", at + QPoint(i * 9, 0), Qt.MouseButton.NoButton)
        self.assertLess(self.pet._joy_until, time.monotonic())
        for i in range(5):
            for step in range(3):
                mouse(self.pet, "move", at + QPoint((step if i % 2 else 2 - step) * 9, 0), Qt.MouseButton.NoButton)
        self.assertGreater(self.pet._joy_until, time.monotonic())

    def test_yawns_before_it_falls_asleep(self):
        self.pet.appear()
        self.pet.set_state("waiting")
        now = time.monotonic()
        self.pet._joy_until = self.pet._wave_until = 0.0
        self.pet._s["open"].jump(1.0)
        for idle, yawning in ((3, False), (pet.SLEEPY - pet.YAWN / 2, True), (pet.SLEEPY + 1, False)):
            self.pet._awake_at = now - idle
            mood = self.pet.mood(now)
            self.assertEqual((mood.yawn > 0.9, mood.open < 0.1), (yawning, yawning), idle)
        self.pet._awake_at = now - pet.SLEEPY + pet.YAWN / 2
        self.pet.state = "busy"
        self.assertEqual(self.pet.mood(now).yawn, 0)

    def test_sleeps_and_wakes(self):
        self.pet.go_to([])
        with mock.patch.object(pet.QCursor, "pos", return_value=QPoint(-9999, -9999)):
            self.pet.appear()
            self.pet.set_state("listening")
            spin(0.6)
            self.assertFalse(self.pet.asleep)
            self.assertGreater(self.pet.mood(time.monotonic()).open, 0.8)
            self.pet.set_state("waiting")
            self.pet.sleep()
            spin(1.6)
            until(lambda: self.pet._clock.interval() >= 100)
            self.assertTrue(self.pet.asleep)
            self.assertLess(self.pet.mood(time.monotonic()).open, 0.1)
            self.assertGreaterEqual(self.pet._clock.interval(), 100)  # it costs next to nothing now
            self.pet.wake(hello=True)
            self.assertFalse(self.pet.asleep)
            self.assertLess(self.pet._clock.interval(), 50)
        self.pet.hide()
        self.assertFalse(self.pet._clock.isActive())

    def test_watches_without_falling_asleep(self):
        with mock.patch.object(pet, "SLEEPY", 0.05), mock.patch.object(pet, "animations_on", lambda: True):
            for finish in ("cream", "core", "midnight"):
                with self.subTest(finish):
                    one = pet.Pet(finish, "medium")
                    self.addCleanup(one.hide)
                    one.watch((0.8, -0.3))
                    one.appear()
                    until(lambda: one.mood(1.0).vigil > 0.99)
                    until(lambda: one._clock.interval() > 200)
                    mood = one.mood(1.0)
                    self.assertEqual((mood.asleep, mood.watching), (0, 1))
                    self.assertGreater(one._clock.interval(), 200)  # it takes next to no power
                    one.watch(None)
                    until(lambda: one.mood(1.0).asleep > 0.98)
                    self.assertGreater(one.mood(1.0).asleep, 0.98)
                    self.assertEqual(one.mood(1.0).watching, 0)
                    one.hide()

    def test_the_core_suits_the_page(self):
        """Drawn with ink on a bright page and with light on a dark one. In between it stays as it is."""
        core, page = pet.Pet("core"), [240]
        self.addCleanup(core.hide)
        with mock.patch.object(glass, "grab", side_effect=lambda x, y, w, h, ratio: np.full((h, w, 3), page[0], np.uint8)):
            core.appear()
            for value, bright in ((240, True), (170, True), (30, False), (170, False), (240, True)):  # 170 is 40 % of the light
                page[0] = value
                core._looking = False
                core.look_behind()
                end = time.monotonic() + 2
                while core._looking and time.monotonic() < end:
                    spin(0.01)
                self.assertEqual(core._page_bright, bright, value)
        with mock.patch.object(glass, "grab", side_effect=OSError):  # the screen is off
            core.look_behind()
            spin(0.2)
        self.assertEqual((core._looking, core._page_bright), (False, True))
        with mock.patch.object(glass, "grab", side_effect=OSError) as grab:  # asleep, he looks less often
            core.sleep()
            spin(0.1)
            self.assertTrue(core.asleep)
            core.look_behind(again=True)
            grab.assert_not_called()
            core._looked_at -= pet.ASLEEP_LOOK
            core.look_behind(again=True)
            spin(0.2)
            grab.assert_called_once()
        with mock.patch.object(glass, "grab") as grab:  # the others look the same everywhere
            self.pet.appear()
            self.pet.look_behind()
            grab.assert_not_called()

    def test_the_core_rests_when_it_sleeps(self):
        core = pet.Pet("core")
        self.addCleanup(core.hide)
        with mock.patch.object(pet.QCursor, "pos", return_value=QPoint(-9999, -9999)):
            core.appear()
            self.assertLess(core.mood(time.monotonic()).born, 0.5)  # it lights up
            core.set_state("busy")
            before = core.mood(time.monotonic())
            spin(0.5)
            after = core.mood(time.monotonic())
            self.assertGreater(after.ran, before.ran)
            self.assertLess(after.turned - before.turned, 30)  # slowly, and without a jump when the work begins
            core.set_state("waiting")
            core.sleep()
            spin(1.6)
            until(lambda: core._clock.interval() >= 200)
            still = core.mood(time.monotonic()).turned
            spin(0.6)
            self.assertAlmostEqual(core.mood(time.monotonic()).turned, still, places=0)
            self.assertEqual(core.mood(time.monotonic()).born, 1.0)
            self.assertGreaterEqual(core._clock.interval(), 200)
            core.wake(hello=True)
            self.assertLess(core.mood(time.monotonic()).pulse, 0.5)
            spin(0.1)
            self.assertGreater(core.mood(time.monotonic()).pulse, 0)

    def test_reduced_motion(self):
        with mock.patch.object(pet, "animations_on", return_value=False):
            still = pet.Pet()
            still.appear()
            still.set_state("listening")
            spin(0.3)
            first = still.mood(1.0)
            self.assertEqual((first.listening, first.lift), (1.0, still.mood(9.0).lift))
            still.hide()


class ConversationTest(unittest.TestCase):
    def start(self, place=(1, 1), **settings):
        self.settings = Settings(shape="pet", **settings)
        self.panel, self.pet = panel.Panel(self.settings), pet.Pet()
        self.area = QGuiApplication.primaryScreen().availableGeometry()
        self.pet.go_to(["", *place])
        self.panel.belong_to(self.pet)
        self.addCleanup(self.pet.hide)
        self.addCleanup(self.panel.hide)

    def shown(self):
        """What is drawn of the conversation, on the screen."""
        corner, rects = self.panel.pos(), []
        if self.panel.bar_open:
            rects.append(self.panel._bar.translated(corner))
        if self.panel._sheet_seen.target:
            rects.append(self.panel._sheet_rect().toRect().translated(corner))
        return rects

    def test_opens_beside_the_pet_in_every_corner(self):
        words = "I looked through all of it. " * 14
        for name, place in CORNERS.items():
            for bar in (False, True):
                with self.subTest(name, bar=bar):
                    self.start(place)
                    self.panel.appear(activate=False)
                    self.panel.open_bar(bar)
                    self.panel.set_heard("What is this?")
                    self.panel.show_notice(words)
                    spin(0.5)
                    rects = self.shown()
                    self.assertEqual(len(rects), 1 + bar)
                    for rect in rects:
                        self.assertTrue(self.area.contains(rect), rect)
                        self.assertFalse(rect.intersects(self.pet.solid()), rect)
                        self.assertLess(min(abs(rect.left() - self.pet.solid().right()), abs(self.pet.solid().left() - rect.right())), 12)
                        self.assertTrue(self.panel.solid(rect.center()))
                    if bar:
                        self.assertFalse(rects[0].intersects(rects[1]))
                    self.assertEqual(self.panel.input.isVisible(), bar)
                    self.assertFalse(self.panel.solid(self.pet.solid().center()))
                    self.panel.hide()

    def test_everything_fits_wherever_he_is(self):
        """In the middle of the screen there is only half of it for the sheet, and Approve has to be on it."""
        long = Confirmation("Send this email?", "A line of the email that goes on for a while. " * 60, False)
        for shape in ("pet", "bar"):
            for down in (0, 0.3, 0.45, 0.49, 0.51, 0.55, 0.7, 1):
                with self.subTest(shape, down=down):
                    self.start((0.5, down))
                    if shape == "bar":
                        self.settings.bar_place = ["", 0.5, down]
                        self.panel.belong_to(None)
                    self.panel.appear(activate=False)
                    self.panel.show_notice("I looked through all of it. " * 60)
                    self.panel.ask(long)
                    spin(0.5)
                    for rect in self.shown():
                        self.assertTrue(self.area.contains(rect), rect)
                    button = self.panel.approve_button
                    self.assertTrue(self.area.contains(button.mapToGlobal(button.rect().bottomRight())))
                    self.panel.hide()

    def test_nothing_jumps_while_it_grows_upward(self):
        self.start()
        self.panel.appear(activate=False)
        self.panel.set_busy(True)
        self.panel.start_reply()
        places = set()
        for i in range(30):
            self.panel.add_reply("Some more words of this reply. ")
            spin(0.01)
            places.add((self.panel.geometry().getRect(), self.panel.sheet.geometry().bottom(), self.panel.sheet.x()))
        self.assertEqual(len(places), 1)

    def test_looks_like_listening_only_while_someone_talks(self):
        """After a request he can be told more for a moment. That must not hide that he is already working on it."""
        self.start()
        self.panel.set_microphone("listening")
        self.assertEqual(self.panel._state, "listening")
        self.panel.set_hearing(True)
        self.panel.set_busy(True)
        self.panel.set_hearing(False)
        self.assertEqual((self.panel._state, self.panel._hint()), ("busy", "Working on it"))
        self.panel.set_hearing(True)
        self.assertEqual((self.panel._state, self.panel._hint()), ("listening", "Listening"))
        self.panel.set_microphone("waiting")
        self.assertEqual(self.panel._state, "busy")

    def test_what_he_is_doing(self):
        self.start()
        self.panel.appear(activate=False)
        self.panel.set_busy(True)
        self.panel.set_status("Thinking")
        self.assertFalse(self.panel._sheet_seen.target)  # his face says it
        self.panel.set_status("Still thinking, 9 s")
        self.assertTrue(self.panel._sheet_seen.target)  # his face can't say how long. Never one of the finished steps below
        for step in ("Opening Notes", "Thinking", "Typing “hi”", "Saving"):
            self.panel.set_status(step)
        self.assertEqual(self.panel.status_more.text(), "Saving")
        self.assertEqual(self.panel.trail_label.text(), "")
        self.panel.open_bar(True)
        self.assertEqual(self.panel.trail_label.text(), "✓  Opening Notes\n✓  Typing “hi”")
        self.assertTrue(self.panel.status_label.isVisible())
        self.panel.set_busy(False)
        self.assertEqual(self.panel.trail_label.text(), "")

    def test_questions_can_be_answered_without_the_bar(self):
        self.start()
        question = Confirmation("Send it?", "To Sam", False)
        self.panel.ask(question)
        self.assertTrue(self.panel.isVisible() and self.panel.approve_button.isVisible() and not self.panel.bar_open)
        self.panel.approve_button.click()
        self.assertTrue(question.approved)

    def test_dragging_the_conversation_takes_the_pet_along(self):
        self.start((0.7, 0.8))
        self.panel.appear(activate=False)
        self.panel.open_bar(True)
        before, at = self.pet.pos(), self.panel.pos() + self.panel._bar.center()
        drag(self.panel, at, at + QPoint(-30, -20))
        self.assertEqual(self.pet.pos(), before + QPoint(-30, -20))

    def test_arrow_keys_bring_back_what_was_typed(self):
        self.start()
        self.panel.appear(activate=True)
        for text in ("one", "two"):
            self.panel.input.setText(text)
            self.panel._submit()

        def press(key):
            QApplication.sendEvent(self.panel.input, QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))
            return self.panel.input.text()

        self.assertEqual([press(Qt.Key.Key_Up), press(Qt.Key.Key_Up), press(Qt.Key.Key_Up), press(Qt.Key.Key_Down), press(Qt.Key.Key_Down)],
                         ["two", "one", "one", "two", ""])
        self.panel.input.setText("half a thought")
        self.assertEqual([press(Qt.Key.Key_Down), press(Qt.Key.Key_Up), press(Qt.Key.Key_Down)], ["half a thought", "two", "half a thought"])

    def test_the_button_sends_what_is_written(self):
        """Also while he works. It used to stop him instead."""
        self.start()
        self.panel.appear(activate=True)
        sent, stopped = [], []
        self.panel.submitted.connect(sent.append)
        self.panel.stop_clicked.connect(lambda: stopped.append(1))
        self.panel.set_busy(True)
        self.assertEqual(self.panel.send_button.text(), panel.STOP)
        self.panel.input.setText("and close it")
        self.assertEqual(self.panel.send_button.text(), panel.SEND)
        self.panel.send_button.click()
        self.assertEqual((sent, stopped, self.panel.send_button.text()), (["and close it"], [], panel.STOP))
        self.panel.send_button.click()
        self.assertEqual((sent, stopped), (["and close it"], [1]))

    def test_esc_closes_only_when_nothing_goes_on(self):
        self.start()
        self.panel.appear(activate=True)
        closed = []
        self.panel.closed.connect(lambda: closed.append(1))
        press = lambda: QApplication.sendEvent(self.panel.input, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
        self.panel.set_busy(True)
        press()
        self.panel.set_busy(False)
        self.panel.ask(Confirmation("Buy a boat", "One boat", False))
        press()
        self.assertEqual(closed, [])
        self.panel.answer(False)
        press()
        self.assertEqual(closed, [1])

    def test_a_double_click_on_words_does_not_move_the_bar(self):
        self.start()
        self.panel.belong_to(None)
        self.settings.bar_place = ["", 0.3, 0.4]
        self.panel.place()
        for spot, place in ((QPointF(self.panel._bar.center().x(), self.panel._bar.bottom() + 40), ["", 0.3, 0.4]),
                            (QPointF(self.panel._bar.center()), [])):
            self.panel.mouseDoubleClickEvent(QMouseEvent(QEvent.Type.MouseButtonDblClick, spot, self.panel.mapToGlobal(spot),
                                                         Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
            self.assertEqual(self.settings.bar_place, place)

    def test_the_bar_goes_anywhere(self):
        settings = Settings(shape="bar")
        bar = panel.Panel(settings)
        self.addCleanup(bar.hide)
        placed = mock.Mock()
        bar.placed.connect(placed)
        bar.appear(activate=False)
        usual = bar.pos() + bar._bar.center()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.assertFalse(bar.upward)
        mouse(bar, "press", usual)
        mouse(bar, "release", usual)  # a click moves nothing
        placed.assert_not_called()
        low = QPoint(area.center().x() - 20, area.bottom() - 60)
        drag(bar, usual, low)
        self.assertTrue(bar.upward)
        self.assertLess((bar.pos() + bar._bar.center() - low).manhattanLength(), 4)
        bar.show_notice("Up here. " * 30)
        spin(0.4)
        sheet = bar._sheet_rect().toRect().translated(bar.pos())
        self.assertTrue(area.contains(sheet))
        self.assertLess(sheet.bottom(), (bar._bar.translated(bar.pos())).top())
        again = panel.Panel(settings)
        again.place()
        self.assertLess((again.pos() + again._bar.center() - low).manhattanLength(), 4)
        mouse(bar, "double", bar.pos() + bar._bar.center())
        self.assertEqual((settings.bar_place, bar.pos() + bar._bar.center()), ([], usual))
        drag(bar, usual, usual + QPoint(9, 6))  # nearly there counts as there
        self.assertEqual(bar.pos() + bar._bar.center(), usual)


class LooksTest(unittest.TestCase):
    def test_those_who_had_a_robot_get_the_animal_like_it(self):
        usual = Settings().shape
        for saved, now in (({"pet_finish": "rose", "shape": "bar"}, ("blush", "pet")), ({}, ("cream", usual)),
                           ({"pet_finish": "rose", "shape": "bar", "in_public": False}, ("rose", "bar")),
                           ({"shape": "bar"}, ("cream", "bar"))):
            config.SETTINGS_FILE.write_text(json.dumps(saved), "utf-8")
            settings = Settings.load()
            self.assertEqual((settings.pet_finish, settings.shape), now)

    def test_everything_is_loaded_at_the_start(self):
        """So that nothing new gets mixed with what runs already, when his files are updated."""
        code = ("import sys; from jarvis import app; app.load_everything(); from pathlib import Path; "
                "print([f.stem for f in Path(app.__file__).parent.glob('*.py') if 'jarvis.' + f.stem not in sys.modules])")
        left = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parent.parent, capture_output=True, text=True)
        self.assertFalse({name for name in eval(left.stdout) if not name.startswith(("mac", "win", "_", "live"))} - {"tool_server"},
                         left.stdout + left.stderr)

    def test_picker(self):
        from jarvis.settings_ui import PetPicker

        picker = PetPicker("cream")
        picker.resize(600, picker.height())
        for key, tile in picker._tiles().items():
            self.assertTrue(picker.rect().contains(tile.toRect()), key)
            self.assertEqual(picker._at(tile.center()), key)
        changed = mock.Mock()
        picker.changed.connect(changed)
        for key, expected in ((Qt.Key.Key_Right, "smoke"), (Qt.Key.Key_Left, "cream"), (Qt.Key.Key_Left, "ivory"), (Qt.Key.Key_Left, "arc"),
                              (Qt.Key.Key_Left, "core"), (Qt.Key.Key_Left, "rose"), (Qt.Key.Key_Up, "snow"), (Qt.Key.Key_Down, "rose"),
                              (Qt.Key.Key_Right, "core"), (Qt.Key.Key_Down, "cream"), (Qt.Key.Key_Down, "midnight")):
            picker.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))
            self.assertEqual(picker.finish, expected)
        self.assertEqual(changed.call_count, 11)


class AppTest(unittest.TestCase):
    """The whole app, with a brain, a microphone and a voice that do nothing."""

    def start(self, **settings):
        config.SETTINGS_FILE.unlink(missing_ok=True)
        Settings(**{"shape": "pet", "speak_replies": False, **settings}).save()
        brain = mock.Mock(running=False, quick="")
        for target, name, value in (
            (app_module, "make_brain", lambda *_: brain), (app_module, "Voice", mock.Mock()), (app_module, "Speaker", mock.Mock()),
            (win, "register_hotkey", mock.Mock(return_value=True)), (win, "unregister_hotkey", mock.Mock()),
            (win, "focus", mock.Mock()), (win, "full_speed", mock.Mock()), (win, "locked", mock.Mock(return_value=False)),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.app = app_module.JarvisApp(QT)
        self.app.watcher.stop()
        self.app.voice.guarded, self.app.voice.began = False, float("inf")
        self.app.voice.on, self.app.speaker.speaking, self.app.voice.hearing = True, False, False
        self.brain = brain
        self.addCleanup(lambda: (self.app.panel.hide(), self.app.pet.hide(), self.app.tray.hide()))

    def seen(self):
        panel_ = self.app.panel
        return self.app.pet.isVisible(), panel_.isVisible(), panel_.isVisible() and panel_.bar_open

    def test_called_by_name(self):
        self.start()
        self.app._show_pet()
        self.assertEqual(self.seen(), (True, False, False))
        self.app.on_voice_state("called")
        self.assertEqual(self.seen(), (True, True, False))
        self.assertEqual(self.app.pet.state, "listening")
        self.brain.prepare.assert_called()
        self.app.on_heard("Jarvis, what is this?", True)
        self.brain.submit.assert_called_with("Jarvis, what is this?", None)
        self.app.on_voice_state("waiting")
        with mock.patch.object(app_module.QCursor, "pos", return_value=self.app.pet.solid().center()):
            self.app._leave()  # the mouse is on him, so he may still be needed
        self.assertEqual(self.seen(), (True, True, False))
        with mock.patch.object(app_module.QCursor, "pos", return_value=self.app.panel.pos() + QPoint(3, 3)):
            self.app._leave()  # in an empty part of the window it doesn't count
            until(lambda: not self.app.panel.isVisible())
        self.assertEqual(self.seen(), (True, False, False))  # the conversation goes, he stays

    def test_leaves_after_a_call_when_listening_is_turned_off(self):
        """Nobody told him that the conversation was over, so it stayed open for good."""
        self.start()
        self.app.settings.speak_replies = True
        self.app.on_voice_state("called")
        self.app.leaving.stop()
        self.app.voice.on = False
        self.app.on_voice_state("off")
        self.assertTrue(self.app.leaving.isActive())
        self.app.leaving.stop()
        self.app.voice.listen.reset_mock()
        self.app.on_busy(False)  # a task that was still going on
        self.app.voice.listen.assert_not_called()
        self.assertTrue(self.app.leaving.isActive())
        self.app.leaving.stop()
        self.app.speaker.speaking = True
        with mock.patch.object(app_module.QCursor, "pos", return_value=QPoint(5, 500)):
            self.app._leave()
            self.assertEqual((self.seen()[1], self.app.leaving.isActive()), (True, True))  # he looks again when he has finished
            self.app.speaker.speaking = False
            self.app._leave()
            until(lambda: not self.app.panel.isVisible())
        self.assertEqual(self.seen(), (True, False, False))

    def test_clicks_and_the_shortcut(self):
        self.start()
        self.app._show_pet()
        self.app.pet.clicked.emit()
        self.assertEqual(self.seen(), (True, True, True))
        self.app.pet.clicked.emit()
        self.assertEqual(self.seen(), (True, False, False))
        self.app.on_voice_state("called")
        self.app.on_hotkey()  # there already, but without the place to type
        self.assertEqual(self.seen(), (True, True, True))
        self.app.on_hotkey()
        self.assertEqual(self.seen(), (True, False, False))
        self.app.on_text("hide yourself")
        self.assertEqual(self.seen(), (False, False, False))
        self.app.on_voice_state("called")
        self.assertEqual(self.seen(), (True, True, False))

    @unittest.skipIf(MAC, "a full-screen app has a space of its own there")
    def test_makes_way_for_a_game_in_full_screen(self):
        self.start()
        self.app._show_pet()
        with mock.patch.object(win, "full_screen", return_value=True) as covered:
            self.app._make_way()
            self.assertEqual(self.seen(), (False, False, False))
            self.app.on_voice_state("called")  # he is there when he is needed
            self.assertEqual(self.seen(), (True, True, False))
            self.app._make_way()
            self.assertEqual(self.seen(), (True, True, False))
            self.app._put_away()
            self.app._make_way()
            self.assertEqual(self.seen(), (False, False, False))
            covered.return_value = False
            self.app._make_way()
            self.assertEqual(self.seen(), (True, False, False))  # the game is over
            covered.return_value = True
            self.app._make_way()
            self.app.on_text("hide yourself")
            covered.return_value = False
            self.app._make_way()
            self.assertEqual(self.seen(), (False, False, False))  # they had sent him away meanwhile
        self.app.settings.shape = "bar"
        self.app._made_way = True
        with mock.patch.object(win, "full_screen", return_value=False):
            self.app._make_way()
        self.assertEqual(self.seen(), (False, False, False))

    def test_a_double_click_opens_and_does_not_close_again(self):
        self.start()
        self.app._show_pet()
        spot = QPointF(self.app.pet.rect().center())
        for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseButtonRelease):
            QApplication.sendEvent(self.app.pet, QMouseEvent(kind, spot, self.app.pet.mapToGlobal(spot), Qt.MouseButton.LeftButton,
                                                             Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        self.assertEqual(self.seen(), (True, True, True))

    def test_saving_settings_leaves_the_answer(self):
        self.start()
        self.app.panel.start_reply()
        self.app.panel.add_reply("It's 42.")
        self.app.on_settings_saved()
        self.assertEqual(self.app.panel.last_reply(), "It's 42.")
        self.app.panel.show_notice("Add your key.")
        self.app.on_settings_saved()
        self.assertEqual(self.app.panel.last_reply(), "")

    def test_chatter_does_not_cancel_a_step(self):
        self.start()
        for words, done, approved, comment in (
            ("What's for dinner tonight?", False, False, ""), ("Okay.", False, False, ""), ("She told me about it.", False, False, ""),
            ("Jarvis, okay.", True, True, ""), ("Yup.", True, True, ""), ("No.", True, False, ""), ("Of course.", False, False, ""),
            ("Approve.", True, True, ""), ("Confirm.", True, True, ""), ("Continue.", True, True, ""),
            ("Please don't!", True, False, ""), ("Absolutely not!", True, False, ""), ("I said no!", True, False, ""),
            ("That's the wrong person!", True, False, "The user said: That's the wrong person!"),
            ("Make it Tuesday instead.", True, False, "The user said: Make it Tuesday instead."),
            ("Jarvis, who is it for?", True, False, "The user said: Jarvis, who is it for?"),
        ):
            with self.subTest(words):
                question = Confirmation("Send the mail", "To Sam", False)
                self.app.on_question(question)
                self.app.voice.listen.reset_mock()
                self.app.on_heard(words, True)
                self.assertEqual((question._done.is_set(), question.approved, question.comment), (done, approved, comment))
                if not done:
                    self.assertTrue(50 < self.app.voice.listen.call_args.args[0] <= 60)  # not longer each time
                    self.app.panel.answer(False)
        question = Confirmation("Send the mail", "To Sam", False)
        self.app.on_question(question)
        self.app.on_text("ok")  # what is typed is always meant
        self.assertTrue(question.approved)
        self.app.on_question(Confirmation("Send the mail", "To Sam", False))
        self.brain.stop.reset_mock()
        self.app.on_text("stop")
        self.brain.stop.assert_called_once()  # and it isn't passed on to the AI

    def test_nothing_approves_itself_while_someone_objects(self):
        self.start(auto_continue=True)
        tick = lambda: [self.app.panel._tick() for _ in range(10) if self.app.panel.question and self.app.panel.countdown.isActive()]
        question = Confirmation("Send the mail", "To Sam", True)
        self.app.on_question(question)
        self.app.panel.hearing = True  # they are saying something right now
        tick()
        self.assertFalse(question._done.is_set())
        self.app.panel.hearing = False
        self.app.on_heard("She said that it was much too late for that.", True)
        tick()
        self.assertFalse(question._done.is_set())  # it isn't clear what they meant, so he waits for a yes
        self.app.panel.answer(False)
        question = Confirmation("Send the mail", "To Sam", True)
        self.app.on_question(question)
        tick()
        self.assertTrue(question.approved)

    def test_does_not_say_that_he_is_thinking_while_he_waits_for_a_yes(self):
        self.start()
        p = self.app.panel
        p.appear(activate=True)
        p.set_busy(True)
        p.set_status("Thinking")
        self.assertFalse(p.status_label.isHidden())
        p.ask(Confirmation("Send it", "Hi Sam", False))
        self.assertTrue(p.status_label.isHidden())
        p.set_status("I can't be sure that was you.")  # but this they must see
        self.assertTrue(p._long_status or not p.status_label.isHidden())

    def test_a_yes_from_before_the_question_is_none(self):
        self.start()
        question = Confirmation("Send the mail", "To Sam", False)
        self.app.on_question(question)
        self.app.voice.began = time.monotonic() - 5
        self.app.on_heard("Yeah.", True)
        self.assertFalse(question._done.is_set())
        self.app.voice.began = time.monotonic()
        self.app.on_heard("Yeah.", True)
        self.assertTrue(question.approved)

    def test_puts_himself_right_when_stuck(self):
        """Whatever the reason: he never looks busy, or listens, without end."""
        self.start()
        app, now = self.app, time.monotonic()

        def later(seconds):
            nonlocal now
            for _ in range(seconds):
                now += 1
                with mock.patch.object(app_module.time, "monotonic", lambda: now), mock.patch.object(app_module.log, "error"):
                    app._mind_himself()

        app.show_panel()
        app.panel.set_busy(True)
        app.panel.set_speaking(True)
        self.brain.running = app.speaker.speaking = True
        later(60)
        self.assertEqual((app.panel.busy, app.panel.speaking), (True, True))  # he really is
        self.brain.running = app.speaker.speaking = False
        later(4)
        self.assertEqual((app.panel.busy, app.panel.speaking), (True, True))  # it may just be ending
        later(4)
        self.assertEqual((app.panel.busy, app.panel.speaking), (False, False))
        app.on_voice_state("listening")
        app.voice.stop.reset_mock()
        later(80)
        app.on_heard("Jarvis, what is this?", True)
        later(80)
        app.voice.stop.assert_not_called()  # there were words in between
        app.speaker.speaking = True
        later(100)
        app.voice.stop.assert_not_called()  # he is reading something long out loud
        app.speaker.speaking = False
        later(92)
        app.voice.stop.assert_called_once()
        self.assertFalse(app.panel.listening)

    def test_what_the_app_does_itself(self):
        self.start()
        with mock.patch.object(win, "chime") as chime:
            self.app.on_heard("Jarvis, set a timer for five minutes.", True)
            self.assertIn("5 minutes, until", self.app.panel.last_reply())
            self.app.on_heard("Jarvis, cancel the timer.", True)
            self.assertEqual(self.app.panel.last_reply(), "Canceled.")
            self.app.on_timer("Reminder: tea.")
            chime.assert_called_once()
        self.assertEqual(self.app.panel.last_reply(), "Reminder: tea.")
        self.brain.submit.assert_not_called()
        self.assertEqual(self.brain.happened.call_count, 2)
        self.app.on_heard("Jarvis, that wasn't me.", True)
        self.brain.take_back.assert_called_once()
        self.assertIn("Ignored", self.app.panel.last_reply())

    def test_simple_things_while_he_works(self):
        self.start()
        self.brain.running = True
        done = threading.Event()
        with mock.patch.object(app_module.quick, "do", side_effect=lambda *_: done.set() or "Louder."):
            self.app.on_heard("Jarvis, louder.", True)
            self.assertTrue(done.wait(2))
        self.brain.submit.assert_not_called()
        self.app.on_text("copy that")  # the keys could get in his way, so the AI does it
        self.assertEqual(self.brain.submit.call_args.args[0], "copy that")

    def test_does_not_go_on_listening_after_something_simple(self):
        self.start()
        self.app.on_voice_state("called")
        self.app.on_voice_state("waiting")
        self.app.voice.listen.reset_mock()
        self.brain.quick = "app"
        self.app.on_busy(False)
        self.app.voice.listen.assert_not_called()
        self.assertTrue(self.app.leaving.isActive())
        self.brain.quick = ""
        self.app.settings.speak_replies = True
        self.app.on_busy(False)
        self.app.voice.listen.assert_called_once_with(app_module.FOLLOW_SECONDS, passing=True)

    def test_who_only_reads_is_listened_to_after_a_question(self):
        self.start()
        self.app.panel.appear(activate=False)
        self.app.brain.quick = ""
        for speaks, reply, seconds in ((False, "It's sunny.", 0), (False, "Shall I send it?", 8), (True, "It's sunny.", 4)):
            self.app.settings.speak_replies = speaks
            self.app.voice.listen.reset_mock()
            with mock.patch.object(self.app.panel, "last_reply", lambda: reply):
                self.app.on_busy(False)
            self.assertEqual([call.args[0] for call in self.app.voice.listen.call_args_list], [seconds] if seconds else [])

    def test_with_others_around(self):
        self.start()
        self.app.settings.speak_replies = True
        self.assertTrue(self.app.aloud)
        self.app.on_heard("Jarvis, I'm in public.", True)
        self.assertEqual((self.app.settings.in_public, self.app.voice.strict, self.app.aloud), (True, True, False))
        self.app.show_panel()
        self.app.voice.listen.assert_called_with(0, by_hand=True)  # not even for a moment without his name
        self.app.voice.listen.reset_mock()
        self.app.on_busy(False)
        question = Confirmation("Buy a boat", "One boat", False)
        self.app.on_question(question)
        self.app.voice.listen.assert_not_called()
        self.app.on_heard("Jarvis, yes.", True)
        self.assertFalse(question._done.is_set())  # it could have been anyone
        self.assertIn("click", self.app.panel.status_label.text())
        self.app.on_heard("No.", False)
        self.assertEqual((question._done.is_set(), question.approved), (True, False))
        self.app.on_heard("Jarvis, I'm alone.", True)
        self.assertEqual((Settings.load().in_public, self.app.voice.strict, self.app.aloud), (False, False, True))

    def test_learns_a_voice(self):
        self.start()
        self.app.voice.owner.known = False
        self.app.on_heard("Jarvis, only listen to me.", True)
        self.app.on_voice_state("waiting")  # from before
        self.app.on_voice_state("listening")
        self.assertIn("(1 of 5)", self.app.panel.last_reply())
        self.app.on_lesson(3, False, None)  # he follows, and waits for the rest
        self.assertEqual(self.app.panel.reply_label._to_read, (app_module.LESSONS[0], 3))
        self.assertIn("(1 of 5)", self.app.panel.last_reply())
        with mock.patch.object(app_module, "LESSON_GAP", 1):
            self.app.on_lesson(8, True, None)
            self.until(lambda: "Once more" in self.app.panel.last_reply())
            for i in range(5):
                self.until(lambda: f"({i + 1} of 5)" in self.app.panel.last_reply())
                self.app.on_lesson(8, True, np.ones(3) * i)
            self.until(lambda: self.app.voice.owner.learn.called)
        self.assertEqual(len(self.app.voice.owner.learn.call_args.args[0]), 5)
        self.assertEqual((self.app.settings.only_owner, self.app.voice.only_owner), (True, True))
        self.app.on_heard("Jarvis, forget my voice.", True)
        self.app.voice.owner.forget.assert_called_once()
        self.assertFalse(self.app.settings.only_owner)

    def test_a_remark_does_not_start_him_thinking(self):
        self.start()
        self.app.brain.submit = mock.Mock()
        for reply, words, sent in (("It's open.", "Cool.", False), ("It's open.", "Got it.", False), ("Shall I send it?", "Great.", True),
                                   ("It's open.", "Great, now close it.", True), ("Want the rest?", "Great, thanks.", True)):
            self.app.brain.submit.reset_mock()
            with mock.patch.object(self.app.panel, "last_reply", lambda: reply):
                self.app.on_heard(words, True)
            self.assertEqual(self.app.brain.submit.called, sent, (reply, words))
        self.app.on_text("cool")  # what is typed is always meant
        self.assertTrue(self.app.brain.submit.called)

    def test_a_strangers_yes_does_not_approve(self):
        self.start()
        self.app.voice.guarded, self.app.voice.certain = True, None  # too short to know
        question = Confirmation("Buy a boat", "One boat", False)
        self.app.on_question(question)
        self.app.on_heard("Yes.", True)
        self.assertFalse(question._done.is_set())
        self.app.voice.certain = True
        self.app.on_heard("Yes, go ahead and do it.", True)
        self.assertTrue(question.approved)

    def leave(self, at=QPoint(5, 500), later=0.0):
        """What happens when his time is up, with the mouse there and so many seconds from now."""
        now = time.monotonic
        with mock.patch.object(app_module.QCursor, "pos", return_value=at), \
                mock.patch.object(app_module.time, "monotonic", lambda: now() + later):
            self.app._leave()
        spin(0.5)
        until(lambda: not self.app.panel.fading)
        return self.app.panel.isVisible()

    def test_a_timer_stays_until_it_is_seen(self):
        self.start()
        self.app.on_voice_state("called")
        with mock.patch.object(win, "chime"), mock.patch.object(app_module.QCursor, "pos", return_value=QPoint(5, 500)):
            self.app.on_timer("Time's up.")
        self.app.panel.set_microphone("waiting")
        self.assertTrue(self.leave(later=3000))  # the mouse hasn't moved, so nobody has seen it
        self.assertTrue(self.leave(QPoint(6, 500)))  # they are back, and need time to read it
        self.assertFalse(self.leave(QPoint(6, 500), later=10))

    def test_a_long_task_waits_for_the_person(self):
        for took, stays in ((5, False), (100, True)):
            self.start()
            self.app.on_voice_state("called")
            with mock.patch.object(app_module.QCursor, "pos", return_value=QPoint(5, 500)):
                self.app.on_busy(True)
                self.app._busy_since -= took
                self.app.panel.start_reply()
                self.app.panel.add_reply("Done.")
                self.app.panel.set_microphone("waiting")
                self.app.on_busy(False)
            self.assertEqual(self.leave(later=60), stays)

    def test_time_to_read(self):
        seconds = app_module.reading_seconds
        self.assertEqual((seconds(""), seconds("Spotify is open.")), (1, 4))
        self.assertTrue(7 < seconds("word " * 22) < 10)
        self.assertTrue(18 < seconds("word " * 65) < 22)
        self.assertEqual(seconds("word " * 2000), 60)
        self.assertGreater(seconds("https://example.com/" + "a" * 100), 7)

    def test_an_answer_leaves_however_he_was_opened(self):
        """Opened with a click, it used to stay for good."""
        for shape in ("pet", "bar"):
            self.start(shape=shape)
            self.app.show_panel()
            self.assertTrue(self.leave(later=3000), shape)  # nothing has been said yet, so he waits for them
            self.app.on_text("What is this?")
            self.app.on_busy(True)
            self.app.panel.start_reply()
            self.app.panel.add_reply("word " * 35)  # takes 12 seconds
            self.app.on_busy(False)
            self.assertTrue(self.app.leaving.isActive())
            self.assertTrue(self.leave(later=9), shape)
            self.assertTrue(self.leave(self.app.panel._sheet_rect().center().toPoint() + self.app.panel.pos(), later=30), shape)
            self.app.panel.input.setText("And what")  # half a question
            self.assertTrue(self.leave(later=30), shape)
            self.app.panel.input.clear()
            self.assertFalse(self.leave(later=30), shape)
            self.assertEqual(self.app.panel.windowOpacity(), 1.0)

    def test_an_old_answer_does_not_come_back_with_a_call(self):
        self.start()
        self.app.on_voice_state("called")
        self.app.panel.set_heard("What is this?")
        self.app.panel.start_reply()
        self.app.panel.add_reply("A boat.")
        self.app.panel.set_microphone("waiting")
        self.assertFalse(self.leave(later=30))
        self.app.on_voice_state("called")
        self.assertTrue(self.app.panel.sheet.isHidden())
        self.assertEqual(self.app.panel.last_reply(), "A boat.")  # "say that again" still knows it
        self.app.show_panel()  # opened by hand, it is there again
        self.assertFalse(self.app.panel.reply_label.isHidden())
        self.assertTrue(self.app.panel.words())

    def test_something_new_ends_the_fading(self):
        self.start()
        self.app.on_voice_state("called")
        self.app.panel.show_notice("Hello.")
        self.app.panel._fade.setDuration(3000)  # so that it is still going on, however slow this computer is
        self.app.panel.fade_out()
        self.until(lambda: self.app.panel.windowOpacity() < 1)
        self.app.on_voice_state("called")
        spin(0.5)
        self.assertEqual((self.app.panel.isVisible(), self.app.panel.windowOpacity()), (True, 1.0))

    def test_says_so_when_it_did_not_sound_like_the_owner(self):
        self.start()
        self.app.voice.guarded, self.app.voice.certain = True, False
        self.app.on_voice_state("called")
        self.app.on_voice_state("waiting")
        self.app.on_heard("Jarvis, open Spotify.", False)
        self.brain.submit.assert_not_called()
        self.assertIn("didn't sound like you", self.app.panel.status_label.text())
        self.assertFalse(self.app.panel.status_more.isHidden())
        self.app.on_voice_state("waiting")  # which doesn't wipe it
        self.assertTrue(self.app.panel.words())
        self.assertFalse(self.leave(later=60))

    def test_whose_voice(self):
        from jarvis import who

        chance = np.random.default_rng(1)
        me, other = chance.normal(size=162), chance.normal(size=162)
        owner = who.Owner()
        who._tell_apart(me)  # reads the model, which is needed below
        with mock.patch.object(who, "_tell_apart", side_effect=lambda numbers: np.asarray(numbers)[..., :24]):
            owner.learn([me + chance.normal(size=162) / 5 for _ in range(5)])
        before = owner.voice.copy()
        for alike, seconds, sure in ((3, 2, True), (1, 2, None), (0.2, 2, False), (0.2, 0.8, None), (3, 0.8, True)):
            with mock.patch.object(who, "likeness", return_value=alike):
                self.assertIs(owner.sure(other, seconds), sure, (alike, seconds))
        self.assertIsNone(owner.sure(None, 2))
        with mock.patch.object(who, "_tell_apart", side_effect=lambda numbers: np.asarray(numbers)[..., :24]):
            with mock.patch.object(who, "likeness", return_value=-1):
                owner.add(other)
            self.assertTrue((owner.voice == before).all())  # surely not them
            with mock.patch.object(who, "likeness", return_value=0.4):
                owner.add(me)
        self.assertEqual((owner.count, who.Owner().count), (6, 6))
        self.assertTrue(np.allclose(who.Owner().voice, owner.voice))
        np.savez(owner.file, voice=before, line=1.3)  # from before he went on learning
        self.assertEqual((who.Owner().count, who.Owner().line), (5, 1.3))

    def test_a_task_that_winds_down_does_not_cut_a_lesson_short(self):
        self.start()
        self.app.learn_voice()
        self.app.voice.listen.reset_mock()
        self.app.on_busy(False)
        self.app.voice.listen.assert_not_called()

    def test_a_damaged_voice_does_not_stop_him_from_starting(self):
        from jarvis import who

        (config.DATA / "voice").mkdir(exist_ok=True)
        for content in (b"", b"PK\x03\x04 and then nothing"):
            (config.DATA / "voice" / "owner.npz").write_bytes(content)
            with self.assertLogs("jarvis", "ERROR"):
                self.assertFalse(who.Owner().known)
        owner = who.Owner.__new__(who.Owner)
        owner.file, owner.voice, owner.line = config.DATA / "voice" / "owner.npz", None, 1.2
        rng = np.random.default_rng(0)
        person = rng.normal(size=162)
        owner.learn([person + rng.normal(size=162) * 0.05 for _ in range(5)])
        self.assertTrue(who.Owner().known)
        self.assertTrue(who.Owner().sure(person))
        self.assertIsNone(who.Owner().sure(None))
        owner.forget()
        self.assertFalse(who.Owner().known)

    def test_a_reminder_while_he_works_is_still_there_at_the_end(self):
        """The next step took its place, and with his voice off nobody saw it."""
        self.start()
        self.brain.running = True
        self.app.on_busy(True)
        self.app.on_timer("Reminder: take the pizza out.")
        self.app.panel.set_status("Clicking")
        self.app.panel.start_reply()
        self.app.panel.add_reply("Done.")
        self.brain.running = False
        self.app.on_busy(False)
        self.assertEqual(self.app.panel.last_reply(), "Done.\n\nReminder: take the pizza out.")
        self.app.on_busy(False)
        self.assertEqual(self.app.panel.last_reply().count("pizza"), 1)

    def test_ends_when_the_computer_shuts_down(self):
        """Qt asks each window first, and his say no: he stayed, without a microphone, and in the way of the shutdown."""
        program = """if True:
            import sys
            from PySide6.QtCore import QCoreApplication, QTimer
            from PySide6.QtWidgets import QWidget
            from jarvis.app import Application
            class Window(QWidget):
                def closeEvent(self, event): event.ignore()
            app = Application([])
            app.setQuitOnLastWindowClosed(False)
            app.asked_to_quit.connect(lambda: print("goodbye", flush=True))
            windows = [Window() for _ in range(4)]
            [window.show() for window in windows]
            QTimer.singleShot(50, QCoreApplication.quit)
            QTimer.singleShot(3000, lambda: app.exit(7))
            sys.exit(app.exec())
        """
        ended = subprocess.run([sys.executable, "-c", program], cwd=Path(__file__).parent.parent, capture_output=True, text=True,
                               env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, timeout=30)
        self.assertEqual((ended.stdout, ended.returncode), ("goodbye\n", 0), ended.stderr[-500:])

    def test_timers_are_kept_where_the_settings_are(self):
        self.start()
        self.assertEqual(self.app.timers.file, FOLDER / "timers.json")

    def test_lessons_end_when_nobody_reads(self):
        self.start()
        self.app.learn_voice()
        self.app.on_voice_state("listening")
        self.app.on_voice_state("waiting")
        self.assertIn("stopped learning", self.app.panel.last_reply())
        self.app.on_lesson(8, True, np.ones(3))  # a late one
        self.app.voice.owner.learn.assert_not_called()

    def test_only_when_needed(self):
        self.start(pet_stays=False)
        self.app.on_voice_state("called")
        self.assertEqual(self.seen(), (True, True, False))
        self.app.dismiss()
        self.assertEqual(self.seen(), (False, False, False))

    def test_an_hour_of_quiet(self):
        self.start()
        self.app.toggle_rest()
        self.app.voice.stop.assert_called()
        self.app.voice.start.assert_not_called()
        self.assertTrue(self.app.panel.resting and self.app.pet.deaf)
        self.assertEqual(self.app.rest_action.text(), "Listen again")
        self.app.show_panel()
        self.app.voice.start.assert_not_called()  # not even when he is opened
        self.app.resting.timeout.emit()  # the hour is over
        self.app.resting.stop()
        self.app._apply_listening()
        self.app.voice.start.assert_called()
        self.assertFalse(self.app.panel.resting)
        self.assertEqual(self.app.rest_action.text(), "Don't listen for an hour")

    def test_changing_looks(self):
        self.start()
        self.app.show_panel()
        self.enterContext(mock.patch.object(win, "is_own_window", return_value=True))  # the person has just clicked in it
        self.app.on_appearance({"shape": "bar"})
        self.assertEqual(self.seen(), (False, True, True))
        self.assertIsNone(self.app.panel.pet)
        self.app.on_appearance({"shape": "pet", "finish": "mark", "size": "large", "place": "top_left"})
        self.assertEqual(self.seen(), (True, True, True))
        saved = Settings.load()
        self.assertEqual((saved.shape, saved.pet_finish, saved.pet_size, saved.pet_place[1:]), ("pet", "mark", "large", [0, 0]))
        self.assertEqual(self.app.pet.finish.name, "Mark")
        self.assertLess(self.app.pet.x(), 40)
        self.app.on_appearance({"shape": "bar", "place": "bottom"})
        self.assertTrue(self.app.panel.upward)

    def test_dresses_up_at_once(self):
        self.start()
        self.app.on_heard("Jarvis, put on your scarf.", True)
        self.assertEqual((self.app.pet.finish.wears, Settings.load().pet_outfit, self.app.panel.last_reply()),
                         ("scarf", "scarf", "How do I look?"))
        self.app.on_heard("Jarvis, turn into a fox.", True)
        self.assertEqual((self.app.pet.finish.name, self.app.pet.finish.wears), ("Ember", "scarf"))
        self.app.on_appearance({"finish": "mark"})
        self.app.on_heard("Jarvis, wear the headphones.", True)
        self.assertIn("don't dress up", self.app.panel.last_reply())
        for said, name in (("be the core", "Core"), ("turn into the arc reactor", "Arc"), ("be a panda", "Bamboo"), ("be yourself", "Core")):
            self.app.on_heard(f"Jarvis, {said}.", True)
            self.assertEqual((self.app.pet.finish.name, FINISHES[Settings.load().pet_finish].name), (name, name))
        self.assertEqual(self.app.panel.last_reply(), "At your service.")
        self.app.on_heard("Jarvis, wear the headphones.", True)
        self.assertIn("don't dress up", self.app.panel.last_reply())
        self.brain.submit.assert_not_called()
        self.app.settings.shape = "bar"
        self.app.settings.pet_finish = "snow"
        self.app.on_heard("Jarvis, take off the scarf.", True)  # without a pet to be seen, it may be about something else
        self.brain.submit.assert_called_once()
        self.app.on_heard("Jarvis, take off your scarf.", True)
        self.assertEqual((self.app.settings.shape, self.app.pet.finish.wears), ("pet", "collar"))
        self.brain.running = True
        self.brain.submit.reset_mock()
        self.app.on_heard("Jarvis, put on the bow.", True)  # in the picture he is working on
        self.assertEqual((self.brain.submit.called, self.app.pet.finish.wears), (True, "collar"))

    def until(self, condition, seconds=4.0):
        until(condition, seconds)
        self.assertTrue(condition())

    def test_a_report_with_a_card(self):
        self.start()
        report = briefing.Report("All systems are running normally.", "9:41 AM", "Monday, June 1", rows=(
            briefing.Row("Memory", "50 % of 16 GB", 0.5), briefing.Row("Disk", "9 GB free", 0.97, "Nearly full")))
        p = self.app.panel
        with mock.patch.object(app_module.briefing, "status", return_value=report):
            self.app.on_voice_state("called")
            self.app.on_heard("Jarvis, status report.", True)
            self.until(lambda: p.last_reply() == report.words)
            self.assertFalse(p.card.isHidden())
            self.assertIn("Nearly full", p.words())  # it counts for how long it stays
            spin(0.4)
            self.assertGreaterEqual(p._sheet_rect().height(), p.card.height() + p.reply_label.height())
            self.app.on_heard("Jarvis, what time is it in Tokyo?", True)  # something new: it goes
            p.set_busy(True)
            self.assertTrue(p.card.isHidden())
        self.assertEqual(self.brain.submit.call_count, 1)

    def test_an_older_look_does_not_come_late(self):
        self.start()
        slow = threading.Event()
        with mock.patch.object(app_module.briefing, "status", side_effect=lambda: slow.wait(3) and briefing.Report("Late.")):
            self.app.on_heard("Jarvis, status report.", True)
            self.app.stop()
            self.assertNotIn("moment", self.app.panel.status_label.text())
            slow.set()
            spin(0.3)
        self.assertNotIn("Late", self.app.panel.last_reply())

    def test_waits_for_a_slow_answer(self):
        self.start()
        slow = threading.Event()
        with mock.patch.object(app_module.briefing, "status", side_effect=lambda: slow.wait(5) and briefing.Report("Here it is.")):
            self.app.on_voice_state("called")
            self.app.on_heard("Jarvis, status report.", True)
            self.app.panel.set_microphone("waiting")
            with mock.patch.object(self.app, "_time_left", return_value=0.0):
                self.app._leave()  # there was time to read "One moment", but that isn't all
            self.assertTrue(self.app.panel.isVisible())
            self.assertEqual(self.app.panel._sheet_seen.target, 1.0)
            slow.set()
            self.until(lambda: self.app.panel.last_reply() == "Here it is.")
        self.assertTrue(self.app.panel.card.isHidden())

    def test_the_weather_needs_a_town(self):
        self.start()
        self.app.on_heard("Jarvis, what's the weather?", True)
        self.brain.submit.assert_called_once_with("Jarvis, what's the weather?", None)
        self.app.settings.town = "Malibu"
        with mock.patch.object(app_module.briefing, "outside", side_effect=OSError("offline")):
            self.app.on_heard("Jarvis, what's the weather?", True)
            self.until(lambda: "couldn't get the weather" in self.app.panel.last_reply())
        self.assertEqual(self.brain.submit.call_count, 1)

    def test_while_the_computer_is_locked(self):
        """Whoever talks then could be anyone."""
        self.start()
        win.locked.return_value = True
        for said in ("Jarvis, read my mail to me.", "Jarvis, open Notepad.", "Jarvis, read my notes.", "Jarvis, say that again.",
                     "Jarvis, status report.", "Jarvis, take dictation.", "Jarvis, I'm alone."):
            self.app.on_heard(said, True)
            self.assertEqual(self.app.panel.last_reply(), app_module.LOCKED, said)
        self.brain.submit.assert_not_called()
        self.app.on_heard("Jarvis, pause the music.", True)
        self.app.on_heard("Jarvis, set a timer for ten minutes.", True)
        self.assertEqual((self.brain.submit.call_count, len(self.app.timers.waiting)), (1, 1))
        question = Confirmation("Send it?", "", True)
        self.app.on_question(question)
        self.app.voice.began = float("inf")
        self.app.on_heard("Yes.", True)
        self.assertFalse(question.approved)
        win.locked.return_value = False
        self.app.on_heard("Yes.", True)
        self.assertTrue(question.approved)

    # --- watching the screen ---

    def watch(self, **settings):
        """He watches, and nothing happens until a test says so."""
        self.start(**settings)
        for target, name, value in ((app_module.Lookout, "_keep_watch", lambda *_: None), (win, "chime", mock.Mock()),
                                    (win, "full_screen", mock.Mock(return_value=False))):
            patch = mock.patch.object(target, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)
        self.watched = Watch("Sam has written", win.Monitor(0, 0, 1920, 1080, True), 1, (0, 0, 1920, 1080), until=time.time() + 3600)
        self.app.bridge.watch(self.watched)
        self.addCleanup(lambda: (self.app.lookout.stop(), self.app.lens.hide()))

    def news(self, words="Sam says hi.", **more):
        self.app.bridge.watch_news.emit(News(words, self.watched, **more))

    def test_shows_that_he_watches(self):
        self.watch(pet_stays=False)
        self.assertEqual(self.seen(), (True, False, False))  # he stays for that
        self.assertIsNotNone(self.app.pet.watching)
        self.assertTrue(self.app.unwatch_action.isVisible() and "watching" in self.app.tray.toolTip())
        self.app.on_text("that will be all")
        self.assertEqual((self.seen(), self.app.lookout.on), ((True, False, False), True))  # like a timer, it goes on
        self.app.on_text("what are you watching?")
        self.assertIn("Sam has written", self.app.panel.last_reply())
        self.app.on_text("stop watching my screen")
        self.assertEqual((self.app.lookout.on, self.app.pet.watching, self.app.panel.last_reply()), (False, None, "I've stopped watching the screen."))
        self.assertFalse(self.app.unwatch_action.isVisible())
        self.app.panel.hide()
        self.app.on_watches_changed()
        self.assertEqual(self.seen(), (False, False, False))

    def test_the_bar_leaves_a_lens(self):
        self.watch(shape="bar")
        self.assertTrue(self.app.lens.isVisible())
        self.app.show_panel()
        self.assertFalse(self.app.lens.isVisible())
        place = self.app.panel.bar_place().center()
        self.app.hide_panel()
        self.assertTrue(self.app.lens.isVisible())
        self.assertLess((self.app.lens.geometry().center() - place).manhattanLength(), 40)
        mouse(self.app.lens, "press", self.app.lens.geometry().center())
        mouse(self.app.lens, "release", self.app.lens.geometry().center())
        self.assertEqual((self.app.lens.isVisible(), self.app.panel.isVisible()), (False, True))
        self.app.hide_panel()
        if not MAC:  # a full-screen app has a space of its own there
            win.full_screen.return_value = True
            self.app._mind_himself()
            self.assertFalse(self.app.lens.isVisible())
            win.full_screen.return_value = False
            self.app._mind_himself()
            self.assertTrue(self.app.lens.isVisible())
        self.app.on_appearance({"shape": "pet"})
        self.assertEqual((self.app.lens.isVisible(), self.app.pet.isVisible()), (False, True))
        self.app.on_appearance({"shape": "bar"})
        self.app.panel.hide()
        self.assertTrue(self.app.lens.isVisible())
        self.app.on_text("hide yourself")
        self.assertFalse(self.app.lens.isVisible())
        self.app.on_voice_state("called")
        self.app._put_away()
        self.assertTrue(self.app.lens.isVisible())
        self.app.lookout.stop()
        self.assertFalse(self.app.lens.isVisible())

    def test_tells_what_happened_until_it_is_seen(self):
        self.watch(speak_replies=True)
        with mock.patch.object(app_module.QCursor, "pos", return_value=QPoint(5, 500)):
            self.news("Sam says *hi*.")
            self.news("Kim says hi.")
        self.assertIn("Sam says *hi*.", self.app.panel.reply_label.toPlainText())  # what came first is still there
        self.assertIn("Kim says hi.", self.app.panel.reply_label.toPlainText())
        self.assertEqual([call.args[0] for call in self.app.speaker.say.call_args_list], ["Sam says *hi*.", "Kim says hi."])
        self.assertEqual([call.args[0] for call in self.brain.noticed.call_args_list], ["Sam says *hi*.", "Kim says hi."])
        self.assertEqual(win.chime.call_count, 2)
        self.app.panel.set_microphone("waiting")
        self.assertTrue(self.leave(later=3000))  # nobody has seen it
        self.assertTrue(self.leave(QPoint(6, 500)))
        self.assertFalse(self.leave(QPoint(6, 500), later=10))
        self.news("After 3 hours, I've stopped.", quiet=True)
        self.assertNotIn("Kim", self.app.panel.last_reply())
        self.assertEqual((win.chime.call_count, self.app.speaker.say.call_count), (2, 2))
        self.brain.submit.assert_not_called()

    def test_waits_with_the_news(self):
        self.watch()
        self.brain.running = True
        self.news()
        self.assertEqual((self.app.panel.last_reply(), win.chime.call_count), ("", 1))
        self.app._mind_himself()
        self.brain.running = False
        win.locked.return_value = True
        self.app._mind_himself()
        self.news("Kim says hi.")
        self.assertEqual((self.app.panel.last_reply(), win.chime.call_count), ("", 1))  # whoever is there could be anyone
        win.locked.return_value = False
        self.app._mind_himself()
        self.assertIn("Sam says hi.", self.app.panel.last_reply())
        self.assertIn("Kim says hi.", self.app.panel.last_reply())

    def test_sends_a_reply_only_after_a_yes(self):
        self.watch()
        self.news(reply='Hi "Sam"!', to="Sam")
        question = self.app.panel.question
        self.assertEqual((question.action, question.details, question.may_auto_continue), ("Send this to Sam?", 'Hi "Sam"!', False))
        self.brain.submit.assert_not_called()
        self.app.voice.began = float("inf")
        self.app.on_heard("Yes.", True)
        request, = self.brain.submit.call_args.args
        self.assertIn('Send it to "Sam": "Hi \\"Sam\\"!"', request)
        self.assertEqual((self.app._offered, self.app.offering.isActive(), self.app.panel.question), (None, False, None))

    def test_sends_nothing_without_one(self):
        self.watch()
        for no in (lambda: self.app.on_heard("No.", True), lambda: self.app.on_text("stop"), lambda: self.app.on_text("that will be all"),
                   self.app._offer_over, lambda: self.app.panel.answer(False), self.app.stop):
            self.news(reply="Hi!", to="Sam")
            self.assertIsNotNone(self.app.panel.question)
            no()
            self.assertEqual((self.app._offered, self.app.offering.isActive(), self.app.panel.question), (None, False, None))
        self.brain.submit.assert_not_called()
        self.assertTrue(self.app.lookout.on)  # the "stop" was for the reply
        self.news(reply="Hi!", to="Sam")
        win.locked.return_value = True
        self.app.voice.began = float("inf")
        self.app.on_heard("Yes.", True)
        self.brain.submit.assert_not_called()
        win.locked.return_value = False
        self.app.set_public(True)
        self.app.on_heard("Yes.", True)
        self.brain.submit.assert_not_called()
        self.app.on_text("Write that I'm late")  # another reply
        self.assertEqual(self.brain.submit.call_args.args[0], "Write that I'm late")

    def test_stop_ends_the_watch_when_nothing_else_goes_on(self):
        self.watch()
        self.app.speaker.speaking = True
        self.app.on_heard("Stop.", True)
        self.assertTrue(self.app.lookout.on)  # he was only too loud
        self.app.speaker.speaking = False
        self.app.on_heard("Stop.", False)
        self.app.on_heard("Never mind.", True)
        self.assertTrue(self.app.lookout.on)
        self.app.on_heard("Jarvis, stop.", True)
        self.assertEqual((self.app.lookout.on, self.app.panel.last_reply()), (False, "I've stopped watching the screen."))

    def test_a_note_in_two_steps(self):
        self.start()
        self.app.on_heard("Jarvis, take a note.", True)
        self.assertEqual(self.app.panel.last_reply(), "What should I write down?")
        self.app.on_heard("The plumber comes on Friday.", True)
        self.assertEqual(self.app.panel.last_reply(), "Noted: The plumber comes on Friday.")
        self.app.on_heard("Jarvis, take a note.", True)
        self.app.on_heard("What time is it?", True)  # something else after all
        self.app.on_heard("Is it late?", True)
        self.app.on_heard("Jarvis, take a note.", True)
        self.app.on_heard("Jarvis, play some jazz.", True)  # his name: a new request
        self.app.on_heard("Jarvis, take a note.", True)
        with mock.patch.object(app_module.time, "monotonic", return_value=time.monotonic() + app_module.NOTE_SECONDS + 1):
            self.app.on_heard("Write a poem.", True)  # long after
        self.assertEqual([call.args[0] for call in self.brain.submit.call_args_list], ["What time is it?", "Is it late?", "Jarvis, play some jazz.", "Write a poem."])
        for word in ("late", "jazz", "poem"):
            self.assertNotIn(word, notes.read())

    def test_reads_what_was_copied_and_keeps_it_to_himself(self):
        self.start()
        clipboard = mock.Mock(**{"text.return_value": "pass*word* [x](y)"})
        with mock.patch.object(QGuiApplication, "clipboard", return_value=clipboard):
            self.app.on_heard("Jarvis, read what I copied.", True)
        self.assertIn("pass*word* [x](y)", self.app.panel.reply_label.toPlainText())
        self.assertNotIn("word", self.brain.happened.call_args[0][1])

    def test_dictation(self):
        self.start()
        written = mock.Mock()
        desktop = self.app.desktop
        with mock.patch.object(app_module.dictation, "Dictation", return_value=written), \
                mock.patch.object(desktop, "is_risky_input", return_value=False) as risky, \
                mock.patch.object(desktop, "_target_window", return_value=7), mock.patch.object(win, "window_class", return_value="Notepad"):
            self.app.on_heard("Jarvis, take dictation.", True)
            self.app.on_heard("Dear Sam, turn off the lights.", True)  # words, and no longer orders
            self.app.on_heard("Goodbye.", True)
            self.assertEqual([call.args[0] for call in written.hear.call_args_list], ["Dear Sam, turn off the lights.", "Goodbye."])
            self.brain.submit.assert_not_called()
            self.app.on_heard("Stop dictation.", True)
            self.assertEqual((self.app.dictation, self.app.panel.last_reply()), (None, "I've stopped writing."))
            self.app.on_heard("Jarvis, take dictation.", True)
            self.app.on_heard("Jarvis, what time is it?", True)  # his name: this is for him
            self.assertEqual((self.app.dictation, self.brain.submit.call_count), (None, 1))
            self.app.on_heard("Jarvis, take dictation.", True)
            self.app.on_voice_state("waiting")  # it was quiet for long
            self.assertIn("quiet", self.app.panel.last_reply())
            self.app.on_heard("Jarvis, take dictation.", True)
            self.app.stop()
            written.stop.assert_called_with(True)
            self.assertIsNone(self.app.dictation)
            self.app.on_heard("Jarvis, take dictation.", True)
            self.app.on_heard("All right, that will be all.", True)  # without a word
            self.assertIsNone(self.app.dictation)
            self.assertNotIn("stopped", self.app.panel.last_reply())
            self.app.on_heard("Jarvis, take dictation.", True)
            win.locked.return_value = True
            self.app.on_heard("My password is", True)
            win.locked.return_value = False
            self.assertIsNone(self.app.dictation)
            risky.return_value = True
            self.app.on_heard("Jarvis, take dictation.", True)
            self.assertIsNone(self.app.dictation)
            risky.return_value, self.app.settings.in_public = False, True
            self.app.on_heard("Jarvis, take dictation.", True)
            self.assertIsNone(self.app.dictation)
        self.assertEqual(written.hear.call_count, 2)

    def test_settings_show_what_he_wears(self):
        self.start()
        self.app.open_settings()
        dialog = self.app.dialog
        dialog.pet_outfit.setCurrentIndex(dialog.pet_outfit.findData("bow"))
        self.assertEqual(self.app.pet.finish.wears, "bow")  # he tries it on
        self.assertEqual(Settings.load().pet_outfit, "collar")
        dialog.pet_finish.choose("mark")
        self.assertFalse(dialog.form.isRowVisible(dialog.pet_outfit))  # a robot wears nothing
        dialog.pet_finish.choose("onyx")
        self.assertTrue(dialog.form.isRowVisible(dialog.pet_outfit))
        with mock.patch.object(app_module.sys.modules["jarvis.settings_ui"], "startup", mock.Mock(is_on=lambda: False)):
            dialog._save()
        self.assertEqual((Settings.load().pet_outfit, Settings.load().pet_finish), ("bow", "onyx"))

    def test_goes_where_he_is_sent_without_taking_the_keyboard(self):
        self.start()
        self.app._show_pet()
        for name, (across, down) in (("top_left", (0, 0)), ("bottom", (0.5, 1)), ("right", (1, 0.5))):
            self.app.on_appearance({"place": name})
            area, at = self.app.pet.screen().availableGeometry(), self.app.pet.geometry().center()
            self.assertLess(abs(at.x() - area.left() - across * area.width()), 80, name)
            self.assertLess(abs(at.y() - area.top() - down * area.height()), 80, name)
            self.assertEqual(Settings.load().pet_place[1:], [across, down])
        self.app.on_voice_state("called")
        with mock.patch.object(win, "is_own_window", return_value=False):
            self.app.on_appearance({"shape": "bar"})
        self.assertTrue(self.app.panel.isVisible())
        win.focus.assert_not_called()

    def test_leaves_when_he_isnt_to_stay(self):
        self.start()
        self.app._show_pet()
        self.app.settings.pet_stays = False
        self.app.on_settings_saved()
        self.assertEqual(self.seen(), (False, False, False))

    def test_turning_listening_on_ends_the_hour(self):
        self.start()
        self.app.toggle_rest()
        self.app.toggle_always_listen()
        self.app.voice.start.assert_not_called()
        self.app.toggle_always_listen()
        self.app.voice.start.assert_called()

    def test_a_new_place_is_kept(self):
        self.start()
        self.app._show_pet()
        at = self.app.pet.geometry().center()
        drag(self.app.pet, at, at + QPoint(-200, -100))
        self.assertEqual(Settings.load().pet_place, self.app.pet.place())

    def test_trouble_is_no_reason_for_joy(self):
        self.start()
        self.app._show_pet()
        joy = self.app.pet.rejoice = mock.Mock()
        self.app.on_busy(True)
        self.app.on_error("That didn't work.")
        self.app.on_busy(False)
        joy.assert_not_called()
        self.app.on_busy(True)
        self.app.on_busy(False)
        joy.assert_called_once()

    def test_empty_parts_of_the_windows_let_clicks_through(self):
        self.start()
        self.app._show_pet()
        let = mock.Mock()
        with mock.patch.object(win, "set_click_through", let):
            for at, through in ((self.app.pet.pos() + QPoint(1, 1), True), (self.app.pet.solid().center(), False),
                                (QPoint(-500, -500), False)):
                with mock.patch.object(app_module.QCursor, "pos", return_value=at):
                    self.app._let_clicks_through()
                self.assertEqual(let.call_args.args[1], through)
            let.reset_mock()
            let.side_effect = OSError("the app is busy")  # once, while Jarvis clicks
            with self.assertRaises(OSError):
                with app_module._ClickThrough(1, 2):
                    pass
            self.assertEqual(app_module._ClickThrough.active, 0)


class SettingsTest(unittest.TestCase):
    def test_nonsense_in_the_file(self):
        config.SETTINGS_FILE.write_text('{"shape": "cat", "pet_finish": 5, "pet_size": null, "pet_outfit": "crown", "pet_place": "x", "bar_place": [1, 2]}')
        s = Settings.load()
        self.assertEqual((s.shape, s.pet_finish, s.pet_size, s.pet_outfit, s.pet_place, s.bar_place),
                         (Settings.shape, "cream", "medium", "collar", [], []))


if __name__ == "__main__":
    unittest.main()
