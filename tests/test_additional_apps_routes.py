# SPDX-License-Identifier: GPL-3.0-or-later
"""只写临时目录，不改变桌面关联。"""
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave
from xml.etree import ElementTree

from tools.takeover.additional import routes


class AdditionalRoutes(unittest.TestCase):
    def test_only_supported_paths(self):
        self.assertEqual(len(routes.CASES), 11)
        self.assertEqual(routes.FRAMEWORKS, {
            "xournalpp": "gtk3", "rygel-preferences": "gtk4", "vlc": "qt6",
            "qmleasing-qt5": "qt5", "checklist": "quick", "mediawriter": "quick"})
        self.assertNotIn("mediawriter", routes.DEFAULT_APPS)
        self.assertEqual(routes.ROUTES["mediawriter"], ["menu", "terminal"])
        for app in ("rygel-preferences", "qmleasing-qt5", "checklist"):
            self.assertEqual(routes.ROUTES[app], ["terminal"])
            for bad in ("menu", "file", "dbus", "run"):
                with self.assertRaises(ValueError):
                    routes.describe(app, bad, Path("/tmp"))
        for app in ("xournalpp", "vlc"):
            self.assertEqual(routes.ROUTES[app], ["menu", "terminal", "file"])
            self.assertTrue(routes.describe(app, "menu", Path("/tmp"))["query"])

    def test_ordinary_commands(self):
        for app in routes.ROUTES:
            info = routes.describe(app, "terminal", Path("/tmp"))
            expected = ["qml6", str(routes.PROGRAM)] if app == "checklist" else [app]
            self.assertEqual(info["argv"], expected)
        self.assertEqual(routes.describe("qmleasing-qt5", "terminal", Path("/tmp"))["exe"], "qmleasing")
        self.assertEqual(routes.describe("checklist", "terminal", Path("/tmp"))["exe"], "qml")

    def test_notes_and_silence(self):
        with TemporaryDirectory() as tmp, patch.object(routes.subprocess, "run") as run:
            home = Path(tmp)
            config = home / "config"
            config.mkdir()
            routes._fixtures(home, config)
            self.assertEqual(run.call_count, 2)
            for app, (name, mime) in routes.FILES.items():
                self.assertEqual(routes.describe(app, "file", home)["argv"], ["gio", "open", str(home / name)])
                run.assert_any_call(["gio", "mime", mime, routes.DESKTOP[app]],
                                    check=True, capture_output=True, timeout=15)
            root = ElementTree.fromstring(gzip.decompress((home / "notes.xopp").read_bytes()))
            self.assertEqual(root.find("page/layer/stroke").attrib["color"], "#21786aff")
            with wave.open(str(home / "silence.wav")) as wav:
                self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 1, 8000))
                self.assertEqual(wav.readframes(wav.getnframes()), b"\x80" * 720000)

    def test_no_real_desktop(self):
        with patch.object(routes, "_fixtures") as create, self.assertRaises(RuntimeError):
            routes.prepare(Path("/tmp"))
        create.assert_not_called()
