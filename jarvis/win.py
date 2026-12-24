"""Thin ctypes wrappers around the Win32 calls Jarvis needs."""

import ctypes
import os
import time
import uuid
from collections.abc import Callable
from ctypes import wintypes as w
from dataclasses import dataclass
from pathlib import Path

import numpy as np

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD),
        ("dwFlags", w.DWORD), ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD),
        ("time", w.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", w.DWORD), ("u", _INPUTUNION)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD)]


MONITORENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)

user32.SendInput.argtypes = [w.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = w.UINT
user32.EnumDisplayMonitors.argtypes = [w.HDC, ctypes.POINTER(w.RECT), MONITORENUMPROC, w.LPARAM]
user32.GetMonitorInfoW.argtypes = [w.HMONITOR, ctypes.POINTER(MONITORINFO)]
user32.GetForegroundWindow.restype = w.HWND
user32.SetForegroundWindow.argtypes = [w.HWND]
user32.IsWindow.argtypes = [w.HWND]
user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
user32.GetWindowThreadProcessId.restype = w.DWORD
user32.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
user32.GetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowDisplayAffinity.argtypes = [w.HWND, w.DWORD]
user32.IsZoomed.argtypes = user32.IsIconic.argtypes = [w.HWND]
user32.ShowWindowAsync.argtypes = [w.HWND, ctypes.c_int]
user32.SetWindowPos.argtypes = [w.HWND, w.HWND, *[ctypes.c_int] * 4, w.UINT]
user32.FindWindowW.argtypes = [w.LPCWSTR, w.LPCWSTR]
user32.FindWindowW.restype = w.HWND
user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.MonitorFromWindow.restype = w.HMONITOR
user32.MonitorFromWindow.argtypes = [w.HWND, w.DWORD]
user32.VkKeyScanW.argtypes = [w.WCHAR]
user32.VkKeyScanW.restype = ctypes.c_short
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.RegisterHotKey.argtypes = [w.HWND, ctypes.c_int, w.UINT, w.UINT]
user32.UnregisterHotKey.argtypes = [w.HWND, ctypes.c_int]
kernel32.GetCurrentProcess.restype = w.HANDLE
kernel32.SetProcessInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
kernel32.OpenProcess.restype = w.HANDLE
kernel32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
kernel32.CloseHandle.argtypes = [w.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]

DESKTOP = {"Progman", "WorkerW", "Shell_TrayWnd"}  # as large as a display, but nobody's game
WM_HOTKEY = 0x0312
VK_ESCAPE, VK_LBUTTON = 0x1B, 0x01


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
    """Use real pixels everywhere. Qt also does this; tests run without Qt."""
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))


def full_speed() -> bool:
    """Keep Windows from moving this program to the processor's slow cores while another app has the focus.

    Jarvis works in the background most of the time, and there speech takes four times as long.
    """
    throttling = (w.ULONG * 3)(1, 1, 0)  # version 1; for execution speed; off
    return bool(kernel32.SetProcessInformation(kernel32.GetCurrentProcess(), 4, throttling, ctypes.sizeof(throttling)))


def stay_awake(wanted: bool) -> None:
    """Whether the PC may go to sleep by itself. The screen still goes off. Always call it from the same thread."""
    kernel32.SetThreadExecutionState(w.DWORD(0x80000000 | (1 if wanted else 0)))  # continuous, system required


def pixel_ratio(screen) -> float:
    """How many of the units used here (real pixels) go into one of Qt's, on one of its screens."""
    return screen.devicePixelRatio()


def hotkey_label(combo: str) -> str:
    """A shortcut as people know it from menus."""
    return combo


def monitors() -> list[Monitor]:
    """All displays, primary first, then left to right."""
    found: list[Monitor] = []

    def visit(handle, _dc, _rect, _param):
        info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            r = info.rcMonitor
            found.append(Monitor(r.left, r.top, r.right - r.left, r.bottom - r.top, bool(info.dwFlags & 1)))
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(visit), 0)
    return sorted(found, key=lambda m: (not m.primary, m.left, m.top))


gdi32 = ctypes.WinDLL("gdi32")
gdi32.CreateDCW.restype = gdi32.CreateCompatibleDC.restype = w.HDC
gdi32.CreateDCW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_void_p]
gdi32.CreateCompatibleDC.argtypes = gdi32.DeleteDC.argtypes = [w.HDC]
gdi32.CreateDIBSection.restype = w.HBITMAP
gdi32.CreateDIBSection.argtypes = [w.HDC, ctypes.c_void_p, w.UINT, ctypes.POINTER(ctypes.c_void_p), w.HANDLE, w.DWORD]
gdi32.SelectObject.argtypes = [w.HDC, w.HGDIOBJ]
gdi32.SelectObject.restype = w.HGDIOBJ
gdi32.DeleteObject.argtypes = [w.HGDIOBJ]
gdi32.SetStretchBltMode.argtypes = [w.HDC, ctypes.c_int]
gdi32.StretchBlt.argtypes = [w.HDC, *[ctypes.c_int] * 4, w.HDC, *[ctypes.c_int] * 4, w.DWORD]
GLANCE = 320  # pixels across


def glance(box: tuple[int, int, int, int], across: int = GLANCE) -> np.ndarray | None:
    """This part of the screen, small and quick: only to see whether something is still moving there."""
    left, top, right, bottom = box
    width, height = across, max(1, round(across * (bottom - top) / (right - left)))
    header = np.zeros(10, np.int32)
    header[:4] = 40, width, -height, 1 | 32 << 16
    bits = ctypes.c_void_p()
    screen = gdi32.CreateDCW("DISPLAY", None, None, None)
    memory = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateDIBSection(None, header.ctypes.data, 0, ctypes.byref(bits), None, 0)
    try:
        if not bitmap:
            return None
        old = gdi32.SelectObject(memory, bitmap)
        gdi32.SetStretchBltMode(memory, 3)  # leaves pixels out instead of mixing them, which takes a tenth of the time
        done = gdi32.StretchBlt(memory, 0, 0, width, height, screen, left, top, right - left, bottom - top, 0x00CC0020)
        pixels = np.ctypeslib.as_array((ctypes.c_uint8 * (width * height * 4)).from_address(bits.value))
        small = pixels.reshape(height, width, 4)[:, :, :3].copy()
        gdi32.SelectObject(memory, old)
        return small if done else None
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        gdi32.DeleteDC(screen)


# --- windows ----------------------------------------------------------------

def foreground() -> int:
    return user32.GetForegroundWindow() or 0


def window_pid(hwnd: int) -> int:
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def is_own_window(hwnd: int) -> bool:
    return bool(hwnd) and window_pid(hwnd) == os.getpid()


def window_title(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, buffer, 256)
    return buffer.value


def window_class(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def window_center(hwnd: int) -> tuple[int, int] | None:
    rect = w.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2


def full_screen(display: tuple[int, int]) -> bool:
    """Whether a game, a film or a presentation has a whole display to itself. `display`: a place on it, in real pixels."""
    hwnd = foreground()
    if not hwnd or is_own_window(hwnd) or window_class(hwnd) in DESKTOP:
        return False
    rect, info = w.RECT(), MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    if not (user32.GetWindowRect(hwnd, ctypes.byref(rect))
            and user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info))):
        return False
    all_of_it = info.rcMonitor
    if not (all_of_it.left <= display[0] < all_of_it.right and all_of_it.top <= display[1] < all_of_it.bottom):
        return False
    if (rect.left > all_of_it.left or rect.top > all_of_it.top or rect.right < all_of_it.right or rect.bottom < all_of_it.bottom):
        return False
    # With a taskbar that hides, a maximized window covers everything too. It still has a border to pull at, or a title.
    return not (user32.IsZoomed(hwnd) and user32.GetWindowLongPtrW(hwnd, -16) & 0xC40000)


def _until(done: Callable[[], bool], seconds: float = 0.8) -> None:
    """Another program does this in its own time, and one that runs as administrator doesn't let Jarvis do it at all."""
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() > end:
            raise OSError("The window didn't react.")
        time.sleep(0.01)


def arrange_window(hwnd: int, how: str) -> None:
    """minimize, maximize or restore it, put it on the left or right half of its display, or `over` on the next display."""
    if how == "minimize":
        user32.ShowWindowAsync(hwnd, 6)
        return _until(lambda: user32.IsIconic(hwnd))
    if how == "maximize":
        user32.ShowWindowAsync(hwnd, 3)
        return _until(lambda: user32.IsZoomed(hwnd))
    was_large = bool(user32.IsZoomed(hwnd))
    if was_large or user32.IsIconic(hwnd):
        user32.ShowWindowAsync(hwnd, 9)
        _until(lambda: not user32.IsZoomed(hwnd) and not user32.IsIconic(hwnd))
    if how == "restore":
        return
    all_of_it, seen = w.RECT(), w.RECT()

    def at_rest() -> bool:
        """What can be seen of it is a little smaller, for it has an invisible border. While it still shrinks, it is anywhere."""
        user32.GetWindowRect(hwnd, ctypes.byref(all_of_it))
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(w.HWND(hwnd), 9, ctypes.byref(seen), ctypes.sizeof(seen)):
            ctypes.pointer(seen)[0] = all_of_it
        return all(0 <= gap <= 40 for gap in (seen.left - all_of_it.left, seen.top - all_of_it.top, all_of_it.right - seen.right,
                                              all_of_it.bottom - seen.bottom))

    _until(at_rest)
    width, height = seen.right - seen.left, seen.bottom - seen.top
    middle = (seen.left + seen.right) // 2, (seen.top + seen.bottom) // 2
    areas = _work_areas()
    index = next((i for i, a in enumerate(areas) if a.left <= middle[0] < a.right and a.top <= middle[1] < a.bottom), 0)
    area = areas[index]
    if how == "over":
        there = areas[(index + 1) % len(areas)]
        left = there.left + round((seen.left - area.left) * (there.right - there.left) / (area.right - area.left))
        top = there.top + round((seen.top - area.top) * (there.bottom - there.top) / (area.bottom - area.top))
        left, top = max(there.left, min(left, there.right - width)), max(there.top, min(top, there.bottom - height))
    else:
        half = (area.right - area.left) // 2
        if user32.GetWindowLongPtrW(hwnd, -16) & 0x40000:  # it can be resized
            width, height = half, area.bottom - area.top
        left, top = area.left if how == "left" else area.right - width, area.top
    place = (left + all_of_it.left - seen.left, top + all_of_it.top - seen.top,
             width + (all_of_it.right - all_of_it.left) - (seen.right - seen.left),
             height + (all_of_it.bottom - all_of_it.top) - (seen.bottom - seen.top))
    if not user32.SetWindowPos(hwnd, None, *place, 0x4014):  # keep who is in front, don't wait for it
        raise OSError("Windows didn't let me move that window.")
    if how == "over" and was_large:
        _until(lambda: there.left <= (window_center(hwnd) or (there.left - 1,))[0] < there.right)
        arrange_window(hwnd, "maximize")


def _work_areas() -> list[w.RECT]:
    """Every display without its taskbar, left to right."""
    found: list[w.RECT] = []

    def visit(handle, _dc, _rect, _param):
        info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            found.append(w.RECT.from_buffer_copy(info.rcWork))
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(visit), 0)
    return sorted(found, key=lambda a: (a.left, a.top))


def all_windows(away: bool) -> None:
    """Minimize all of them, or bring back those that were. The taskbar has a command for each."""
    if not user32.PostMessageW(user32.FindWindowW("Shell_TrayWnd", None), 0x111, 419 if away else 416, 0):
        raise OSError("The taskbar didn't answer.")


def process_name(hwnd: int) -> str:
    handle = kernel32.OpenProcess(0x1000, False, window_pid(hwnd))  # QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = w.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return os.path.basename(buffer.value).lower()
    finally:
        kernel32.CloseHandle(handle)


def focus(hwnd: int) -> None:
    if hwnd and user32.IsWindow(hwnd):
        user32.SetForegroundWindow(hwnd)


def hide_from_capture(hwnd: int) -> bool:
    """Keep a window visible to the user but absent from every screenshot."""
    return bool(user32.SetWindowDisplayAffinity(hwnd, 0x11))  # WDA_EXCLUDEFROMCAPTURE


def set_click_through(hwnd: int, enabled: bool, wait: bool = True) -> None:
    style = user32.GetWindowLongPtrW(hwnd, -20)  # GWL_EXSTYLE
    wanted = style | 0x20 if enabled else style & ~0x20  # WS_EX_TRANSPARENT
    if wanted != style:
        user32.SetWindowLongPtrW(hwnd, -20, wanted)


# --- mouse and keyboard -----------------------------------------------------

def cursor() -> tuple[int, int]:
    point = w.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def set_cursor(x: int, y: int) -> None:
    user32.SetCursorPos(int(x), int(y))


def _send(*inputs: INPUT) -> None:
    array = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), array, ctypes.sizeof(INPUT)) != len(inputs):
        raise OSError("Windows blocked the input. The window may be running as administrator.")


def _mouse(flags: int, data: int = 0) -> INPUT:
    return INPUT(type=0, mi=MOUSEINPUT(dwFlags=flags, mouseData=data & 0xFFFFFFFF))


BUTTONS = {"left": (0x02, 0x04), "right": (0x08, 0x10), "middle": (0x20, 0x40)}


def button(name: str, down: bool) -> None:
    _send(_mouse(BUTTONS[name][0 if down else 1]))


def wheel(clicks: int, horizontal: bool = False) -> None:
    _send(_mouse(0x1000 if horizontal else 0x0800, clicks * 120))


VK = {
    "return": 0x0D, "enter": 0x0D, "kp_enter": 0x0D, "tab": 0x09, "escape": 0x1B, "esc": 0x1B,
    "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "space": 0x20,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23,
    "arrowup": 0x26, "arrowdown": 0x28, "arrowleft": 0x25, "arrowright": 0x27,
    "page_up": 0x21, "pageup": 0x21, "prior": 0x21, "page_down": 0x22, "pagedown": 0x22, "next": 0x22,
    "ctrl": 0x11, "control": 0x11, "control_l": 0x11, "control_r": 0x11,
    "alt": 0x12, "alt_l": 0x12, "alt_r": 0x12, "option": 0x12,
    "shift": 0x10, "shift_l": 0x10, "shift_r": 0x10,
    "super": 0x5B, "super_l": 0x5B, "super_r": 0x5B, "win": 0x5B, "windows": 0x5B,
    "meta": 0x5B, "cmd": 0x5B, "command": 0x5B,
    "caps_lock": 0x14, "capslock": 0x14, "menu": 0x5D, "print": 0x2C, "printscreen": 0x2C,
    "pause": 0x13, "num_lock": 0x90, "scroll_lock": 0x91,
    "xf86audioraisevolume": 0xAF, "volumeup": 0xAF, "xf86audiolowervolume": 0xAE, "volumedown": 0xAE,
    "xf86audiomute": 0xAD, "volumemute": 0xAD, "xf86audioplay": 0xB3, "playpause": 0xB3,
    "xf86audionext": 0xB0, "xf86audioprev": 0xB1,
    **{f"f{n}": 0x6F + n for n in range(1, 25)},
}
PUNCTUATION = {
    "minus": "-", "plus": "+", "equal": "=", "comma": ",", "period": ".", "slash": "/",
    "backslash": "\\", "semicolon": ";", "apostrophe": "'", "grave": "`", "bracketleft": "[",
    "bracketright": "]", "asterisk": "*", "question": "?", "underscore": "_", "colon": ":",
}
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x2D, 0x2E, 0x5B, 0x5D, 0x90,
            0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB3}


def parse_combo(combo: str) -> list[int]:
    """'ctrl+shift+t' -> virtual key codes, in press order."""
    text = combo.strip()
    # A trailing "+" is the plus key itself: "ctrl++" or "+".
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
        scan = user32.VkKeyScanW(char) if len(char) == 1 else -1
        if scan == -1:
            raise ValueError(f"Unknown key: {part!r}")
        # "ctrl+C" means the C key, not ctrl+shift+c; symbols like "?" do need shift.
        if (scan >> 8) & 1 and not char.isalpha() and 0x10 not in codes:
            codes.append(0x10)
        codes.append(scan & 0xFF)
    if not codes:
        raise ValueError(f"Unknown key: {combo!r}")
    return codes


def _key(vk: int, up: bool) -> INPUT:
    flags = (0x01 if vk in EXTENDED else 0) | (0x02 if up else 0)
    return INPUT(type=1, ki=KEYBDINPUT(wVk=vk, wScan=user32.MapVirtualKeyW(vk, 0), dwFlags=flags))


def keys_down(codes: list[int]) -> None:
    for vk in codes:
        _send(_key(vk, False))


def keys_up(codes: list[int]) -> None:
    for vk in reversed(codes):
        _send(_key(vk, True))


def press(codes: list[int]) -> None:
    keys_down(codes)
    time.sleep(0.02)
    keys_up(codes)


def type_char(char: str) -> None:
    if char in "\n\t":
        press([0x0D if char == "\n" else 0x09])
        return
    raw = char.encode("utf-16-le")  # characters such as emoji take two units
    units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    _send(*(INPUT(type=1, ki=KEYBDINPUT(wScan=unit, dwFlags=0x04 | up)) for up in (0, 0x02) for unit in units))


def key_is_down(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


MODIFIER_FLAGS = {0x12: 1, 0x11: 2, 0x10: 4, 0x5B: 8}


def register_hotkey(hotkey_id: int, combo: str) -> bool:
    codes = parse_combo(combo)
    flags = 0x4000  # MOD_NOREPEAT
    for vk in codes[:-1]:
        flags |= MODIFIER_FLAGS.get(vk, 0)
    return bool(user32.RegisterHotKey(None, hotkey_id, flags, codes[-1]))


def unregister_hotkey(hotkey_id: int) -> None:
    user32.UnregisterHotKey(None, hotkey_id)


# --- COM, the way Windows offers its larger parts ------------------------------------------

ole32 = ctypes.OleDLL("ole32")
ole32.CoTaskMemFree.argtypes, ole32.CoTaskMemFree.restype = [ctypes.c_void_p], None


class GUID(ctypes.Structure):
    _fields_ = [("bytes", ctypes.c_ubyte * 16)]

    def __init__(self, text: str) -> None:
        super().__init__()
        self.bytes[:] = uuid.UUID(text).bytes_le


def call(com: ctypes.c_void_p, method: int, *args) -> None:
    """Run a COM object's method by its number. The arguments are ctypes values. Number 2 lets go of the object."""
    address = ctypes.cast(com, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0][method]
    ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *(type(a) for a in args))(address)(com, *args)


def create(kind: str, interface: str) -> ctypes.c_void_p:
    try:
        ole32.CoInitializeEx(None, 0)
    except OSError:
        pass  # already set up on this thread
    com = ctypes.c_void_p()
    ole32.CoCreateInstance(ctypes.pointer(GUID(kind)), None, 23, ctypes.pointer(GUID(interface)), ctypes.pointer(com))
    return com


def make_shortcut(file: str, program: str, arguments: str, folder: str, icon: str = "") -> None:
    """A .lnk file, like those on the desktop."""
    link, saver = create("00021401-0000-0000-C000-000000000046", "000214F9-0000-0000-C000-000000000046"), ctypes.c_void_p()
    try:
        for method, text in ((20, program), (11, arguments), (9, folder)):
            call(link, method, w.LPCWSTR(text))
        if icon:
            call(link, 17, w.LPCWSTR(icon), ctypes.c_int(0))
        call(link, 0, ctypes.pointer(GUID("0000010B-0000-0000-C000-000000000046")), ctypes.pointer(saver))
        call(saver, 6, w.LPCWSTR(file), w.BOOL(True))
        call(saver, 2)
    finally:
        call(link, 2)


# --- the battery, sound and the lock ----------------------------------------------------

def battery() -> tuple[int | None, bool]:
    """How full it is in percent, None without one, and whether it is plugged in."""
    class Status(ctypes.Structure):
        _fields_ = [("plugged", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_ubyte),
                    ("left", w.DWORD), ("full", w.DWORD)]

    status = Status()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
    return (None if status.percent > 100 or status.flag & 128 else status.percent), status.plugged == 1


def _loudspeaker(work: Callable[[ctypes.c_void_p], int | None]) -> int | None:
    """Run this with the volume of the speakers in use. An OSError when there are none, or they have no volume of their own."""
    held: list[ctypes.c_void_p] = []

    def ask(com: ctypes.c_void_p, method: int, *args) -> ctypes.c_void_p:
        answer = ctypes.c_void_p()
        call(com, method, *args, ctypes.pointer(answer))
        held.append(answer)
        return answer

    held.append(create("BCDE0395-E52F-467C-8E3D-C4579291692E", "A95664D2-9614-4F35-A746-DE8DB63617E6"))  # every sound device
    try:
        speakers = ask(held[0], 4, ctypes.c_int(0), ctypes.c_int(1))  # those that music and videos come from
        volume = GUID("5CDF2C82-841E-4546-9722-0CF74078229A")
        return work(ask(speakers, 3, ctypes.pointer(volume), w.DWORD(23), ctypes.c_void_p()))
    finally:
        for com in reversed(held):
            call(com, 2)


def _turn_to(speakers: ctypes.c_void_p, percent: int) -> int:
    call(speakers, 7, ctypes.c_float(percent / 100), ctypes.c_void_p())
    if percent:  # or nothing would be heard of it
        call(speakers, 14, w.BOOL(False), ctypes.c_void_p())
    return percent


def set_volume(percent: int) -> None:
    percent = max(0, min(100, int(percent)))
    try:
        _loudspeaker(lambda speakers: _turn_to(speakers, percent))
    except OSError:  # then with the volume keys, which move it by 2 at a time
        for key, times in ((0xAE, 50), (0xAF, round(percent / 2))):
            for _ in range(times):
                press([key])


def change_volume(by: int) -> int | None:
    """The new volume in percent. None when this sound device doesn't say."""
    def change(speakers: ctypes.c_void_p) -> int:
        now = ctypes.c_float()
        call(speakers, 9, ctypes.pointer(now))
        return _turn_to(speakers, max(0, min(100, round(now.value * 100) + by)))

    try:
        return _loudspeaker(change)
    except OSError:
        for _ in range(abs(by) // 2):
            press([0xAF if by > 0 else 0xAE])
        return None


def silence(on: bool) -> None:
    try:
        _loudspeaker(lambda speakers: call(speakers, 14, w.BOOL(on), ctypes.c_void_p()))
    except OSError:
        press([0xAE])  # a volume key ends the silence, so that the next key always begins it
        press([0xAF])
        if on:
            press([0xAD])


def folder(name: str) -> Path:
    """One of the person's own: Downloads, Documents, Pictures or Desktop. OneDrive often moves them, and Windows knows where to."""
    kind = {"Downloads": "374DE290-123F-4565-9164-39C4925E467B", "Documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
            "Pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB", "Desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"}[name]
    path = ctypes.c_void_p()
    failed = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.pointer(GUID(kind)), 0, None, ctypes.pointer(path))
    try:
        return Path.home() / name if failed or not path else Path(ctypes.wstring_at(path))
    finally:
        ole32.CoTaskMemFree(path)


def media_key(name: str) -> None:
    press([{"play": 0xB3, "next": 0xB0, "previous": 0xB1}[name]])


def lock_screen() -> None:
    ctypes.windll.user32.LockWorkStation()


def locked() -> bool:
    """Whether the screen is locked. Whoever talks then may be anyone."""
    ask, data, size = ctypes.windll.wtsapi32, ctypes.c_void_p(), w.DWORD()
    if not ask.WTSQuerySessionInformationW(None, w.DWORD(0xFFFFFFFF), 25, ctypes.byref(data), ctypes.byref(size)):
        return False
    try:
        return size.value >= 20 and ctypes.cast(data, ctypes.POINTER(w.DWORD))[4] == 0  # 1 is unlocked, and -1 unknown
    finally:
        ask.WTSFreeMemory(data)


# --- how the computer is doing -----------------------------------------------------------

def processor_load(seconds: float = 0.35) -> float:
    """How busy it is, in percent. Takes that long."""
    def times() -> tuple[int, int]:
        idle, system, user = w.FILETIME(), w.FILETIME(), w.FILETIME()
        kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(system), ctypes.byref(user))
        idle, system, user = (t.dwHighDateTime << 32 | t.dwLowDateTime for t in (idle, system, user))
        return idle, system + user  # the system's time has the idle time in it

    idle, everything = times()
    time.sleep(seconds)
    idle_now, everything_now = times()
    return max(0.0, min(100.0, 100 * (1 - (idle_now - idle) / max(1, everything_now - everything))))


def memory() -> tuple[float, int]:
    """How much of it is in use, in percent, and how many bytes there are."""
    class Status(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("load", w.DWORD), ("total", ctypes.c_uint64), ("free", ctypes.c_uint64), ("rest", ctypes.c_uint64 * 5)]

    status = Status(size=64)
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise OSError("Windows didn't say how much memory there is.")
    return 100 * (1 - status.free / status.total), status.total


_presses = 0


def touched() -> int:
    """A number that changes with every key and every click, also his own. Moving the mouse doesn't count. Windows only says what was pressed
    since the last time, so this has to be asked again and again."""
    global _presses
    _presses += any([user32.GetAsyncKeyState(key) & 0x8001 for key in range(1, 255)])  # a list: every one has to be asked
    return _presses


def online() -> bool:
    return bool(ctypes.windll.wininet.InternetGetConnectedState(ctypes.byref(w.DWORD()), 0))


def running_for() -> float:
    """Seconds since the PC was started."""
    kernel32.GetTickCount64.restype = ctypes.c_uint64
    return kernel32.GetTickCount64() / 1000


def heaviest(count: int = 5) -> list[tuple[str, int]]:
    """The programs that take the most memory, all windows and helpers of one together: name and bytes."""
    psapi, ids, size, total = ctypes.windll.psapi, (w.DWORD * 4096)(), w.DWORD(), {}
    psapi.EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(size))
    psapi.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD]
    counters = (ctypes.c_size_t * 10)()  # two numbers of 4 bytes first, then the most it ever had, and what it has now
    for pid in ids[:size.value // 4]:
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            continue
        try:
            length, name = w.DWORD(1024), ctypes.create_unicode_buffer(1024)
            if kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(length)) and psapi.GetProcessMemoryInfo(
                    handle, counters, 72):
                stem = Path(name.value).stem
                total[stem] = total.get(stem, 0) + counters[2]
        finally:
            kernel32.CloseHandle(handle)
    return sorted(total.items(), key=lambda entry: -entry[1])[:count]


def chime() -> None:
    ctypes.windll.user32.MessageBeep(0x40)
