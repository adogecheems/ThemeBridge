# SPDX-License-Identifier: GPL-3.0-or-later
"""Theme interchange, isolation and the installed CLI, with no real user state."""
from contextlib import redirect_stderr
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from themebridge.catalog import load_catalog
from themebridge.packages import LIMIT, load_themes, save_theme

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/harbor.tbtheme"
CLI = ROOT / "bin/themebridge"
FIRST = "user-harbor-daybreak"
SECOND = "user-harbor-swell"


class PackageTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.library = self.home / "themes"
        self.builtins = load_catalog(ROOT)
        self.source = self.home / "文件名与标识无关.tbtheme"
        self.data = json.loads(SAMPLE.read_text())

    def save(self, data):
        self.source.write_text(json.dumps(data))
        return save_theme(self.builtins, self.library, self.source)

    def test_reload_and_repeat(self):
        catalog, first = self.save(self.data)
        self.source.unlink()
        self.assertEqual(first, FIRST)
        self.assertNotIn(first, self.builtins.styles)
        self.assertEqual(catalog.families["海港"], {FIRST: "晨潮", SECOND: "涌浪"})
        self.assertEqual(catalog.profiles[FIRST]["palette"], self.data["palette"])
        self.assertEqual(catalog.resolve(SECOND)["metrics"]["radius"], 16)
        self.assertEqual(catalog.identify("ThemeBridge-user-harbor-swell-pink-dark"), (SECOND, "pink", True))
        saved = self.library / "harbor.tbtheme"
        info = saved.stat()
        self.assertEqual(self.save(self.data)[1], FIRST)
        self.assertEqual(info.st_ino, saved.stat().st_ino)
        self.assertEqual(load_themes(self.builtins, self.library).profiles, catalog.profiles)

    def test_custom_palette_with_system_accent_and_inherited_sizes(self):
        for colors in self.data["palette"].values():
            del colors["accent"], colors["ink"]
        self.data["variants"] = {"regular": {"name": "常规", "mix": {"surface": 29}}}
        catalog, first = self.save(self.data)
        profile = catalog.profiles[first]
        self.assertNotIn("accent", profile["palette"]["light"])
        self.assertEqual(profile["metrics"], self.builtins.tokens["metrics"])
        self.assertEqual(profile["mix"], {**self.builtins.tokens["mix"], "surface": 29})

    def test_conflicts_are_not_overwritten(self):
        self.save(self.data)
        saved = self.library / "harbor.tbtheme"
        before = saved.read_bytes()
        for edit in ({"name": "改名"}, {"id": "ocean"}, {"name": "Adwaita", "id": "new"}):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.save({**self.data, **edit})
        self.assertEqual(saved.read_bytes(), before)
        self.assertEqual([saved], list(self.library.iterdir()))

    def test_invalid_theme_does_not_publish_any_variant(self):
        for key, value in (("format", "Other"), ("version", 2), ("version", True), ("id", "../bad"),
                           ("name", "bad\nname"), ("variants", {}), ("variants.swell.name", "晨潮"),
                           ("variants.swell.metrics.radius", True), ("variants.swell.mix.selected", 101),
                           ("variants.swell.css", "@import url(file:///tmp/theme.css)"),
                           ("palette.light.window", "red"), ("palette.dark.ink", None)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                data = deepcopy(self.data)
                path = key.split(".")
                section = data
                for field in path[:-1]:
                    section = section[field]
                section[path[-1]] = value
                self.save(data)
        for content in (b'{"format":"a","format":"b"}', b"\xff", b"[" * 4000, b" " * (LIMIT + 1)):
            with self.assertRaises(ValueError):
                self.source.write_bytes(content)
                save_theme(self.builtins, self.library, self.source)
        self.assertFalse(list(self.library.glob("*")))

    def test_partial_write_and_foreign_path(self):
        with patch("themebridge.packages.os.link", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.save(self.data)
        self.assertFalse(list(self.library.iterdir()))
        saved = self.library / "harbor.tbtheme"
        saved.symlink_to(self.source)
        with redirect_stderr(io.StringIO()), self.assertRaises(ValueError):
            self.save(self.data)
        self.assertTrue(saved.is_symlink())
        saved.unlink()
        self.save(self.data)
        (self.library / "broken.tbtheme").write_text("{")
        with redirect_stderr(io.StringIO()) as warnings:
            catalog = load_themes(self.builtins, self.library)
        self.assertIn("broken.tbtheme", warnings.getvalue())
        self.assertIn(FIRST, catalog.styles)
