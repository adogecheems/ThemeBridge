# SPDX-License-Identifier: GPL-3.0-or-later
import unittest

from themebridge.navigation import resolve_navigation
from themebridge.navigation_layout import layout_navigation


def sample(orientation="horizontal", patch=None, **options):
    rules = resolve_navigation({"controls": {"navigation": patch or {}}}, {}, "variants.check")
    metrics = dict(width=240, advances=[12] * 5, line_height=18, ascent=14)
    return layout_navigation(rules.get(orientation, rules["horizontal"])["values"], orientation, **(metrics | options))


class LayoutTests(unittest.TestCase):
    def test_single_change(self):
        a, b = sample(), sample(patch={"gap": 12})
        self.assertEqual(a["rects"]["item"], [6, 6, 228, 36])
        self.assertEqual(a["rects"]["icon"], [20, 16, 16, 16])
        self.assertEqual(a["nextTop"], 44)
        self.assertEqual([x["rects"]["label"][0] for x in (a, b)], [44, 48])
        for key in ("item", "content", "focus", "selection", "icon", "hit", "clip"):
            self.assertEqual(a["rects"][key], b["rects"][key])
        self.assertEqual(a["lines"][0]["baseline"], b["lines"][0]["baseline"])

    def test_vertical_alignment_and_whole_item_focus(self):
        r = sample("vertical")["rects"]
        self.assertEqual(r["focus"], r["item"])
        self.assertEqual(r["focus"], [30, 30, 180, 54])
        self.assertEqual(r["icon"], [112, 36, 16, 16])
        self.assertEqual(r["label"][1], 60)
        self.assertEqual(r["hit"], r["selection"])

    def test_rtl_is_mirrored_with_stable_baseline(self):
        left = sample(width=211)
        right = sample(width=211, direction="rtl")
        for key in ("icon", "label", "item"):
            x, y, w, h = left["rects"][key]
            self.assertEqual(right["rects"][key], [211 - x - w, y, w, h])
        self.assertEqual(right["lines"][0]["rect"][0], 211 - 44 - 60)
        self.assertEqual(left["lines"][0]["baseline"], right["lines"][0]["baseline"])

    def test_wrap_keeps_every_segment_and_line_inside_content(self):
        for shape in ("horizontal", "vertical"):
            for width in (1, 111, 241, 512):
                for direction in ("ltr", "rtl"):
                    advances = [32, 20, 17, 35, 28, 14]
                    a = sample(shape, advances=advances, width=width, line_height=41,
                               ascent=33, direction=direction)
                    self.assertEqual(a["fits"], width >= a["minimumWidth"])
                    left, top, w, h = a["rects"]["content"]
                    cursor = 0
                    for line in a["lines"]:
                        x, y, length, height = line["rect"]
                        self.assertEqual(line["start"], cursor)
                        self.assertEqual(length, sum(advances[cursor:line["end"]]))
                        cursor = line["end"]
                        self.assertTrue(left <= x < x + length <= left + w)
                        self.assertTrue(top <= y < line["baseline"] <= y + height <= top + h)
                    self.assertEqual(cursor, len(advances))
                    self.assertEqual(a["requiredWidth"], max(width, a["minimumWidth"]))

    def test_absolute_edge_rounding_and_stroke(self):
        for ratio in (1, 1.25, 1.5, 2):
            a = sample(patch=dict(gap=0, iconSize=17, stroke=1, radius=100), scale=ratio)
            p = a["physical"]["rects"]
            self.assertEqual(p["icon"][0] + p["icon"][2], p["label"][0])
            self.assertEqual(a["radius"], 18)
        self.assertEqual(sample(scale=1.25)["physical"]["rects"]["item"], [8, 8, 285, 45])

    def test_independent_edges_and_minima(self):
        a = sample(patch=dict(margin=9, inset=3, paddingX=17, paddingY=11,
                              minHeight=56, minWidth=300, focusInset=3, focusWidth=4))
        self.assertEqual(a["minimumWidth"], 324)
        self.assertEqual(a["naturalWidth"], 324)
        self.assertEqual(a["rects"]["focus"], [15, 15, 294, 50])
        self.assertEqual(a["rects"]["item"], [12, 12, 300, 56])
        self.assertEqual(a["rects"]["icon"][0], 29)

    def test_invalid_measurements_have_paths(self):
        for kw in (dict(advances=[]), dict(advances=[True]), dict(width=0), dict(scale=float("nan")),
                   dict(line_height=2, ascent=3), dict(direction="left"), dict(orientation="left")):
            with self.subTest(kw=kw), self.assertRaisesRegex(ValueError, r"input\."):
                sample(**kw)
