# SPDX-License-Identifier: GPL-3.0-or-later
"""用真实截图取色验证文件管理器的回归判定。"""
import unittest

from tools.visual.files import check


class BrowserTests(unittest.TestCase):
    native = dict(sidebar=0xebebed, browse=0xffffff, selected=0xe4e4e4,
                  hover=0xf7f7f7, narrow=0xffffff)

    def test_browser_and_narrow_search_are_independent_of_sidebar(self):
        actual = dict(sidebar=0xe7d2de, browse=0xfdf6f9, selected=0xf2cadd,
                      hover=0xf8e4ee, narrow=0xfdf6f9)
        self.assertFalse(check(self.native, actual, "enhanced", 0xd56199, False))
        for role in ("sidebar", "browse", "narrow", "selected", "hover"):
            with self.subTest(role=role):
                previous = actual | {role: self.native[role]}
                errors = check(self.native, previous, "enhanced", 0xd56199, False)
                self.assertTrue(any(e.startswith(role) for e in errors))

    def test_soft_hover_is_neutral_and_selection_follows_accent(self):
        dark = dict(sidebar=0x2e2e32, browse=0x1d1d20, selected=0x3b3b3d,
                    hover=0x262629, narrow=0x1d1d20)
        actual = dict(sidebar=0x363037, browse=0x201e22, selected=0x3f2936,
                      hover=0x2f2d31, narrow=0x201e22)
        self.assertFalse(check(dark, actual, "soft", 0xd56199, True))
        self.assertTrue(check(dark, actual, "soft", 0x2190a4, True))
        self.assertTrue(check(dark, actual, "standard", 0xd56199, True))
