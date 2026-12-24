"""The computer Jarvis operates: screenshots, mouse, keyboard, opening apps.

Coordinates coming from the model are pixels in the last screenshot of the
current display. This file is provider-neutral, so another AI can drive it too.
"""

import base64
import difflib
import io
import json
import math
import os
import re
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from PIL import Image, ImageGrab

from . import win
from .here import MAC, here

# About 1280x720 to 1366x768 is the sweet spot for click accuracy, speed and cost.
SHOT_PIXELS = 1366 * 768
MOVE_SECONDS = {"deliberate": 0.65, "balanced": 0.22, "fast": 0.0}
SETTLE_SECONDS = {"deliberate": 0.7, "balanced": 0.4, "fast": 0.25}
STILL_SECONDS = 0.12  # nothing moved for this long, after something did: the app has reacted
MOVING_SECONDS = 1.1  # how long to wait for something that keeps moving, such as a page that slides in
USER_IDLE_SECONDS = 0.8

TERMINALS = {
    "cmd.exe", "powershell.exe", "pwsh.exe", "windowsterminal.exe", "conhost.exe",
    "openconsole.exe", "wsl.exe", "bash.exe", "mintty.exe", "regedit.exe",
    # and on a Mac, where Script Editor runs commands too
    "com.apple.terminal", "com.googlecode.iterm2", "dev.warp.warp-stable", "com.mitchellh.ghostty", "net.kovidgoyal.kitty",
    "org.alacritty", "io.alacritty", "com.github.wez.wezterm", "co.zeit.hyper", "org.tabby", "com.raphaelamorim.rio",
    "com.apple.scripteditor2",
}


def changed(before: np.ndarray, after: np.ndarray) -> bool:
    """Whether more than a blinking cursor or a clock is different."""
    if before.shape != after.shape:
        return True
    return float((np.abs(before.astype(np.int16) - after).max(axis=2) > 24).mean()) > 0.0008


def glance(box: tuple[int, int, int, int], across: int = 0) -> "np.ndarray | None":
    """This part of the screen, small and quick, to see whether something has changed there. `across`: how many pixels wide."""
    if MAC:
        from . import mac_screen as eyes
    else:
        eyes = win
    return eyes.glance(box, across or eyes.GLANCE)


def sharp(box: tuple[int, int, int, int]) -> str:
    """This part of the screen as the AI gets it: no larger than a screenshot of a whole display."""
    width, height = box[2] - box[0], box[3] - box[1]
    scale = min(1.0, math.sqrt(SHOT_PIXELS / (width * height)))
    return Desktop._grab(box, (max(1, round(width * scale)), max(1, round(height * scale))))


def _jpeg(image: Image.Image) -> str:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "JPEG", quality=85, subsampling=0)
    return base64.standard_b64encode(buffer.getvalue()).decode("ascii")


class ActionError(Exception):
    """An action could not be done. The message goes back to the model."""


class UserTookOver(ActionError):
    """The person moved the mouse while Jarvis was acting."""


class _MovedAway(UserTookOver):
    """In the last moment before a click."""


class Stopped(Exception):
    """The person pressed Stop."""


class Desktop:
    _restless = False  # something on the screen moves all the time, such as a video, so there is no point in waiting for it

    def __init__(self) -> None:
        self.speed = "balanced"
        self.cancel = threading.Event()
        self.panel_hwnd = self.pet_hwnd = self.lens_hwnd = 0
        self.last_user_window = 0  # last focused window that isn't Jarvis itself
        self.injected_escape_at = 0.0
        self.display_index = 0
        self._expected: tuple[int, int] | None = None
        self._window_at_shot = 0
        self._before: np.ndarray | None = None  # a small picture from just before an action
        self._apps: dict[str, str] = {}
        self._pressed = False  # the AI holds the mouse button down, for a drag in several steps
        threading.Thread(target=self._load_apps, daemon=True).start()

    # --- displays and screenshots -------------------------------------------

    @property
    def display(self) -> win.Monitor:
        screens = win.monitors()
        if not screens:
            raise ActionError("No display is available. The " + here("PC", "Mac") + " may be locked.")
        return screens[min(self.display_index, len(screens) - 1)]

    def shot_size(self, display: win.Monitor | None = None) -> tuple[int, int]:
        d = display or self.display
        scale = min(1.0, math.sqrt(SHOT_PIXELS / (d.width * d.height)))
        return max(1, round(d.width * scale)), max(1, round(d.height * scale))

    def follow_active_window(self) -> None:
        """Look at whichever display the person is working on."""
        center = win.window_center(self._target_window())
        for i, monitor in enumerate(win.monitors()):
            if center and monitor.contains(*center):
                self.display_index = i

    def describe(self) -> str:
        screens = win.monitors()
        title = win.window_title(self._target_window()) or "none"
        text = f"Local time: {datetime.now():%A %d %B %Y, %H:%M}. Active window: {title!r}."
        if not screens:
            text += " Every display is off or locked, so the picture is black, and you can't see or use anything on the screen."
        if len(screens) > 1:
            listing = ", ".join(
                f"{i + 1} ({m.width}x{m.height}{', primary' if m.primary else ''})" for i, m in enumerate(screens)
            )
            text += f" You are seeing display {self.display_index + 1}. Displays: {listing}."
        return text

    def screenshot(self) -> str:
        d = self.display
        self._window_at_shot = win.foreground()
        return self._grab((d.left, d.top, d.left + d.width, d.top + d.height), self.shot_size())

    def first_look(self) -> str:
        """The screen at the start of a task. Black while every display is off, for not every question is about the screen."""
        if win.monitors():
            try:
                return self.screenshot()
            except ActionError:
                if win.monitors():  # it hasn't just gone off
                    raise
        return _jpeg(Image.new("RGB", (640, 416)))

    def zoom(self, region) -> str:
        if not isinstance(region, (list, tuple)) or len(region) != 4:
            raise ActionError("region must be [x0, y0, x1, y1]")
        x0, y0 = self._to_screen(region[:2], edge=True)
        x1, y1 = self._to_screen(region[2:], edge=True)
        if x1 - x0 < 2 or y1 - y0 < 2:
            raise ActionError("region is empty")
        width, height = self.shot_size()
        scale = min(width / (x1 - x0), height / (y1 - y0))
        size = max(1, round((x1 - x0) * scale)), max(1, round((y1 - y0) * scale))
        return self._grab((x0, y0, x1, y1), size)

    def part(self, number: int, region=None) -> tuple[win.Monitor, tuple[int, int, int, int]]:
        """That display, and where on the screen this region of its screenshot is, or all of it."""
        screens = win.monitors()
        if not 1 <= number <= len(screens):
            raise ActionError(f"There are {len(screens)} displays.")
        d = screens[number - 1]
        if region is None:
            return d, (d.left, d.top, d.left + d.width, d.top + d.height)
        try:
            x0, y0, x1, y1 = (float(v) for v in region)
        except (TypeError, ValueError):
            raise ActionError("the area must be [x0, y0, x1, y1]") from None
        width, height = self.shot_size(d)
        across, down = ([min(max(v / length, 0.0), 1.0) for v in sorted(ends)] for ends, length in (((x0, x1), width), ((y0, y1), height)))
        return d, (d.left + round(across[0] * d.width), d.top + round(down[0] * d.height),
                   d.left + round(across[1] * d.width), d.top + round(down[1] * d.height))

    @staticmethod
    def _look(box) -> Image.Image:
        try:
            if MAC:
                from .mac_screen import picture

                return picture(box)
            return ImageGrab.grab(box, all_screens=True)
        except OSError as err:
            if MAC and not win.allowed(win.SCREEN):
                raise ActionError(win.NO_SCREEN) from err
            raise ActionError("Could not capture the screen. The " + here("PC", "Mac") + " may be locked.") from err

    @classmethod
    def _grab(cls, box, size) -> str:
        image = cls._look(box)
        if image.size != size:
            image = image.resize(size, Image.Resampling.LANCZOS)
        return _jpeg(image)

    def _to_screen(self, point, edge: bool = False) -> tuple[int, int]:
        width, height = self.shot_size()
        try:
            x, y = (float(v) for v in point)
        except (TypeError, ValueError):
            raise ActionError(f"{point!r} is not an [x, y] coordinate") from None
        limit = 1 if edge else 0  # a region's far edge may equal the screen size
        if not (0 <= x < width + limit and 0 <= y < height + limit):
            raise ActionError(f"[{x:g}, {y:g}] is outside the {width}x{height} screenshot")
        d = self.display
        return d.left + round(x * d.width / width), d.top + round(y * d.height / height)

    def _to_shot(self, x: int, y: int) -> tuple[int, int]:
        d, (width, height) = self.display, self.shot_size()
        return round((x - d.left) * width / d.width), round((y - d.top) * height / d.height)

    # --- sharing control with the person --------------------------------------

    def begin(self) -> None:
        """Start of a task: put focus back where the person was working."""
        self.cancel.clear()
        self._expected = None
        self._return_focus()
        self.follow_active_window()

    def before_batch(self) -> None:
        """The person always has priority: wait until they let go of the mouse."""
        if self._user_moved():
            self._wait_for_idle_mouse()
            if win.foreground() != self._window_at_shot:
                raise UserTookOver("The user used the computer in the meantime. Check the new screenshot.")
        self._before = self._glance()

    def _glance(self) -> "np.ndarray | None":
        d = self.display
        return glance((d.left, d.top, d.left + d.width, d.top + d.height))

    def settle(self) -> None:
        """Wait for the app to react: no longer than it takes, and longer if it still moves."""
        started, usual = time.monotonic(), SETTLE_SECONDS[self.speed]
        longest = usual if self._restless else max(usual, MOVING_SECONDS)
        before, self._before = self._before, None
        last = before if before is None else self._glance()
        if last is None:
            return self.sleep(usual)
        reacted, still_since = changed(before, last), started
        while True:
            self.sleep(0.04)
            seen, now = self._glance(), time.monotonic()
            if seen is None:
                return self.sleep(max(0.0, usual - (now - started)))
            if changed(last, seen):
                reacted, still_since = True, now
            last = seen
            still = now - still_since >= STILL_SECONDS and now - started >= usual / 2  # a button lights up before its page comes
            if still and (reacted or now - started >= usual) or now - started >= longest:
                self._restless = not still
                return

    def sleep(self, seconds: float) -> None:
        if self.cancel.wait(seconds):
            raise Stopped

    def _user_moved(self) -> bool:
        if self._expected is None:
            return False
        x, y = win.cursor()
        return abs(x - self._expected[0]) > 6 or abs(y - self._expected[1]) > 6

    def _check(self) -> None:
        if self.cancel.is_set():
            raise Stopped
        if self._user_moved():
            self._wait_for_idle_mouse()
            raise UserTookOver("The user moved the mouse and took over. Check the new screenshot before continuing.")

    def _wait_for_idle_mouse(self) -> None:
        last, since = win.cursor(), time.monotonic()
        while time.monotonic() - since < USER_IDLE_SECONDS:
            self.sleep(0.05)
            now = win.cursor()
            if now != last or win.key_is_down(win.VK_LBUTTON):
                last, since = now, time.monotonic()
        self._expected = last

    def _target_window(self) -> int:
        current = win.foreground()
        return self.last_user_window if win.is_own_window(current) or not current else current

    def _return_focus(self) -> None:
        if win.is_own_window(win.foreground()):
            win.focus(self.last_user_window)
            time.sleep(0.08)

    def is_risky_input(self) -> bool:
        """True when typing would go to a command line, the Run box or the registry."""
        hwnd = self._target_window()
        if win.process_name(hwnd) in TERMINALS:
            return True
        return win.window_class(hwnd) == "#32770" and win.window_title(hwnd) == "Run"

    # --- actions ----------------------------------------------------------------

    def act(self, name: str, args: dict) -> str | None:
        """Run one action. Returns text for the model, or None for a plain OK."""
        self._check()
        method = getattr(self, f"_do_{name}", None)
        if method is None:
            raise ActionError(f"{name} is not supported")
        try:
            return method(args)
        except _MovedAway:
            self._wait_for_idle_mouse()  # not earlier: the click has already made his panel deaf to the mouse
            raise
        except (KeyError, TypeError, ValueError, OSError) as err:
            raise ActionError(f"{name} failed: {err}") from err

    def _move(self, x: int, y: int) -> None:
        start = win.cursor()
        distance = math.dist(start, (x, y))
        seconds = MOVE_SECONDS[self.speed] * min(1.0, 0.35 + distance / 900)
        steps = int(seconds / 0.012)
        self._expected = start
        for i in range(1, steps):
            t = i / steps
            eased = t * t * (3 - 2 * t)
            here = round(start[0] + (x - start[0]) * eased), round(start[1] + (y - start[1]) * eased)
            win.set_cursor(*here)
            self._expected = here
            self.sleep(0.012)
            self._check()
        win.set_cursor(x, y)
        self._expected = (x, y)

    def _goto(self, args: dict, key: str = "coordinate") -> None:
        if args.get(key) is not None:
            self._move(*self._to_screen(args[key]))
            self.sleep(0.03)

    def _still_there(self) -> None:
        """Right before pressing. A touch of the mouse in this moment would make it a click on something else."""
        if self.cancel.is_set():
            raise Stopped
        if self._user_moved():
            raise _MovedAway("The user moved the mouse just before the click, so nothing was clicked. Check the new screenshot.")

    def _click(self, args: dict, button: str = "left", count: int = 1) -> None:
        modifiers = win.parse_combo(args["text"]) if args.get("text") else []
        self._goto(args)
        with self._through_panel():
            self._still_there()
            win.keys_down(modifiers)
            try:
                for i in range(count):
                    if i:
                        time.sleep(0.06)
                    win.button(button, True)
                    time.sleep(0.02)
                    win.button(button, False)
            finally:
                win.keys_up(modifiers)
            time.sleep(0.03)

    def _through_panel(self):
        """Jarvis's panel is invisible in screenshots, so clicks must pass through it."""
        return _ClickThrough(self.panel_hwnd, self.pet_hwnd, self.lens_hwnd)

    def _do_left_click(self, a): self._click(a)
    def _do_right_click(self, a): self._click(a, "right")
    def _do_middle_click(self, a): self._click(a, "middle")
    def _do_double_click(self, a): self._click(a, count=2)
    def _do_triple_click(self, a): self._click(a, count=3)

    def _do_mouse_move(self, a):
        self._move(*self._to_screen(a["coordinate"]))

    def _do_left_click_drag(self, a):
        end = self._to_screen(a["coordinate"])
        modifiers = win.parse_combo(a["text"]) if a.get("text") else []
        self._goto(a, "start_coordinate")
        with self._through_panel():
            self._still_there()
            win.keys_down(modifiers)
            win.button("left", True)
            try:
                self.sleep(0.08)
                self._move(*end)
                self.sleep(0.08)
            finally:
                win.button("left", False)
                win.keys_up(modifiers)

    def _do_left_mouse_down(self, a):
        with self._through_panel():
            self._pressed = True
            win.button("left", True)

    def _do_left_mouse_up(self, a):
        with self._through_panel():
            win.button("left", False)
            self._pressed = False

    def let_go(self) -> None:
        """At the end of a task, also one that was stopped in the middle of a drag."""
        if self._pressed:
            self._do_left_mouse_up({})

    def _do_cursor_position(self, a):
        x, y = self._to_shot(*win.cursor())
        return f"X={x},Y={y}"

    def _do_scroll(self, a):
        amount = int(a.get("scroll_amount", 3))
        if not 0 < amount <= 50:
            raise ActionError("scroll_amount must be between 1 and 50")
        direction = a["scroll_direction"]
        if direction not in ("up", "down", "left", "right"):
            raise ActionError("scroll_direction must be up, down, left or right")
        modifiers = win.parse_combo(a["text"]) if a.get("text") else []
        self._goto(a)
        step = 1 if direction in ("up", "right") else -1
        with self._through_panel():
            win.keys_down(modifiers)
            try:
                for _ in range(amount):
                    win.wheel(step, horizontal=direction in ("left", "right"))
                    self.sleep(0.015)
            finally:
                win.keys_up(modifiers)

    def _do_type(self, a):
        text = str(a["text"]).replace("\r\n", "\n")
        self._return_focus()
        for i, char in enumerate(text):
            if i % 10 == 0:
                self._check()
            win.type_char(char)
            time.sleep(0.004)

    def _do_key(self, a):
        repeat = int(a.get("repeat") or 1)
        if not 1 <= repeat <= 100:
            raise ActionError("repeat must be between 1 and 100")
        text = re.sub(r"(?<=\w)\s*\+\s*(?=\w)", "+", str(a["text"]))  # "ctrl + c" -> "ctrl+c"
        combos = [win.parse_combo(part) for part in text.split()]
        if not combos:
            raise ActionError("text must name a key")
        self._return_focus()
        for _ in range(repeat):
            for codes in combos:
                self._check()
                if win.VK_ESCAPE in codes:
                    self.injected_escape_at = time.monotonic()
                win.press(codes)
                self.sleep(0.03)

    def _do_hold_key(self, a):
        seconds = float(a["duration"])
        if not 0 < seconds <= 15:
            raise ActionError("duration must be 15 seconds or less")
        codes = win.parse_combo(a["text"])
        self._return_focus()
        if win.VK_ESCAPE in codes:
            self.injected_escape_at = time.monotonic() + seconds
        win.keys_down(codes)
        try:
            self.sleep(seconds)
        finally:
            win.keys_up(codes)

    def _do_wait(self, a):
        seconds = float(a["duration"])
        if not 0 <= seconds <= 30:
            raise ActionError("duration must be 30 seconds or less")
        self.sleep(seconds)

    # --- shortcuts that save many clicks ----------------------------------------

    def _load_apps(self) -> None:
        if MAC:
            self._apps = win.installed_apps()
            return
        command = (
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"
        )
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW,
            )
            entries = json.loads(result.stdout.decode("utf-8-sig"))
            entries = entries if isinstance(entries, list) else [entries]
            self._apps = {e["Name"]: e["AppID"] for e in entries}
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            self._apps = {}  # Jarvis can still use the Start menu by hand

    def find_app(self, name: str) -> str:
        """Best match among the installed apps for a spoken app name. One may have been installed since he looked."""
        try:
            return self._find_app(name)
        except ActionError:
            looking = threading.Thread(target=self._load_apps, daemon=True)  # on Windows it can take a while, and Stop must end that
            looking.start()
            looking.join(0.1)
            while looking.is_alive():
                self.sleep(0.05)
            return self._find_app(name)

    def _find_app(self, name: str) -> str:
        if not self._apps:
            raise ActionError("The app list isn't available. Use " + here("the Start menu", "Spotlight") + " instead.")
        wanted = name.strip().lower()
        names = sorted(self._apps, key=len)
        for test in (str.__eq__, str.startswith, str.__contains__):
            for candidate in names:
                if wanted and test(candidate.lower(), wanted):
                    return candidate
        close = difflib.get_close_matches(name, names, n=5, cutoff=0.5)
        hint = f" Similar: {', '.join(close)}." if close else ""
        raise ActionError(f"No installed app is called {name!r}.{hint}")

    def app_called(self, name: str) -> str | None:
        """The installed app with exactly this name, or the only one that ends with it: "Chrome" is Google Chrome."""
        wanted = name.strip().lower()
        for app in self._apps:
            if app.lower() == wanted:
                return app
        near = [app for app in self._apps if re.search(rf"\b{re.escape(wanted)}(?: [\d.]+)?$", app.lower())]  # "Photoshop 2026"
        return near[0] if len(near) == 1 and len(wanted) > 2 else None

    def save_picture(self) -> str:
        """What is on the screen, as a file in the Pictures folder, in full size."""
        d = self.display
        name = f"Screenshot {datetime.now():%Y-%m-%d at %H.%M.%S}"
        folder = Path.home() / "Pictures" if MAC else win.folder("Pictures")
        folder.mkdir(exist_ok=True)
        self._look((d.left, d.top, d.left + d.width, d.top + d.height)).save(folder / f"{name}.png")
        return name

    def open_app(self, name: str, wait: float = 1.2) -> str:
        self._check()
        match = self.find_app(name)
        self._check()
        if MAC:
            win.open_app(self._apps[match])
        else:
            os.startfile(f"shell:AppsFolder\\{self._apps[match]}")
        self.sleep(wait)
        return f"Opened {match}."

    def open_folder(self, name: str) -> None:
        """One of the person's own, such as Downloads."""
        self._check()
        folder = Path.home() / name if MAC else win.folder(name)
        if not folder.is_dir():
            raise ActionError(f"There is no {name} folder where it usually is.")
        win.open_url(folder.as_uri()) if MAC else os.startfile(folder)

    def open_url(self, url: str, wait: float = 1.5) -> str:
        self._check()
        url = url if "://" in url else f"https://{url}"
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ActionError("Only http and https web addresses can be opened.")
        win.open_url(url) if MAC else os.startfile(url)
        self.sleep(wait)
        return f"Opened {url} in the default browser."


class _ClickThrough:
    active = 0  # how many are open: the app doesn't touch this meanwhile

    def __init__(self, *hwnds: int) -> None:
        self.hwnds = [hwnd for hwnd in hwnds if hwnd]

    def __enter__(self) -> None:
        _ClickThrough.active += 1
        try:
            for hwnd in self.hwnds:
                win.set_click_through(hwnd, True)
        except BaseException:
            _ClickThrough.active -= 1  # __exit__ won't be called
            raise

    def __exit__(self, *_exc) -> None:
        try:
            for hwnd in self.hwnds:
                win.set_click_through(hwnd, False)
        finally:
            _ClickThrough.active -= 1
