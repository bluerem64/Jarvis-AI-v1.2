"""Jarvis. On a Mac, the parts that talk to Windows are replaced here by files that do the same for macOS.

Every other file is shared. It says `from . import win`, and on a Mac gets mac.py under that name. So always import
these parts by their Windows name: importing mac.py itself would load a second copy of it.
"""

import sys

if sys.platform == "darwin":
    import importlib.abc
    import importlib.util
    from pathlib import Path

    MADE_FOR_MAC = {"win": "mac", "microphone": "mac_microphone", "startup": "mac_startup"}

    class _ForMac(importlib.abc.MetaPathFinder):
        def find_spec(self, name, path=None, target=None):
            package, _, part = name.rpartition(".")
            if package == __name__ and part in MADE_FOR_MAC:
                return importlib.util.spec_from_file_location(name, Path(__file__).with_name(f"{MADE_FOR_MAC[part]}.py"))

    sys.meta_path.insert(0, _ForMac())
