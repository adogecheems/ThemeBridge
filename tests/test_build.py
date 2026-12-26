# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the real bundle without writing into it or changing desktop settings."""
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import build


@unittest.skipUnless((build.TARGET / "styles.json").is_file(), "先构建主题包")
class BundleTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in (*build.INPUTS, "qt", "samples"):
            (self.root / name).symlink_to(build.TARGET / name)
        self.themes = self.root / "themes"
        self.themes.mkdir()
        self.catalog = build.load_catalog(self.root)
        for name in self.catalog.themes:
            (self.themes / name).symlink_to(build.TARGET / "themes" / name)

    def test_missing_theme_rejected_at_build_and_deployment(self):
        from themebridge.core import validate
        validate(self.root)
        for style in self.catalog.styles:
            with self.subTest(style=style):
                name = self.catalog.theme_name("slate", True, style)
                link = self.themes / name
                link.unlink()
                try:
                    with self.assertRaisesRegex(FileNotFoundError, name):
                        build.verify(self.root)
                    with self.assertRaisesRegex(RuntimeError, name):
                        validate(self.root)
                finally:
                    link.symlink_to(build.TARGET / "themes" / name)

    def test_wrong_style_parameters_rejected(self):
        theme = self.themes / self.catalog.themes[-1]
        original = theme.readlink()
        theme.unlink()
        shutil.copytree(original, theme)
        (theme / "gtk-4.0/tokens.css").write_text(":root { --wrong: 1px; }")
        with self.assertRaisesRegex(SystemExit, theme.name):
            build.verify(self.root)
