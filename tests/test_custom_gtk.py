# SPDX-License-Identifier: GPL-3.0-or-later
"""Check portable GTK resources against the bundled engine and real CSS parsers."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from themebridge.catalog import load_catalog
from themebridge.custom_gtk import render_gtk, render_overlay
from themebridge.packages import read_theme, register

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "build/bundle"


@unittest.skipUnless((BUNDLE / "themes").is_dir(), "先构建主题包")
class ImportedGtkTests(unittest.TestCase):
    def render(self, sample):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        catalog = load_catalog(ROOT)
        style = register(catalog, read_theme(ROOT / "examples" / sample))
        self.profile = catalog.profiles[style]
        self.name = catalog.theme_name("blue", False, style)
        self.theme = self.root / self.name
        self.theme.mkdir()
        render_gtk(BUNDLE, self.theme, "blue", False, self.profile)

    def test_standalone_and_thumbnail_use_the_same_palette(self):
        self.render("harbor.tbtheme")
        self.assertIn(f"GtkTheme={self.name}", (self.theme / "index.theme").read_text().splitlines())
        overlay = self.root / "thumbnail"
        overlay.mkdir()
        render_overlay(BUNDLE / "themes/ThemeBridge-blue", overlay, self.profile)
        for sheet in ("gtk-4.0/accent-widgets.css", "gtk-4.0/tokens.css"):
            self.assertEqual((self.theme / sheet).read_bytes(), (overlay / sheet).read_bytes())
        tokens = (self.theme / "gtk-4.0/tokens.css").read_text()
        for mode, sheet in (("light", "gtk.css"), ("dark", "gtk-dark.css")):
            palette = self.profile["palette"][mode]
            gtk3 = (self.theme / "gtk-3.0" / sheet).read_text()
            self.assertIn(f"@define-color accent_bg_color {palette['accent']};", gtk3)
            self.assertIn(f"@define-color tb_border {palette['border']};", gtk3)
            self.assertIn("background-color: @tb_suggested;", gtk3)
            self.assertIn("image(@tb_tree_selected)", gtk3)
            self.assertIn(f"--accent-bg-color: {palette['accent']};", tokens)
            self.assertIn(f"--window-bg-color: {palette['window']};", tokens)

    def test_system_accent_and_relocatable_stylesheets(self):
        self.render("paper.tbtheme")
        self.assertNotIn("--accent-bg-color:", (self.theme / "gtk-4.0/tokens.css").read_text())
        self.assertFalse(any(p.is_symlink() for p in self.theme.rglob("*")))
        moved = self.theme.rename(self.root / "moved")
        # GTK 3 and GTK 4 must run in separate processes. No display is needed.
        script = """
import gi, sys
gi.require_version('Gtk', sys.argv[1])
from gi.repository import Gtk
for path in sys.argv[2:]:
    parser = Gtk.CssProvider()
    errors = []
    parser.connect('parsing-error', lambda _, section, error: errors.append(error.message))
    parser.load_from_path(path)
    if errors:
        sys.exit(f"{path}: {errors}")
"""
        env = dict(os.environ, HOME=str(self.root), GSETTINGS_BACKEND="memory",
                   XDG_CONFIG_HOME=str(self.root / "config"), XDG_DATA_HOME=str(self.root / "data"),
                   XDG_CACHE_HOME=str(self.root / "cache"))
        for key in ("DISPLAY", "WAYLAND_DISPLAY", "GTK_THEME", "GTK_MODULES"):
            env.pop(key, None)
        for version in ("3.0", "4.0"):
            sheets = [moved / f"gtk-{version}" / name for name in ("gtk.css", "gtk-dark.css")]
            subprocess.run([sys.executable, "-c", script, version, *sheets], check=True, env=env, timeout=30)
