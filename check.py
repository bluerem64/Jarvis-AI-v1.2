"""Looks Jarvis over and writes "Jarvis check.md", for an AI such as Codex or Claude Code to repair him with.

Start it with "Check Jarvis". It makes no sound, doesn't open the microphone, clicks nothing and downloads nothing. The report has no
keys, no names and nothing that was said: what might be private is taken out by `clean`.
"""

import getpass
import json
import os
import platform
import re
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPORT = ROOT / "Jarvis check.md"
WINDOWS = sys.platform == "win32"
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")
SETUP = f'"Set up on {"Windows" if WINDOWS else "Mac"}"'
TEST_SECONDS = 300
SAFE_SETTINGS = ("connection", "model", "gemini_model", "gpt_model", "chatgpt_model", "deepseek_model", "effort", "action_speed",
                 "voice_model", "always_listen", "speak_replies", "speak_voice", "mouse_style", "shape", "pet_finish", "pet_size", "pet_outfit",
                 "pet_stays", "in_public", "only_owner", "auto_continue", "hotkey")

PACKAGES = """
import re, importlib.metadata as m
from pathlib import Path
for line in Path("requirements.txt").read_text("utf-8").splitlines():
    line, _, where = line.partition(";")
    if "==" not in line or "darwin" in where and __import__("sys").platform != "darwin":
        continue
    name, wanted = line.strip().split("==")
    try:
        has = m.version(name)
    except m.PackageNotFoundError:
        has = "MISSING"
    print(f"{name}: {has}" + ("" if has == wanted else f"   <-- should be {wanted}"))
"""
IMPORTS = """
import importlib, sys, traceback
from pathlib import Path
import jarvis
under_windows_names = getattr(jarvis, "MADE_FOR_MAC", {}).values()  # on a Mac, loading these by their own name would be a second copy
for file in sorted(Path("jarvis").glob("*.py")):
    if file.stem.startswith("__") or file.stem in under_windows_names or file.stem.startswith("mac") and sys.platform != "darwin":
        continue
    try:
        importlib.import_module(f"jarvis.{file.stem}")
    except BaseException:
        print(f"jarvis.{file.stem} can't be loaded:")
        traceback.print_exc(file=sys.stdout)
print("done")
"""
MACHINE = """
import shutil, sys, time
sys.path.insert(0, ".")
def show(name, find):
    try:
        print(f"{name}: {find()}")
    except Exception as err:
        print(f"{name}: FAILED with {type(err).__name__}: {err}")
from PySide6.QtWidgets import QApplication
app = QApplication([])
from jarvis import claude_plan, desktop, speech, win
show("Displays for Qt", lambda: [f"{s.geometry().width()}x{s.geometry().height()} at {s.geometry().x()},{s.geometry().y()}, scaling {s.devicePixelRatio()}" for s in app.screens()])
show("Displays for win.py", lambda: [f"{m.width}x{m.height} at {m.left},{m.top}{' primary' if m.primary else ''}" for m in win.monitors()])
show("Battery (percent, plugged in)", win.battery)
def apps():
    d = desktop.Desktop()
    end = time.time() + 45
    while not d._apps and time.time() < end:
        time.sleep(0.2)
    return f"{len(d._apps)} found"
show("Installed apps", apps)
def sound():
    import sounddevice
    kinds = [d for d in sounddevice.query_devices()]
    usual = sounddevice.query_devices(kind="input")
    return f"{sum(d['max_input_channels'] > 0 for d in kinds)} microphones; the usual one has {usual['max_input_channels']} channels at {usual['default_samplerate']:.0f} Hz"
show("Sound", sound)
show("His voice (Kokoro) is on this computer", speech.installed)
show("Claude Code", lambda: "found" if shutil.which("claude") or any(claude_plan.Path.home().joinpath(p).exists() for p in (".local/bin/claude", ".local/bin/claude.exe")) else "not found")
"""


def clean(text: str) -> str:
    """Without names, folders of the person, mail addresses and anything that looks like a key."""
    for private, stand_in in ((str(ROOT), "<Jarvis>"), (str(ROOT).replace("\\", "/"), "<Jarvis>"), (str(Path.home()), "<home>"),
                              (str(Path.home()).replace("\\", "/"), "<home>"), (str(Path.home()).replace("\\", "\\\\"), "<home>")):
        text = text.replace(private, stand_in)
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "<mail>", text)
    text = re.sub(r"\b(?:sk-|AIza|eyJ|gh[pousr]_)[\w.-]{8,}|\b(?=\w*\d)(?=\w*[A-Za-z])[\w-]{32,}\b", "<key>", text)
    for name in {getpass.getuser(), socket.gethostname(), socket.gethostname().split(".")[0]}:
        if len(name) > 2:
            text = re.sub(rf"(?<![\w]){re.escape(name)}(?![\w])", "<name>", text, flags=re.IGNORECASE)
    return text


def run(*command: str, seconds: float = 90, **environment: str) -> tuple[int, str]:
    try:
        done = subprocess.run([str(PYTHON), *command], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=seconds,
                              stdin=subprocess.DEVNULL, env=os.environ | {"PYTHONUTF8": "1", "PYTHONFAULTHANDLER": "1"} | environment,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return done.returncode, done.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as err:
        return -1, (err.stdout or b"").decode("utf-8", "replace") + f"\nIt didn't finish within {seconds:.0f} seconds. The last lines show where."
    except OSError as err:
        return -1, f"It couldn't be started: {err}"


def test(file: Path) -> tuple[str, bool, str]:
    started = time.time()
    code, said = run(str(file), seconds=TEST_SECONDS)
    lines = [line for line in said.splitlines() if "This plugin does not support" not in line]
    if code and lines and lines[-1].startswith("unittest.case.SkipTest"):  # it is for the other kind of computer
        return f"{file.name}: not for this computer", True, ""
    count = next((line for line in lines if line.startswith("Ran ")), "nothing ran")
    shown = "" if not code else "\n".join(lines)
    if "=" * 60 in shown:
        shown = shown[shown.index("=" * 60):]
    return f"{file.name}: {'OK' if not code else 'FAILED'}, {count} ({time.time() - started:.0f} s in all)", not code, shown[-7000:]


def errors_in_log() -> str:
    """The last few errors with what led to them. The log never has what was said or typed."""
    try:
        lines = (ROOT / "data" / "jarvis.log").read_text("utf-8", "replace").splitlines()
    except OSError:
        return "There is no log yet."
    blocks, block = [], []
    for line in lines:
        if re.match(r"\d{4}-\d\d-\d\d ", line):
            if block:
                blocks.append(block)
            block = [line] if re.search(r" (ERROR|CRITICAL|WARNING) ", line) else []
        elif block:
            block.append(line)
    if block:
        blocks.append(block)
    return "\n\n".join("\n".join(block[:1] + block[1:][-24:]) for block in blocks[-10:]) or "No errors in the log."


def settings() -> str:
    try:
        saved = json.loads((ROOT / "data" / "settings.json").read_text("utf-8"))
        return "\n".join(f"{name}: {saved[name]}" for name in SAFE_SETTINGS if name in saved)
    except (OSError, ValueError, TypeError) as err:
        return f"Not readable: {type(err).__name__}"


def main() -> int:
    report = ["# Jarvis check", "",
              "**For the AI that repairs him:** this was written by `check.py`. Start with what failed. Read `CLAUDE.md` first, keep the rules "
              "in it, make a backup, and repair causes rather than tests. Then run `check.py` again until everything is OK.", ""]

    def add(title: str, text: str) -> None:
        report.extend([f"## {title}", "", "```text", clean(text.strip()).replace("```", "'''") or "nothing", "```", ""])

    print("Looking Jarvis over. This takes a few minutes. Nothing is clicked, played or downloaded.\n")
    add("The computer", f"{platform.platform()}\n{platform.machine()}, {os.cpu_count()} cores\n{time.strftime('%Y-%m-%d %H:%M')}")
    if not PYTHON.exists():
        add("Python", f"There is no .venv folder, so his packages aren't installed. {SETUP} gets them.")
        REPORT.write_text("\n".join(report), "utf-8")
        print(f"His packages aren't installed yet. Double-click {SETUP} first.")
        return 1
    print("Packages and files...")
    with ThreadPoolExecutor(3) as pool:
        version, packages, imports = (pool.submit(run, "-c", code, QT_QPA_PLATFORM="offscreen")
                                      for code in ("import sys; print(sys.version)", PACKAGES, IMPORTS))
    add("Python and packages", version.result()[1] + packages.result()[1])
    loads = imports.result()[1].strip()
    add("Loading every file", "Everything loads." if loads == "done" else loads)
    print("This computer...")
    add("What he finds on this computer", run("-c", MACHINE)[1])

    print("Tests...")
    results = []
    with ThreadPoolExecutor(max(1, min(4, (os.cpu_count() or 2) // 2))) as pool:
        for line, good, details in pool.map(test, sorted((ROOT / "tests").glob("test_*.py"))):
            print("  " + clean(line))
            results.append((line, good, details))
    add("Tests", "\n".join(line for line, _good, _details in results))
    for line, good, details in results:
        if not good:
            add("What failed in " + line.split(":")[0], details)
    add("Settings", settings())
    add("Last errors in his log", errors_in_log())
    REPORT.write_text("\n".join(report), "utf-8")

    failed = sum(not good for _line, good, _details in results) + (loads != "done")
    print(f"\n{'Everything is fine.' if not failed else f'{failed} part(s) need repair.'} The report is “{REPORT.name}” in this folder.")
    if failed:
        print('Open Codex or Claude Code in this folder and say:\n\n    Read "Jarvis check.md" and repair what failed.')
    return 1 if failed else 0


if __name__ == "__main__":
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
