# SPDX-License-Identifier: GPL-3.0-or-later
"""用局部退化检查同变体对照，确保整幅图差异统计不会掩盖控件问题。"""
from argparse import Namespace
from contextlib import redirect_stderr
import io
from pathlib import Path
import tempfile
import unittest

import cairo

from tools.visual.check import compare_frame


class ConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.args = Namespace(output=self.root, baseline=None, tolerance=255, native_limit=None)

    def draw(self, folder, name, *, scale=1, changes=()):
        path = Path("standard") / folder / f"{name}.png"
        (self.root / path.parent).mkdir(parents=True, exist_ok=True)
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, 256 * scale, 72 * scale)
        pixels = image.get_data().cast("I")
        pixels[0] = 0xffffff
        for x, y, color in changes:
            pixels[(y * image.get_width() + x) * scale] = color
        image.mark_dirty()
        image.write_to_png(str(self.root / path))
        return path

    def compare(self, name, *, key="qt6", scale=1, width=112, actual=(), reference=()):
        control, state = name.split("-")
        ref = self.draw("libadwaita", name, scale=scale, changes=reference)
        path = self.draw(key, name, scale=scale, changes=actual)
        probes = {str(p.parent): {"geometry": {control: [w, 34]}} for p, w in ((ref, 112), (path, width))}
        data = {"probes": probes, "errors": [], "comparisons": []}
        with redirect_stderr(io.StringIO()):
            compare_frame(self.args, data, path, path.parent.parent, key, control, state, scale, {"variant": ref})
        self.assertEqual(data["errors"], [])
        return data["comparisons"][0]

    def test_geometry_and_fill_limits_are_independent_of_heatmap(self):
        for scale in (1, 2):
            with self.subTest(scale=scale):
                ok = self.compare("button-normal", scale=scale, width=113, actual=[(89, 36, 0x010101)])
                self.assertFalse(ok["failed"])
                bad = self.compare("button-normal", scale=scale, width=114, actual=[(89, 36, 0x000200)])
                self.assertEqual(bad["changed"], 0)
                self.assertTrue(bad["failed"])
                self.assertEqual(len(bad["problems"]), 2)

    def test_focus_must_surround_the_right_control(self):
        for scale in (1, 2):
            for key in ("qt6", "libadwaita"):
                self.draw(key, "slider-normal", scale=scale)
            ring = [(116, 36, 0x4080a0), (139, 36, 0x4080a0)]
            track = [(24, 36, 0x4080a0), (231, 36, 0x4080a0)]
            for actual in ([], track, ring):
                row = self.compare("slider-focus", scale=scale, actual=actual, reference=ring)
                self.assertEqual(row["failed"], actual != ring)

    def test_clipped_focus_corners_fail_with_correct_center_span(self):
        for key in ("qt6", "libadwaita"):
            self.draw(key, "switch-normal")
        middle = [(102, 36, 0x4080a0), (153, 36, 0x4080a0)]
        ring = middle + [(109, 23, 0x4080a0), (146, 23, 0x4080a0)]
        for actual in (middle, ring):
            row = self.compare("switch-focus", actual=actual, reference=ring)
            self.assertEqual(row["failed"], actual != ring)

    def test_disabled_label_is_measured_separately_from_fill(self):
        row = self.compare("suggested-disabled", actual=[(105, 32, 0xc6e2e7)], reference=[(100, 31, 0xfdfdfd)])
        self.assertTrue(row["failed"])
        self.assertIn("文字", row["problems"][0])

    def test_gtk3_tab_press_checks_the_fill_even_if_a_label_changed(self):
        self.draw("gtk3", "tabs-hover")
        self.draw("libadwaita", "tabs-hover")
        row = self.compare("tabs-pressed", key="gtk3", actual=[(31, 30, 0xffffff)],
                           reference=[(15, 28, 0x208da0)])
        self.assertTrue(row["failed"])
        self.assertIn("取色", row["problems"][0])

    def test_gtk3_hover_cannot_replace_press(self):
        self.draw("gtk3", "switch-hover")
        self.draw("libadwaita", "switch-hover")
        row = self.compare("switch-pressed", key="gtk3", reference=[(113, 36, 0x208da0)])
        self.assertTrue(row["failed"])
        self.assertIn("悬停", row["problems"][-1])
        row = self.compare("switch-pressed", key="gtk3", actual=[(113, 36, 0x404040)])
        self.assertFalse(any("悬停" in problem for problem in row["problems"]))
        self.assertTrue(row["failed"])
