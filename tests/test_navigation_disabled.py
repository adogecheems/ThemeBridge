# SPDX-License-Identifier: GPL-3.0-or-later
"""禁用颜色已经解析，GTK 4 仅在已接管的禁用导航项上取消重复滤镜。"""
from pathlib import Path
import unittest

from themebridge.catalog import load_catalog
from themebridge.definition import resolve_theme
from themebridge.gtk_navigation_css import _sizes, navigation_css
from themebridge.packages import read_theme


ROOT = Path(__file__).resolve().parents[1]


class DisabledNavigationTests(unittest.TestCase):
    def test_gtk4_cancels_disabled_filter_only_within_declared_navigation(self):
        source = read_theme(ROOT / "tests/fixtures/navigation.tbtheme")
        item = resolve_theme(source, load_catalog(ROOT).tokens)["standard"]
        values = item["controls"]["navigation"]["horizontal"]["values"]
        role = ["box.navigation-sidebar"]
        rule = _sizes(role, " > button.toggle", values, True, False)
        self.assertEqual([line for line in rule.splitlines() if "filter:" in line],
                         ["box.navigation-sidebar > button.toggle:disabled { filter: none; }"])
        self.assertNotIn("filter: none;", _sizes(["box.sidebar"], " > button.toggle", values, True, True))
        self.assertFalse(navigation_css({"controls": {}}, "light"))
