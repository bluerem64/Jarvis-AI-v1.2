"""Makes "Jarvis.zip", the one download for Windows and macOS: python tools/make_zip.py [where to put it]

Only what is named here goes in, so nothing private (settings, log, keys, notes, reports) and nothing that was made on this computer
(Python, packages, Jarvis.app, the shortcut) can slip into it. Someone who adds a file for Jarvis to the root adds it here too.
"""

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IN_ROOT = (
    "Start here.txt", "Set up on Windows.bat", "Set up on Mac.command", "Check Jarvis.bat", "Check Jarvis.command", "check.py",
    "requirements.txt", "README.md", "CLAUDE.md", "Try this on your computers.md", "LICENSE", ".gitignore", ".gitattributes",
)
IN_FOLDERS = {"jarvis": (".py", ".ico", ".npz"), "tests": (".py",), "mac": (".py", ".c", ".plist"), "windows": (".py", ".ps1"),
              "tools": (".py",)}
OUR_NAMES = re.compile(r"\w+\.\w+", re.ASCII)  # not "app - Copy.py" or "app (1).py"
AS_THEY_ARE = (".ico", ".npz")  # every other file is text


def files() -> list[Path]:
    """In the order they get in the zip. A FileNotFoundError when one is missing, for he wouldn't be complete."""
    found = [ROOT / name for name in IN_ROOT]
    for folder, kinds in IN_FOLDERS.items():
        found += sorted(file for file in (ROOT / folder).iterdir() if file.suffix in kinds and OUR_NAMES.fullmatch(file.name))
    for file in found:
        if not file.is_file():
            raise FileNotFoundError(f"{file.relative_to(ROOT)} is missing.")
    return found


def contents(file: Path) -> bytes:
    """With the line endings that both systems can work with, whatever this computer has made of them."""
    data = file.read_bytes()
    if file.suffix in AS_THEY_ARE:
        return data
    home = str(Path.home())
    if any(form.encode() in data for form in (home, home.replace("\\", "/"), home.replace("\\", "\\\\"))):
        raise ValueError(f"{file.relative_to(ROOT)} has the path of your own folder in it. Take it out first.")
    data = data.replace(b"\r\n", b"\n")
    return data.replace(b"\n", b"\r\n") if file.suffix == ".bat" else data


def make(target: Path) -> list[str]:
    """Writes the zip and returns the names in it."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        for file in files():
            # Its own date stays: Python goes by it to see that a file is newer than what it has from an older version
            entry = zipfile.ZipInfo.from_file(file, f"Jarvis/{file.relative_to(ROOT).as_posix()}")
            entry.create_system = 3  # Unix, also when this runs on Windows, or a Mac wouldn't look at the next line
            entry.external_attr = (0o100755 if file.suffix == ".command" else 0o100644) << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            out.writestr(entry, contents(file))
        return out.namelist()


if __name__ == "__main__":
    place = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "Jarvis.zip"
    try:
        names = make(place)
    except (OSError, ValueError) as err:
        place.unlink(missing_ok=True)
        raise SystemExit(f"No zip was made. {err}")
    print(f"{place.name}: {len(names)} files, {place.stat().st_size / 1e6:.1f} MB")
