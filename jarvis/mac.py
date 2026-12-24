"""What win.py does on Windows, for macOS: displays, windows, mouse, keyboard, permissions and the shortcut.

Loaded under the name `win` (see __init__.py), with the same functions, so that the other files need not know.

Places on the screen are in points from the top left of the main display, which is also what Qt uses. A Retina display
has two pixels per point, but only mac_screen.py has to know that.

A window is a number, as on Windows: the window server's own number for the windows of other apps, Qt's `winId` for
Jarvis's, and minus the process number for an app that is in front without any window.
"""

import ctypes
import os
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import AppKit
import objc
import Quartz
from ApplicationServices import (
    AXIsProcessTrustedWithOptions, AXUIElementCopyAttributeValue, AXUIElementCreateApplication, kAXTrustedCheckOptionPrompt,
)
from Foundation import NSAppleEventManager, NSNotificationCenter, NSObject, NSProcessInfo, NSThread
from PyObjCTools import AppHelper
from PySide6.QtCore import QCoreApplication

carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
Ref = ctypes.c_void_p

os.environ["QT_MAC_SET_RAISE_PROCESS"] = "0"  # or Qt would take the keyboard from other apps whenever the panel shows

VK_ESCAPE = 53
VK_LBUTTON = -1  # not a key here, but `key_is_down` knows it


_looking_up = threading.RLock()


def one_at_a_time() -> None:
    """macOS's functions are looked up at their first use, and two threads doing that at once make one of them fail."""

    def locked(module, look_up):
        def get(name: str):
            with _looking_up:
                known = vars(module)
                return known[name] if name in known else look_up(name)

        get.locked = True
        return get

    for module in list(sys.modules.values()):
        look_up = getattr(module, "__dict__", {}).get("__getattr__")
        if getattr(look_up, "__module__", "") == "objc._lazyimport" and not hasattr(look_up, "locked"):
            module.__getattr__ = locked(module, look_up)


one_at_a_time()


def on_main(work, seconds: float = 2.0):
    """Windows and keyboard layouts may only be touched from the main thread. Waits for the result."""
    if NSThread.isMainThread():
        return work()
    done, result = threading.Event(), []

    def run() -> None:
        try:
            result.append((work(), None))
        except Exception as err:
            result.append((None, err))
        done.set()

    AppHelper.callAfter(run)
    if not done.wait(seconds):
        raise OSError("Jarvis's window did not answer in time.")
    value, error = result[0]
    if error:
        raise error
    return value


# --- displays ---------------------------------------------------------------

@dataclass(frozen=True)
class Monitor:
    left: int
    top: int
    width: int
    height: int
    primary: bool

    def contains(self, x: int, y: int) -> bool:
        return self.left <= x < self.left + self.width and self.top <= y < self.top + self.height


def make_dpi_aware() -> None:
    """Nothing to do: points are the same everywhere."""


def pixel_ratio(_screen) -> float:
    """How many of the units used here go into one of Qt's. On Windows, that depends on the display."""
    return 1.0


def monitors() -> list[Monitor]:
    """All displays, primary first, then left to right."""
    _error, displays, _count = Quartz.CGGetActiveDisplayList(16, None, None)
    found = []
    for display in displays or ():
        if Quartz.CGDisplayMirrorsDisplay(display):
            continue  # shows the same as another one
        (x, y), (width, height) = Quartz.CGDisplayBounds(display)
        found.append(Monitor(round(x), round(y), round(width), round(height), bool(Quartz.CGDisplayIsMain(display))))
    return sorted(found, key=lambda m: (not m.primary, m.left, m.top))


_activity = None


def full_speed() -> bool:
    """Keep macOS from slowing this program down (App Nap) while another app is in front. Also what else Jarvis
    needs once, at the start: no icon in the Dock, and word of which of his windows has the keyboard."""
    global _activity
    if _activity is None:
        _activity = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
            AppKit.NSActivityUserInitiatedAllowingIdleSystemSleep | AppKit.NSActivityLatencyCritical, "Listening for his name")
        if AppKit.NSApp():
            AppKit.NSApp().setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
        _watch_keyboard()
    return True


_awake = None


def stay_awake(wanted: bool) -> None:
    """Whether the Mac may go to sleep by itself. The screen still goes off, and closing the lid always works."""
    global _awake
    if wanted and _awake is None:
        _awake = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
            AppKit.NSActivityIdleSystemSleepDisabled, "A timer of Jarvis is about to ring")
    elif not wanted and _awake is not None:
        NSProcessInfo.processInfo().endActivity_(_awake)
        _awake = None


def animations_on() -> bool:
    """The opposite of "Reduce motion" in System Settings."""
    return not AppKit.NSWorkspace.sharedWorkspace().accessibilityDisplayShouldReduceMotion()


# --- Jarvis's own windows -----------------------------------------------------

_hidden: set[int] = set()  # window numbers that no screenshot may show
_keyboard = 0  # which of Jarvis's windows the keyboard types into


def _own(hwnd: int):
    """The macOS window behind one of Qt's window numbers."""
    if hwnd > 0xFFFFFFFF:  # an address, so not a number of the window server
        for window in AppKit.NSApp().windows() if AppKit.NSApp() else ():
            view = window.contentView()
            if view is not None and objc.pyobjc_id(view) == hwnd:
                return window
        return objc.objc_object(c_void_p=hwnd).window()
    return None


class _Keyboard(NSObject):
    def gained_(self, note) -> None:
        global _keyboard
        view = note.object().contentView()
        _keyboard = objc.pyobjc_id(view) if view is not None else 0

    def lost_(self, _note) -> None:
        global _keyboard
        _keyboard = 0


_watching = None


def _watch_keyboard() -> None:
    global _watching
    if _watching is None:
        _watching = _Keyboard.alloc().init()
        center = NSNotificationCenter.defaultCenter()
        for method, name in (("gained:", AppKit.NSWindowDidBecomeKeyNotification), ("lost:", AppKit.NSWindowDidResignKeyNotification)):
            center.addObserver_selector_name_object_(_watching, method, name, None)


def hide_from_capture(hwnd: int) -> bool:
    """Keep a window visible to the user but absent from Jarvis's own screenshots (see mac_screen.py).

    These are also the windows that float over everything, so here they get what that takes on a Mac: they show on every
    desktop and over full-screen apps, and stay when another app comes to the front.
    """
    def dress() -> bool:
        window = _own(hwnd)
        if window is None:
            return False
        _hidden.add(window.windowNumber())
        window.setSharingType_(AppKit.NSWindowSharingNone)
        window.setCollectionBehavior_(
            AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
            | AppKit.NSWindowCollectionBehaviorStationary | AppKit.NSWindowCollectionBehaviorIgnoresCycle)
        window.setLevel_(max(window.level(), AppKit.NSStatusWindowLevel))
        if window.isKindOfClass_(AppKit.NSPanel):
            window.setHidesOnDeactivate_(False)
        return True

    return bool(on_main(dress))


def hidden_windows() -> set[int]:
    return _hidden


def set_click_through(hwnd: int, enabled: bool, wait: bool = True) -> None:
    def change() -> bool:
        window = _own(hwnd)
        if window is None or window.ignoresMouseEvents() == enabled:
            return False
        window.setIgnoresMouseEvents_(enabled)
        return True

    if on_main(change) and enabled and wait:
        time.sleep(0.03)  # until the window server knows


def blend_title_bar(hwnd: int, color, dark: bool) -> None:
    """The title bar takes the page's colour (a QColor), so the window is one surface."""
    window = _own(hwnd)
    if window is None:
        return
    window.setTitlebarAppearsTransparent_(True)
    window.setBackgroundColor_(AppKit.NSColor.colorWithSRGBRed_green_blue_alpha_(*color.getRgbF()[:3], 1))
    name = AppKit.NSAppearanceNameDarkAqua if dark else AppKit.NSAppearanceNameAqua
    window.setAppearance_(AppKit.NSAppearance.appearanceNamed_(name))


# --- windows ----------------------------------------------------------------

@dataclass(frozen=True)
class _Window:
    pid: int
    title: str
    app: str
    bounds: tuple[float, float, float, float]


_windows: dict[int, _Window] = {}  # as last seen
_front: tuple[int, int, float] = 0, 0, 0.0  # process, window, when that was looked up


def _look(options: int, about: int = 0) -> list[int]:
    """Notes down ordinary windows and returns their numbers, front to back."""
    numbers = []
    for info in Quartz.CGWindowListCopyWindowInfo(options, about) or ():
        if info.get("kCGWindowLayer", 0) == 0 and info.get("kCGWindowAlpha", 1) > 0:
            number, box = int(info["kCGWindowNumber"]), info["kCGWindowBounds"]
            if box["Width"] < 40 or box["Height"] < 40:
                continue  # helpers that nobody sees
            _windows[number] = _Window(int(info["kCGWindowOwnerPID"]), str(info.get("kCGWindowName") or ""),
                                       str(info.get("kCGWindowOwnerName") or ""),
                                       (box["X"], box["Y"], box["Width"], box["Height"]))
            numbers.append(number)
    return numbers


def foreground() -> int:
    """Asked many times a second, so the list of windows is only fetched again after a moment or in another app."""
    global _front
    if _keyboard:
        return _keyboard
    app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    pid = app.processIdentifier() if app else 0
    if pid <= 0:
        return 0
    now = time.monotonic()
    if _front[0] != pid or now - _front[2] > 0.25:
        if len(_windows) > 500:
            _windows.clear()
        numbers = _look(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements)
        _front = pid, next((n for n in numbers if _windows[n].pid == pid), -pid), now
    return _front[1]


def _info(hwnd: int) -> _Window | None:
    if hwnd > 0 and hwnd not in _windows:
        _look(Quartz.kCGWindowListOptionIncludingWindow, hwnd & 0xFFFFFFFF)
    return _windows.get(hwnd)


def window_pid(hwnd: int) -> int:
    if hwnd < 0:
        return -hwnd
    if hwnd > 0xFFFFFFFF:
        return os.getpid()
    info = _info(hwnd) if hwnd else None
    return info.pid if info else 0


def is_own_window(hwnd: int) -> bool:
    return bool(hwnd) and window_pid(hwnd) == os.getpid()


def _app(hwnd: int):
    pid = window_pid(hwnd)
    return AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid) if pid else None


def window_title(hwnd: int) -> str:
    """With the app's name, which Windows programs put in the title themselves."""
    app = _app(hwnd)
    if app is None:
        return ""
    info = _info(hwnd) if hwnd > 0 else None
    name, title = str(app.localizedName() or ""), info.title if info else ""
    if not title:
        element = AXUIElementCreateApplication(app.processIdentifier())
        error, window = AXUIElementCopyAttributeValue(element, "AXFocusedWindow", None)
        if not error and window is not None:
            error, title = AXUIElementCopyAttributeValue(window, "AXTitle", None)
            title = "" if error else str(title or "")
    return f"{title} – {name}"[:256] if title and title != name else name


def process_name(hwnd: int) -> str:
    """The app's bundle identifier, such as com.apple.terminal."""
    app = _app(hwnd)
    return str(app.bundleIdentifier() or app.localizedName() or "").lower() if app else ""


window_class = process_name  # Windows needs both. Here the app says it all


def window_center(hwnd: int) -> tuple[int, int] | None:
    if 0 < hwnd <= 0xFFFFFFFF:
        _look(Quartz.kCGWindowListOptionIncludingWindow, hwnd)  # it may have been moved
    info = _windows.get(hwnd)
    if info is None:
        return None
    x, y, width, height = info.bounds
    return round(x + width / 2), round(y + height / 2)


def focus(hwnd: int) -> None:
    if hwnd > 0xFFFFFFFF:
        def take() -> None:
            window = _own(hwnd)
            if window is not None:
                AppKit.NSApp().activateIgnoringOtherApps_(True)
                window.makeKeyAndOrderFront_(None)
        on_main(take)
        return
    app = _app(hwnd) if hwnd else None
    if app is None:
        return

    def give() -> None:
        global _front
        _front = 0, 0, 0.0
        if AppKit.NSApp():
            AppKit.NSApp().yieldActivationToApplication_(app)
        app.activateWithOptions_(0)

    on_main(give)


# --- power ------------------------------------------------------------------------

_power = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
_power.IOPSGetTimeRemainingEstimate.restype = ctypes.c_double
PLUGGED_IN = -2.0  # kIOPSTimeRemainingUnlimited


def saving_power() -> bool:
    """On battery, with every screen off: nobody is using the Mac, and it should be able to go to sleep."""
    if _power.IOPSGetTimeRemainingEstimate() == PLUGGED_IN:
        return False
    _error, displays, _count = Quartz.CGGetOnlineDisplayList(16, None, None)
    return all(Quartz.CGDisplayIsAsleep(display) for display in displays or ())


def battery() -> tuple[int | None, bool]:
    """How full it is in percent, None without one, and whether it is plugged in."""
    done = subprocess.run(["/usr/bin/pmset", "-g", "batt"], capture_output=True, text=True, timeout=5).stdout
    percent = done.split("%")[0].split()[-1] if "%" in done else ""
    return (int(percent) if percent.isdigit() else None), "AC Power" in done


# --- sound and the lock ------------------------------------------------------------

def _tell_mac(script: str) -> str:
    done = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True, timeout=5)
    if done.returncode:
        raise OSError(done.stderr.strip()[:200])
    return done.stdout.strip()


def set_volume(percent: int) -> None:
    _tell_mac(f"set volume output volume {int(percent)}" + (" without output muted" if percent else ""))


def change_volume(by: int) -> int | None:
    """The new volume in percent. None when this sound device has no volume of its own."""
    now = _tell_mac("output volume of (get volume settings)")
    if not now.isdigit():
        return None
    set_volume(level := max(0, min(100, int(now) + by)))
    return level


def silence(on: bool) -> None:
    _tell_mac(f"set volume {'with' if on else 'without'} output muted")


def media_key(name: str) -> None:
    """The keys on the keyboard for music and videos, whichever app plays them."""
    code = {"play": 16, "next": 17, "previous": 18}[name]
    for state in (0xA, 0xB):  # down, up
        event = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            AppKit.NSEventTypeSystemDefined, (0, 0), state << 8, 0, 0, None, 8, code << 16 | state << 8, -1)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event.CGEvent())


def lock_screen() -> None:
    press(parse_combo("ctrl+cmd+q"))


def locked() -> bool:
    """Whether the screen is locked. Whoever talks then may be anyone."""
    about = Quartz.CGSessionCopyCurrentDictionary()
    return bool(about and about.get("CGSSessionScreenIsLocked"))


# --- how the computer is doing ----------------------------------------------------------

def _ask(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, timeout=8).stdout


def processor_load(seconds: float = 0.35) -> float:
    """How busy it is, in percent. `top` needs about a second for it."""
    idle = re.findall(r"([\d.]+)% idle", _ask("/usr/bin/top", "-l", "2", "-n", "0", "-s", "1"))
    if not idle:
        raise OSError("macOS didn't say how busy it is.")
    return max(0.0, min(100.0, 100 - float(idle[-1])))


def memory() -> tuple[float, int]:
    """How much of it is in use, in percent, and how many bytes there are."""
    free = re.search(r"free percentage: (\d+)%", _ask("/usr/bin/memory_pressure", "-Q"))
    if not free:
        raise OSError("macOS didn't say how much memory is free.")
    return 100.0 - int(free[1]), int(NSProcessInfo.processInfo().physicalMemory())


def touched() -> int:
    """A number that changes with every key and every click, also his own."""
    return sum(Quartz.CGEventSourceCounterForEventType(Quartz.kCGEventSourceStateCombinedSessionState, kind) for kind in (
        Quartz.kCGEventKeyDown, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventRightMouseDown))


def online() -> bool:
    """Whether there is a way out. Through a VPN that way often has no gateway, only an interface."""
    return "interface:" in _ask("/sbin/route", "-n", "get", "default")


def running_for() -> float:
    """Seconds since the Mac was started, also those it slept. (`systemUptime` leaves them out, which on a laptop is most of them.)"""
    return time.clock_gettime(time.CLOCK_MONOTONIC_RAW)


def heaviest(count: int = 5) -> list[tuple[str, int]]:
    """The apps that take the most memory, all helpers of one together: name and bytes."""
    total: dict[str, int] = {}
    for line in _ask("/bin/ps", "-axo", "rss=,comm=").splitlines():
        size, _space, path = line.strip().partition(" ")
        app = re.search(r"/([^/]+)\.app/", path)
        name = app[1] if app else path.strip().rpartition("/")[2]
        if size.isdigit() and name:
            total[name] = total.get(name, 0) + int(size) * 1024
    return sorted(total.items(), key=lambda entry: -entry[1])[:count]


def chime() -> None:
    """A short, soft sound of the system's own."""
    if sound := AppKit.NSSound.soundNamed_("Glass"):
        sound.play()


# --- permissions ----------------------------------------------------------------

SCREEN, CONTROL, MICROPHONE = "screen", "control", "microphone"
PRIVACY = "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_"
PANES = {SCREEN: "ScreenCapture", CONTROL: "Accessibility", MICROPHONE: "Microphone"}
NO_CONTROL = ("macOS doesn't let me use the mouse and keyboard yet. In the Mac's System Settings, open Privacy & Security, "
              "then Accessibility, and turn on Jarvis.")
NO_SCREEN = ("macOS doesn't let me see the screen yet. In the Mac's System Settings, open Privacy & Security, then "
             "Screen & System Audio Recording, and turn on Jarvis. Then quit me and open me again.")


def allowed(what: str) -> bool:
    if what == SCREEN:
        return bool(Quartz.CGPreflightScreenCaptureAccess())
    if what == CONTROL:
        return bool(AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: False}))
    from AVFoundation import AVCaptureDevice, AVMediaTypeAudio

    return AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeAudio) == 3


def missing() -> list[str]:
    return [what for what in PANES if not allowed(what)]


def ask_for(what: str) -> None:
    """Let macOS ask the person. It does so only once, so after that this opens the right page of System Settings."""
    if what == MICROPHONE:
        from AVFoundation import AVCaptureDevice, AVMediaTypeAudio

        if AVCaptureDevice.authorizationStatusForMediaType_(AVMediaTypeAudio) == 0:
            AVCaptureDevice.requestAccessForMediaType_completionHandler_(AVMediaTypeAudio, lambda _granted: None)
            return
    elif what == SCREEN:
        Quartz.CGRequestScreenCaptureAccess()
    else:
        AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
    open_url(PRIVACY + PANES[what])


def start_again() -> None:
    """macOS tells a program only at its next start that it may see the screen."""
    app = Path(__file__).resolve().parent.parent / "Jarvis.app"
    wait = 'while kill -0 "$0" 2>/dev/null; do sleep 0.2; done; exec /usr/bin/open "$1"'
    subprocess.Popen(["/bin/sh", "-c", wait, str(os.getpid()), str(app)], start_new_session=True)
    QCoreApplication.quit()


# --- mouse and keyboard -----------------------------------------------------

_source = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStatePrivate)  # what the person holds down doesn't mix in
_held: set[int] = set()  # modifiers that Jarvis holds down
_buttons: set[str] = set()
_clicked: tuple[float, tuple[float, float], str, int] = 0.0, (0.0, 0.0), "", 0


def _post(event, modifiers: bool = True) -> None:
    if not Quartz.CGPreflightPostEventAccess() and not allowed(CONTROL):  # macOS would drop it without a word
        raise OSError(NO_CONTROL)
    if modifiers:
        keep = Quartz.CGEventGetFlags(event) & (Quartz.kCGEventFlagMaskNumericPad | Quartz.kCGEventFlagMaskSecondaryFn)
        for code in _held:
            keep |= MODIFIER_FLAGS[code][0]
        Quartz.CGEventSetFlags(event, keep)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


def _where() -> tuple[float, float]:
    point = Quartz.CGEventGetLocation(Quartz.CGEventCreate(None))
    return point.x, point.y


def cursor() -> tuple[int, int]:
    x, y = _where()
    return int(x), int(y)


BUTTONS = {  # number, down, up, dragged
    "left": (0, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp, Quartz.kCGEventLeftMouseDragged),
    "right": (1, Quartz.kCGEventRightMouseDown, Quartz.kCGEventRightMouseUp, Quartz.kCGEventRightMouseDragged),
    "middle": (2, Quartz.kCGEventOtherMouseDown, Quartz.kCGEventOtherMouseUp, Quartz.kCGEventOtherMouseDragged),
}


def set_cursor(x: int, y: int) -> None:
    held = next(iter(_buttons), None)  # apps only follow a drag if it is called one
    number, kind = (BUTTONS[held][0], BUTTONS[held][3]) if held else (0, Quartz.kCGEventMouseMoved)
    _post(Quartz.CGEventCreateMouseEvent(_source, kind, (x + 0.5, y + 0.5), number))


def button(name: str, down: bool) -> None:
    """macOS wants to be told that a click is the second or third in a row."""
    global _clicked
    number, press_, release, _ = BUTTONS[name]
    at, now = _where(), time.monotonic()
    if down:
        when, place, which, count = _clicked
        again = which == name and now - when < 0.3 and abs(place[0] - at[0]) < 4 and abs(place[1] - at[1]) < 4
        _clicked = now, at, name, count % 3 + 1 if again else 1
    event = Quartz.CGEventCreateMouseEvent(_source, press_ if down else release, at, number)
    Quartz.CGEventSetIntegerValueField(event, Quartz.kCGMouseEventClickState, _clicked[3])
    _post(event)
    (_buttons.add if down else _buttons.discard)(name)


def wheel(clicks: int, horizontal: bool = False) -> None:
    """About as far as one notch of a wheel goes on Windows. To the right counts as negative here."""
    amounts = (0, -clicks * 100) if horizontal else (clicks * 100, 0)
    _post(Quartz.CGEventCreateScrollWheelEvent(_source, Quartz.kCGScrollEventUnitPixel, 2, *amounts))


COMMAND, SHIFT, OPTION, CONTROL_KEY, FN = 55, 56, 58, 59, 63
MODIFIER_FLAGS = {  # for events, and for the shortcut
    COMMAND: (Quartz.kCGEventFlagMaskCommand, 0x0100), SHIFT: (Quartz.kCGEventFlagMaskShift, 0x0200),
    OPTION: (Quartz.kCGEventFlagMaskAlternate, 0x0800), CONTROL_KEY: (Quartz.kCGEventFlagMaskControl, 0x1000),
    FN: (Quartz.kCGEventFlagMaskSecondaryFn, 0),
}
MEDIA = 1000  # these codes are for the keys that macOS handles as "system" keys
VK = {
    "return": 36, "enter": 36, "kp_enter": 76, "tab": 48, "escape": 53, "esc": 53, "space": 49,
    "backspace": 51, "delete": 117, "del": 117, "forwarddelete": 117, "insert": 114, "help": 114,
    "up": 126, "down": 125, "left": 123, "right": 124, "home": 115, "end": 119,
    "arrowup": 126, "arrowdown": 125, "arrowleft": 123, "arrowright": 124,
    "page_up": 116, "pageup": 116, "pgup": 116, "prior": 116, "page_down": 121, "pagedown": 121, "pgdown": 121, "next": 121,
    "cmd": COMMAND, "command": COMMAND, "super": COMMAND, "super_l": COMMAND, "super_r": COMMAND, "win": COMMAND,
    "windows": COMMAND, "meta": COMMAND, "⌘": COMMAND,
    "ctrl": CONTROL_KEY, "control": CONTROL_KEY, "control_l": CONTROL_KEY, "control_r": CONTROL_KEY, "⌃": CONTROL_KEY,
    "alt": OPTION, "alt_l": OPTION, "alt_r": OPTION, "option": OPTION, "opt": OPTION, "⌥": OPTION,
    "shift": SHIFT, "shift_l": SHIFT, "shift_r": SHIFT, "⇧": SHIFT, "fn": FN,
    "caps_lock": 57, "capslock": 57, "menu": 110,
    "xf86audioraisevolume": MEDIA, "volumeup": MEDIA, "xf86audiolowervolume": MEDIA + 1, "volumedown": MEDIA + 1,
    "xf86audiomute": MEDIA + 7, "volumemute": MEDIA + 7, "xf86audioplay": MEDIA + 16, "playpause": MEDIA + 16,
    "xf86audionext": MEDIA + 17, "xf86audioprev": MEDIA + 18,
    **{f"f{n}": code for n, code in enumerate(
        (122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111, 105, 107, 113, 106, 64, 79, 80, 90), 1)},
}
PUNCTUATION = {
    "minus": "-", "plus": "+", "equal": "=", "comma": ",", "period": ".", "slash": "/",
    "backslash": "\\", "semicolon": ";", "apostrophe": "'", "grave": "`", "bracketleft": "[",
    "bracketright": "]", "asterisk": "*", "question": "?", "underscore": "_", "colon": ":",
}
# Where the characters are on an American keyboard, for when the real layout can't be read
AMERICAN = {**{c: (code, False) for code, c in zip(
    (0, 11, 8, 2, 14, 3, 5, 4, 34, 38, 40, 37, 46, 45, 31, 35, 12, 15, 1, 17, 32, 9, 13, 7, 16, 6,
     29, 18, 19, 20, 21, 23, 22, 26, 28, 25, 27, 24, 33, 30, 41, 39, 43, 47, 44, 42, 50),
    "abcdefghijklmnopqrstuvwxyz0123456789-=[];',./\\`")}}
AMERICAN |= {upper: (AMERICAN[lower][0], True) for lower, upper in zip("1234567890-=[];',./\\`", '!@#$%^&*()_+{}:"<>?|~')}

carbon.TISCopyCurrentKeyboardLayoutInputSource.restype = Ref
carbon.TISGetInputSourceProperty.restype, carbon.TISGetInputSourceProperty.argtypes = Ref, [Ref, Ref]
carbon.CFDataGetBytePtr.restype, carbon.CFDataGetBytePtr.argtypes = Ref, [Ref]
carbon.CFRelease.argtypes = [Ref]
carbon.UCKeyTranslate.argtypes = [Ref, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32,
                                  Ref, ctypes.c_ulong, Ref, Ref]
_layout: tuple[float, dict[str, tuple[int, bool]], dict[str, tuple[int, bool]]] = -100.0, AMERICAN, AMERICAN


def _characters(command: bool = False) -> dict[str, tuple[int, bool]]:
    """Which key types which character on the keyboard layout in use, and whether that takes Shift.

    A few layouts have the letters in other places while Command is held ("Dvorak - QWERTY ⌘")."""
    global _layout
    if time.monotonic() - _layout[0] < 5:
        return _layout[2 if command else 1]

    def read() -> tuple[dict[str, tuple[int, bool]], dict[str, tuple[int, bool]]]:
        both: tuple[dict[str, tuple[int, bool]], dict[str, tuple[int, bool]]] = {}, {}
        source = carbon.TISCopyCurrentKeyboardLayoutInputSource()
        try:
            data = carbon.TISGetInputSourceProperty(source, Ref.in_dll(carbon, "kTISPropertyUnicodeKeyLayoutData"))
            layout = carbon.CFDataGetBytePtr(data) if data else None
            text, length, dead = (ctypes.c_uint16 * 4)(), ctypes.c_ulong(), ctypes.c_uint32()
            for held, found in enumerate(both):
                for shift in (False, True):
                    for code in range(51) if layout else ():
                        if code in (10, 36, 48, 49):
                            continue
                        dead.value = 0
                        error = carbon.UCKeyTranslate(layout, code, 3, held + (2 if shift else 0), carbon.LMGetKbdType(), 1,
                                                      ctypes.byref(dead), 4, ctypes.byref(length), text)
                        if not error and length.value == 1 and text[0] > 32:
                            found.setdefault(chr(text[0]), (code, shift))
        finally:
            carbon.CFRelease(source)
        return both

    try:
        known, held = on_main(read)
    except OSError:
        known, held = {}, {}
    known = known if "a" in known else {**AMERICAN, **known}  # Cyrillic and others keep Latin shortcuts
    letters = {key: place for key, place in held.items() if key.isalpha() and key.isascii()} if "a" in held else {}
    _layout = time.monotonic(), known, {**known, **letters}
    return _layout[2 if command else 1]


def parse_combo(combo: str) -> list[int]:
    """'cmd+shift+t' -> key codes, in press order."""
    text = combo.strip()
    # A trailing "+" is the plus key itself: "cmd++" or "+".
    parts = text[:-1].rstrip("+").split("+") + ["+"] if text.endswith("+") else text.split("+")
    codes: list[int] = []
    for part in (p.strip() for p in parts):
        if not part:
            continue
        name = part.lower()
        if name in VK:
            codes.append(VK[name])
            continue
        char = PUNCTUATION.get(name, part)
        # "cmd+C" means the C key, not cmd+shift+c; symbols like "?" do need shift.
        code, shift = _characters(COMMAND in codes).get(char.lower() if char.isalpha() else char, (None, False))
        if code is None:
            raise ValueError(f"Unknown key: {part!r}")
        if shift and not char.isalpha() and SHIFT not in codes:
            codes.append(SHIFT)
        codes.append(code)
    if not codes:
        raise ValueError(f"Unknown key: {combo!r}")
    return codes


def _key(code: int, up: bool) -> None:
    if code >= MEDIA:
        state = 0xB if up else 0xA
        event = AppKit.NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(
            AppKit.NSEventTypeSystemDefined, (0, 0), state << 8, 0, 0, None, 8, (code - MEDIA) << 16 | state << 8, -1)
        return _post(event.CGEvent(), modifiers=False)
    if code in MODIFIER_FLAGS:
        (_held.discard if up else _held.add)(code)
    _post(Quartz.CGEventCreateKeyboardEvent(_source, code, not up))


def keys_down(codes: list[int]) -> None:
    for code in codes:
        _key(code, False)


def keys_up(codes: list[int]) -> None:
    try:
        for code in reversed(codes):
            _key(code, True)
    finally:
        _held.difference_update(codes)


def press(codes: list[int]) -> None:
    keys_down(codes)
    time.sleep(0.02)
    keys_up(codes)


def type_char(char: str) -> None:
    if char in "\n\t":
        press([36 if char == "\n" else 48])
        return
    for down in (True, False):
        event = Quartz.CGEventCreateKeyboardEvent(_source, 0, down)
        Quartz.CGEventKeyboardSetUnicodeString(event, len(char.encode("utf-16-le")) // 2, char)
        Quartz.CGEventSetFlags(event, 0)
        _post(event, modifiers=False)


def key_is_down(code: int) -> bool:
    """On the person's own keyboard or mouse. What Jarvis presses doesn't count."""
    if code == VK_LBUTTON:
        return bool(Quartz.CGEventSourceButtonState(Quartz.kCGEventSourceStateHIDSystemState, 0))
    return bool(Quartz.CGEventSourceKeyState(Quartz.kCGEventSourceStateHIDSystemState, code))


# --- the shortcut ------------------------------------------------------------------

class _EventType(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_uint32), ("number", ctypes.c_uint32)]


class _HotkeyId(ctypes.Structure):
    _fields_ = [("owner", ctypes.c_uint32), ("number", ctypes.c_uint32)]


_Handler = ctypes.CFUNCTYPE(ctypes.c_int32, Ref, Ref, Ref)
carbon.GetEventDispatcherTarget.restype = Ref
carbon.InstallEventHandler.argtypes = [Ref, _Handler, ctypes.c_ulong, Ref, Ref, Ref]
carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, _HotkeyId, Ref, ctypes.c_uint32, Ref]
carbon.UnregisterEventHotKey.argtypes = [Ref]

hotkey_action = lambda: None  # noqa: E731 (app.py puts its own here)
_hotkeys: dict[int, Ref] = {}
_handler = None


def _hotkey_pressed(_next, _event, _data) -> int:
    hotkey_action()
    return 0


def _from_qt(combo: str) -> str:
    """Qt writes "Ctrl" for the Command key and "Meta" for Control, and settings hold what Qt writes."""
    parts = combo[:-1].split("+")  # its last character is never a separator
    return "+".join([{"ctrl": "cmd", "meta": "ctrl"}.get(p.strip().lower(), p) for p in parts]) + combo[-1:]


def hotkey_label(combo: str) -> str:
    """As Mac menus write it: ⌥Space."""
    signs = {"ctrl": "⌘", "meta": "⌃", "alt": "⌥", "shift": "⇧"}
    parts = combo.split("+")
    found = {signs[p.lower()] for p in parts if p.lower() in signs}
    return "".join(s for s in "⌃⌥⇧⌘" if s in found) + "+".join(p for p in parts if p.lower() not in signs)


def register_hotkey(hotkey_id: int, combo: str) -> bool:
    global _handler
    codes = parse_combo(_from_qt(combo))
    flags = 0
    for code in codes[:-1]:
        flags |= MODIFIER_FLAGS.get(code, (0, 0))[1]
    target = carbon.GetEventDispatcherTarget()
    if _handler is None:
        _handler = _Handler(_hotkey_pressed)
        pressed = _EventType(int.from_bytes(b"keyb"), 5)
        carbon.InstallEventHandler(target, _handler, 1, ctypes.byref(pressed), None, None)
    reference = Ref()
    name = _HotkeyId(int.from_bytes(b"JRVS"), hotkey_id)
    if carbon.RegisterEventHotKey(codes[-1], flags, name, target, 0, ctypes.byref(reference)):
        return False
    _hotkeys[hotkey_id] = reference
    return True


def unregister_hotkey(hotkey_id: int) -> None:
    if reference := _hotkeys.pop(hotkey_id, None):
        carbon.UnregisterEventHotKey(reference)


# --- apps and web pages -------------------------------------------------------------

APP_FOLDERS = ("/Applications", "/System/Applications", "/System/Cryptexes/App/System/Applications", "~/Applications")


def installed_apps() -> dict[str, str]:
    """Name -> path, also of apps one folder down, such as those in Utilities."""
    found = {"Finder": "/System/Library/CoreServices/Finder.app"}
    names = AppKit.NSFileManager.defaultManager()
    for folder in (Path(f).expanduser() for f in APP_FOLDERS):
        for path in (*folder.glob("*.app"), *folder.glob("*/*.app")):
            if ".app/" in str(path.parent) + "/":
                continue  # a helper inside another app
            for name in {path.stem, str(names.displayNameAtPath_(str(path))).removesuffix(".app")}:
                found.setdefault(name, str(path))
    return found


def _open(*what: str) -> None:
    done = subprocess.run(["/usr/bin/open", *what], capture_output=True, text=True, timeout=20)
    if done.returncode:
        raise OSError(done.stderr.strip() or "macOS could not open it.")


def open_app(path: str) -> None:
    _open("-a", path)


def open_url(url: str) -> None:
    _open(url)


class _Reopened(NSObject):
    def again_reply_(self, _event, _reply) -> None:
        self.action()


_reopened = None


def on_reopen(action) -> None:
    """When the person opens Jarvis.app while he is running, macOS starts no second copy but tells this one."""
    global _reopened
    _reopened = _Reopened.alloc().init()
    _reopened.action = action
    AppHelper.callLater(0.5, _listen_for_reopening)  # not before the app runs, or macOS puts its own in place


def _listen_for_reopening() -> None:
    NSAppleEventManager.sharedAppleEventManager().setEventHandler_andSelector_forEventClass_andEventID_(
        _reopened, "again:reply:", int.from_bytes(b"aevt"), int.from_bytes(b"rapp"))
