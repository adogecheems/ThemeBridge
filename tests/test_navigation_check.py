# SPDX-License-Identifier: GPL-3.0-or-later
"""独立量取原图，错位的四边、输入方向和单项覆盖不能漏报。"""
from pathlib import Path
import unittest

import cairo

from tools.visual import navigation_check as check


class NavigationChecks(unittest.TestCase):
    def test_rounds_and_cases(self):
        cases = check.plan(1, False, False, False, False)
        self.assertEqual(len(cases), 28)
        folders = {check.case_folder(Path(), key, case) for key, case in cases.items()}
        self.assertEqual(len(folders), 28)
        self.assertIn(Path("wide/cases/gtk4/classic/settings/soft-blue-default-1x/run-1"), folders)

    def test_horizontal_and_vertical(self):
        first = dict(rect=[6, 6, 82, 36], icon=[20, 16, 16, 16], text=[44, 13, 30, 22], baseline=30)
        other = dict(rect=[6, 44, 82, 36])
        result = check.geometry(first, other, False, False)
        self.assertEqual((result["gap"], result["rowGap"], result["relativeBaseline"]), (8, 2, 24))
        rtl = dict(first, icon=[58, 16, 16, 16], text=[20, 13, 30, 22])
        self.assertEqual(check.geometry(rtl, other, False, True)["gap"], 8)
        stacked = dict(rect=[74, 30, 42, 58], icon=[87, 36, 16, 16], text=[80, 60, 30, 22])
        result = check.geometry(stacked, dict(rect=[30, 30, 42, 58]), True, True)
        self.assertEqual((result["gap"], result["rowGap"]), (8, 2))
        self.assertIsNone(result["relativeBaseline"])

    def test_focus_and_missing_right(self):
        for scale in (1, 2):
            image = cairo.ImageSurface(cairo.FORMAT_RGB24, 40 * scale, 32 * scale)
            ctx = cairo.Context(image)
            ctx.scale(scale, scale)
            ctx.set_source_rgb(0, 1, 0)
            ctx.paint()
            ctx.set_source_rgb(0, 0, 1)
            ctx.rectangle(2, 2, 36, 28)
            ctx.fill()
            rect = [0, 0, 40, 32]
            samples = check.edges(image, rect, scale, 2)
            self.assertEqual(samples, [["#00ff00"] * 4] * (2 * scale) + [["#0000ff"] * 4])
            ctx.rectangle(38, 0, 2, 32)
            ctx.fill()
            self.assertEqual(check.edges(image, rect, scale, 2)[0].count("#00ff00"), 3)
            with self.assertRaises(ValueError):
                check.edges(image, [-1, 0, 40, 32], scale, 2)

    def test_channel_tolerance(self):
        self.assertTrue(check.matches("#fe0200", "#ff0100"))
        self.assertFalse(check.matches("#fd0200", "#ff0100"))

    def test_no_substitution_when_missing(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            report = check.review(Path(tmp), check.plan(1, False, False, False, False))
            self.assertEqual(report["counts"]["failed"], 28)
            self.assertEqual(report["counts"]["pairErrors"], 14)
            self.assertEqual(report["counts"]["crossFramework"], 4)
