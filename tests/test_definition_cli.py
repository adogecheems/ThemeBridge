# SPDX-License-Identifier: GPL-3.0-or-later
"""检查草稿命令的输入边界和随附样例，不接入主题库。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from themebridge.packages import LIMIT

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/check_theme_definition.py"
EXAMPLE = ROOT / "tests/fixtures/lakeside.tbtheme"


class DefinitionCommandTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.raw = EXAMPLE.read_bytes()

    def check_input(self, raw, *args, error=None):
        env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / "config"),
                   XDG_DATA_HOME=str(self.home / "data"), XDG_CACHE_HOME=str(self.home / "cache"),
                   GSETTINGS_BACKEND="memory")
        run = subprocess.run([sys.executable, "-I", "-B", TOOL, *args], cwd=self.home, env=env,
                             input=raw, capture_output=True, timeout=10)
        self.assertEqual(list(self.home.iterdir()), [])
        self.assertEqual(run.returncode, int(error is not None), run.stderr.decode())
        if error is not None:
            self.assertIn(error, run.stderr.decode())
            self.assertEqual(run.stdout, b"")
        else:
            self.assertEqual(run.stderr, b"")
            return json.loads(run.stdout)

    def test_only_light_button_changes_and_removing_override_restores_it(self):
        result = self.check_input(b"\xef\xbb\xbf" + self.raw)
        mist, water = result["mist"], result["water"]
        self.assertEqual(mist["controls"]["button"]["background"],
                         {"light": "#e6ebef", "dark": "#314b60"})
        self.assertEqual(water["controls"]["button"]["background"],
                         {"light": "#b9def5", "dark": "#314b60"})
        self.assertEqual(water["palette"]["dark"]["button"], "#34404b")

        sample = json.loads(self.raw)
        del sample["variants"]["water"]["controls"]["button"]["background"]["light"]
        restored = self.check_input(json.dumps(sample).encode(), "--variant", "water")
        water["controls"]["button"]["background"]["light"] = "#e6ebef"
        self.assertEqual(restored, {"water": water})
        self.assertEqual(water, mist | {"name": "湖水"})

    def test_filter_does_not_hide_invalid_variant(self):
        self.check_input(self.raw, "--variant", "missing", error="missing")
        bad = self.raw.replace(b"#b9def5", b"blue")
        self.check_input(bad, "--variant", "mist", error="variants.water.controls.button.background.light")

    def test_rejects_old_format_duplicate_keys_and_invalid_streams(self):
        self.check_input(b'{"format":"ThemeBridge","version":1}', error="version")
        duplicate = self.raw.replace(b'"light": "#b9def5"', br'"light": "#000000", "l\u0069ght": "#b9def5"')
        self.check_input(duplicate, error="variants.water.controls.button.background.light")
        self.check_input(self.raw.ljust(LIMIT + 1), error="64 KiB")
        self.check_input(b"\xff", error="UTF-8")
        self.check_input(b'{"format":', error="JSON")
