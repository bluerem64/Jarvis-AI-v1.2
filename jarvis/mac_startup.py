"""Starting when the person logs in: a note for macOS in their LaunchAgents folder.

It is listed in System Settings > General > Login Items, where they can also turn it off.
"""

import plistlib
from pathlib import Path

from .config import ROOT

SHORTCUT = Path.home() / "Library/LaunchAgents/local.jarvis.desktop.plist"
APP = ROOT / "Jarvis.app"
QUIETLY = "--quietly"  # start without showing the panel


def is_on() -> bool:
    return SHORTCUT.exists()


def set_on(on: bool) -> None:
    if on:
        SHORTCUT.parent.mkdir(parents=True, exist_ok=True)
        # Opened as an app, so that it has the permissions the person gave to Jarvis.
        SHORTCUT.write_bytes(plistlib.dumps({
            "Label": SHORTCUT.stem, "RunAtLoad": True, "LimitLoadToSessionType": "Aqua",
            "ProgramArguments": ["/usr/bin/open", "-g", "-a", str(APP), "--args", QUIETLY],
        }))
    else:
        SHORTCUT.unlink(missing_ok=True)
