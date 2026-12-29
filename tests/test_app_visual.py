# SPDX-License-Identifier: GPL-3.0-or-later
"""用独立失效样例核对真实应用验收的判据。"""
import unittest

from tools.visual.app_checks import check, focus_errors


class ApplicationTests(unittest.TestCase):
    def test_full_item_focus_is_required(self):
        bounds = [30, 160, 30, 96]
        sides = [[30, 32], [158, 160]]
        self.assertFalse(focus_errors(bounds, [sides, [[30, 32], [94, 96]]]))
        for vertical in ([], [[59, 61], [94, 96]], [[30, 31], [95, 96]]):
            with self.subTest(vertical=vertical):
                self.assertTrue(focus_errors(bounds, [sides, vertical]))

    def test_unmeasured_application_is_not_a_pass(self):
        ref = dict(errors=[], nautilus=dict(sidebar=0xebebed, browse=0xffffff,
                                          selected=0xe4e4e4, hover=0xf7f7f7, narrow=0xffffff))
        errors = check(dict(native=ref, standard=ref), ["qbittorrent"], "standard", "pink", False, False)
        self.assertTrue(any("qbittorrent" in error for error in errors))
