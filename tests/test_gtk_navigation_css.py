# SPDX-License-Identifier: GPL-3.0-or-later
"""普通 GTK 主题入口的结构匹配、颜色回退与继承。"""
from copy import deepcopy
from pathlib import Path
import unittest

from themebridge.catalog import Catalog, load_catalog
from themebridge.custom_gtk import gtk3_overrides, render_tokens
from themebridge.gtk_navigation_css import navigation_css
from themebridge.packages import read_theme, register

ROOT = Path(__file__).resolve().parents[1]


class GtkNavigationCssTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog(ROOT)
        self.data = read_theme(ROOT / "tests/fixtures/navigation.tbtheme")

    def test_absent_navigation_has_no_new_selectors(self):
        profile = deepcopy(self.catalog.profiles["standard"])
        del profile["controls"]
        self.assertNotIn("box.navigation-sidebar", render_tokens(profile))
        self.assertEqual(navigation_css(profile, "light", gtk3=True), "")

    def test_only_navigation_receives_dimensions(self):
        register(self.catalog, self.data)
        profile = self.catalog.profiles["user-navigation-wide"]
        css = render_tokens(profile)
        self.assertIn("box.navigation-sidebar > button.toggle > box { border-spacing: 12px;", css)
        self.assertIn("box.linked:first-child > button.toggle > box { border-spacing: 8px;", css)
        self.assertNotIn("\nbox.linked", css)
        self.assertIn("prefers-contrast: no-preference", css)
        css3 = gtk3_overrides(profile, False)
        self.assertIn("image + label { margin-left: 12px;", css3)
        self.assertIn("image + label { margin-right: 12px;", css3)
        self.assertIn("image + label { margin-top: 8px;", css3)
        self.assertNotIn("-gtk-icon-size", css3)

    def test_state_specific_icon_always_resets_and_uses_dynamic_accent(self):
        self.data["defaults"]["controls"]["navigation"]["states"] = {
            "normal": {"icon": "#abeedd"}, "selected": {"text": "@ink", "icon": "@accent"}}
        catalog = Catalog(self.catalog.tokens)
        profile = catalog.profiles[register(catalog, self.data)]
        for gtk3 in (True, False):
            css = navigation_css(profile, "light", gtk3=gtk3)
            self.assertIn("button.toggle > box > image { color: #abeedd;", css)
            self.assertIn("button.toggle:hover > box > image { color: #2e2e32;", css)
            self.assertIn("button.toggle:checked > box > image { color: @accent_bg_color;", css)
            self.assertIn("color: @accent_color;", css)
            self.assertNotIn("button.toggle:checked > box > image { color: @accent_color;", css)
