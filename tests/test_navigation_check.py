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

    def test_ink_requires_requested_foreground(self):
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, 20, 24)
        ctx = cairo.Context(image)
        ctx.set_source_rgb(1, 1, 1)
        ctx.paint()
        paint = dict(text="#0000ff", fill="#ffffff")
        rect = [1, 2, 8, 9]
        self.assertIsNone(check.ink(image, rect, 2, paint)["boundsPx"])
        for blue, expected in [(0, 0), (1, 12)]:
            ctx.set_source_rgb(0, 0, blue)
            ctx.rectangle(5, 6, 4, 3)
            ctx.fill()
            self.assertEqual(check.ink(image, rect, 2, paint),
                             dict(boundsPx=[3, 2, 4, 3], foregroundPixels=expected))
        with self.assertRaises(ValueError):
            check.ink(image, [1, 2, 12, 12], 2, paint)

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

    def test_hover_each_edge(self):
        from tools.visual.workspace.replay.navigation import TARGETS, points, verify
        rect = [2, 4, 80, 36]
        events = []
        for key in TARGETS:
            for edge, hover, pos in points(rect, 2):
                events.append(dict(key=key, edge=edge, hover=hover, pointPx=[v * 2 for v in pos],
                                   seq=len(events) + 2))
        self.assertEqual(events[2]["pointPx"][0], 163)
        self.assertEqual(events[3]["pointPx"][0], 164)
        self.assertEqual(events[7]["pointPx"][1], 80)
        report = dict(options=dict(scale=2), navigationHits=events, steps=[
            dict(step="network", state=dict(seq=1, objects={k: dict(rect=rect) for k in TARGETS}),
                 originPx=[0, 0]),
            dict(step="modify", input=dict(beforeSeq=17))])
        verify(report)
        events[3]["hover"] = True
        with self.assertRaisesRegex(ValueError, "right"):
            verify(report)
        events[3]["hover"] = False
        events.pop()
        with self.assertRaisesRegex(ValueError, "bottom"):
            verify(report)

    def test_pointer_color_and_snapshot_must_both_match(self):
        from tools.visual.workspace.replay.navigation import _region, _background
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, 190, 100)
        ctx = cairo.Context(image)
        ctx.set_source_rgb(0, 0, 1)
        ctx.rectangle(10, 12, 164, 72)
        ctx.fill()
        cropped = _region(image, [5, 6, 82, 36], 2)
        self.assertEqual((cropped.get_width(), cropped.get_height()), (164, 72))
        colors = _background(cropped, 2)
        self.assertEqual(colors, ["#0000ff"] * 2)
        with self.assertRaises(ValueError):
            _region(image, [20, 6, 82, 36], 2)
        profile = dict(horizontal=dict(states=dict(hover=dict(fill="#0000ff"), normal=dict(fill="#ffffff"))))
        inside = dict(key="nav.general", edge="left", before=12, seq=13, hover=True, colors=colors)
        outside = dict(inside, before=13, seq=14, hover=False, colors=["#ffffff"] * 2)
        self.assertEqual(check.hit_differences([inside, outside], profile), [])
        outside.update(hover=True, seq=13)
        self.assertIn("快照", check.hit_differences([inside, outside], profile)[0])
        outside.update(hover=False, seq=14, colors=colors)
        self.assertIn("实窗颜色", check.hit_differences([inside, outside], profile)[0])
