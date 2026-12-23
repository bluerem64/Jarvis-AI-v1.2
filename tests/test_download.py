"""What goes into the one download for Windows and macOS, and that both setup files are as their systems need them."""

import importlib.util
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("make_zip", ROOT / "tools" / "make_zip.py")
make_zip = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_zip)
ONLY_ON_GITHUB = (".github/",)

PRIVATE = (  # what is in the folder of someone who uses him
    "data/settings.json", "data/jarvis.log", "data/notes.json", "data/voice/voices.bin", ".env", "Jarvis check.md", "Jarvis.lnk", "Jarvis.zip",
    ".venv/pyvenv.cfg", ".python/complete", "Jarvis.app/Contents/Info.plist", "jarvis/__pycache__/app.cpython-313.pyc", ".DS_Store",
    "jarvis/app - Copy.py", "jarvis/app (1).py", "jarvis/notes.txt", "my diary.txt", ".git/config", "mac/.DS_Store", "tests/pictures/me.png",
)


class ZipTest(unittest.TestCase):
    def setUp(self):
        place = tempfile.TemporaryDirectory(prefix="Jarvis (1) ")
        self.addCleanup(place.cleanup)
        self.copy = Path(place.name) / "Jarvis"
        for file in make_zip.files():
            (self.copy / file.relative_to(ROOT)).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file, self.copy / file.relative_to(ROOT))
        patch = mock.patch.object(make_zip, "ROOT", self.copy)
        patch.start()
        self.addCleanup(patch.stop)
        self.target = Path(place.name) / "Jarvis.zip"

    def test_nothing_private_or_made_here_gets_in(self):
        clean = make_zip.make(self.target)
        for name in PRIVATE:
            (self.copy / name).parent.mkdir(parents=True, exist_ok=True)
            (self.copy / name).write_text("private", "utf-8")
        self.assertEqual(make_zip.make(self.target), clean)
        self.assertGreater(len(clean), 90)

    def test_a_mac_can_start_what_is_in_it(self):
        """Also when the zip was made on Windows, which knows nothing of executable files."""
        for file in self.copy.glob("*.command"):
            file.write_bytes(file.read_bytes().replace(b"\n", b"\r\n"))
        make_zip.make(self.target)
        with zipfile.ZipFile(self.target) as made:
            for entry in made.infolist():
                self.assertEqual(entry.create_system, 3)
                self.assertEqual(bool(entry.external_attr >> 16 & 0o111), entry.filename.endswith(".command"), entry.filename)
                if entry.filename.endswith(".command"):
                    self.assertTrue(made.read(entry).startswith(b"#!/bin/bash\n"))
                    self.assertNotIn(b"\r", made.read(entry))
                if entry.filename.endswith(".bat"):
                    self.assertEqual(made.read(entry).count(b"\n"), made.read(entry).count(b"\r\n"))
                if entry.filename.endswith((".npz", ".ico")):
                    self.assertEqual(made.read(entry), (ROOT / entry.filename.removeprefix("Jarvis/")).read_bytes())

    def test_says_so_when_something_is_wrong(self):
        (self.copy / "jarvis" / "look.py").write_text(f"FOLDER = {str(Path.home() / 'Jarvis')!r}", "utf-8")
        self.assertRaisesRegex(ValueError, "look.py", make_zip.make, self.target)
        (self.copy / "check.py").unlink()
        self.assertRaisesRegex(FileNotFoundError, "check.py", make_zip.make, self.target)

    def test_nothing_is_forgotten(self):
        """A new file belongs in the download, or in ONLY_ON_GITHUB. Someone's own copy has no list to compare it with."""
        if not (ROOT / ".git").exists() or not shutil.which("git"):
            self.skipTest("not from Git")
        listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode().split("\0")
        wanted = {name for name in listed if name and not name.startswith(ONLY_ON_GITHUB)}
        self.assertEqual({name.removeprefix("Jarvis/") for name in make_zip.make(self.target)}, wanted)


class SetupFilesTest(unittest.TestCase):
    def test_plain_letters_only(self):
        """Windows PowerShell and the command window take them for an old character set, and then nothing works."""
        for name in ("Set up on Windows.bat", "Check Jarvis.bat", "windows/setup.ps1", "Start here.txt"):
            self.assertTrue((ROOT / name).read_bytes().isascii(), name)

    def test_line_endings(self):
        for file in ROOT.glob("*.bat"):
            self.assertEqual(file.read_bytes().count(b"\n"), file.read_bytes().count(b"\r\n"), file.name)
        for file in ROOT.glob("*.command"):
            self.assertNotIn(b"\r", file.read_bytes(), file.name)

    def test_both_get_the_same_python(self):
        texts = [(ROOT / name).read_text("utf-8") for name in ("windows/setup.ps1", "Set up on Mac.command")]
        versions = [set(re.findall(r"cpython-(3\.13\.\d+\+\d{8})", text)) for text in texts]
        self.assertEqual(versions[0], versions[1])
        self.assertEqual(len(versions[0]), 1)
        for text in texts:
            self.assertIn(f"/download/{next(iter(versions[0])).partition('+')[2]}/", text)
            self.assertEqual(len(re.findall(r"\b[0-9a-f]{64}\b", text)), 1)

    @unittest.skipIf(sys.platform == "win32", "Windows has no such mark")
    def test_a_mac_may_start_them(self):
        for file in ROOT.glob("*.command"):
            self.assertTrue(file.stat().st_mode & 0o100, file.name)


if __name__ == "__main__":
    unittest.main()
