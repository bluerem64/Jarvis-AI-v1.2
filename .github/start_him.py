"""Starts Jarvis the way the owner does, on a computer that GitHub lends out, and sees that he is well: python start_him.py [picture.png]

He gets settings without listening, or he would download the speech model of 480 MB. There is no Claude plan here and nothing is asked.
Never run this where someone uses him: it writes into data/ and ends him.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA, WINDOWS = ROOT / "data", sys.platform == "win32"

if not os.environ.get("GITHUB_ACTIONS"):
    raise SystemExit("Only for GitHub's computers.")

DATA.mkdir(exist_ok=True)
(DATA / "settings.json").write_text(json.dumps({"always_listen": False}), "utf-8")
if WINDOWS:
    os.startfile(ROOT / "Jarvis.lnk")
else:
    subprocess.run(["/usr/bin/open", str(ROOT / "Jarvis.app")], check=True)
time.sleep(20)

if len(sys.argv) > 1:
    if WINDOWS:
        from PIL import ImageGrab

        ImageGrab.grab().save(sys.argv[1])
    else:
        subprocess.run(["/usr/sbin/screencapture", "-x", sys.argv[1]])
problems = []
if not WINDOWS:
    import Quartz

    if any(window.get("kCGWindowOwnerName") == "UserNotificationCenter" for window in
           Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID)):
        problems.append("macOS asks for a permission that nobody told the owner about. The picture shows it.")
try:  # he asks the one that is open to show himself, and ends. Without one he would stay himself
    again = subprocess.run([sys.executable, "-m", "jarvis"], cwd=ROOT, timeout=60).returncode
    if again:
        problems.append(f"The second start ended with {again}.")
except subprocess.TimeoutExpired:
    problems.append("The second start found nobody, so the first one isn't running.")

if WINDOWS:
    ask = "Get-Process pythonw | Where-Object { $_.Path -like '*\\.python\\*' -or $_.Path -like '*\\.venv\\*' } | Stop-Process -PassThru | Out-String"
    ended = subprocess.run(["powershell.exe", "-NoProfile", "-Command", ask], capture_output=True, text=True).stdout.strip()
else:
    ended = subprocess.run(["/usr/bin/pkill", "-l", "-f", "Jarvis.app/Contents/MacOS/Jarvis"], capture_output=True, text=True).stdout.strip()
if not ended:
    problems.append("There was nothing to end.")

log = DATA / "jarvis.log"
said = log.read_text("utf-8", "replace") if log.exists() else "There is no log."
print("His log:", said or "(empty, as it should be)", "Ended:", ended, sep="\n")
if any(mark in said for mark in (" ERROR ", " CRITICAL ", "Traceback")):
    problems.append("There are errors in his log.")
print(*(problems or ["He starts."]), sep="\n")
raise SystemExit(bool(problems))
