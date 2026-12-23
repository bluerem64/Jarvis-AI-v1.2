"""Makes the shortcut "Jarvis" in this folder, which starts him: python windows/shortcut.py"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jarvis import win  # noqa: E402 (only now can it be found)

if __name__ == "__main__":
    win.make_shortcut(str(ROOT / "Jarvis.lnk"), str(ROOT / ".venv/Scripts/pythonw.exe"), "-m jarvis", str(ROOT), str(ROOT / "jarvis/jarvis.ico"))
