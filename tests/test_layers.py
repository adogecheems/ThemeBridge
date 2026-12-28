# SPDX-License-Identifier: GPL-3.0-or-later
"""用最小反例检验分栏判定。真实窗口由 tools/check-visual.sh --case layers 采集。"""
import unittest

import cairo

from tools.visual.layer_layout import measure, verify


class LayerTests(unittest.TestCase):
    def setUp(self):
        self.image = cairo.ImageSurface(cairo.FORMAT_RGB24, 1240, 640)
        self.ctx = cairo.Context(self.image)
        self.ctx.scale(2, 2)
        for x, color in ((0, 0xebebed), (160, 0xf3f3f5)):
            self.fill(x, 0, 159, 320, color)
            self.fill(x + 159, 0, 1, 320, 0xdbdbdd)
            self.fill(x + 6, 52, 148, 36, 0xdddddd)
        self.fill(320, 0, 300, 320, 0xffffff)
        self.fill(328, 76, 54, 4, 0xd56199)

    def fill(self, x, y, w, h, rgb):
        self.ctx.set_source_rgb(*((rgb >> shift & 255) / 255 for shift in (16, 8, 0)))
        self.ctx.rectangle(x, y, w, h)
        self.ctx.fill()

    def layout(self, state="normal"):
        return measure(self.image, 620, 2, state, accent=0xd56199)

    def test_one_physical_pixel_in_divider(self):
        _, boxes, errors = self.layout()
        self.assertFalse(errors)
        self.assertEqual(boxes["标签下划线"], [328, 382, 76, 80])
        self.fill(319.5, 1, .5, .5, 0xffffff)
        self.assertIn("次侧栏分隔线缺失或被遮挡", self.layout()[2])

    def test_flat_background_and_tab_strip(self):
        self.fill(0, 0, 620, 46, 0xf9f4f8)
        self.fill(320, 46, 300, 30, 0xf9f4f8)
        self.fill(160, 274, 159, 46, 0xf9f4f8)
        errors = self.layout()[2]
        self.assertIn("主侧栏顶栏未延续分区底色", errors)
        self.assertIn("次侧栏底栏未延续分区底色", errors)
        self.assertIn("内嵌标签栏遮盖正文底色", errors)

    def test_selected_tab_too_short_even_with_correct_underline(self):
        self.fill(328, 43, 54, 33, 0xf3d0e1)
        colors, reference, errors = self.layout()
        self.assertFalse(errors)
        self.fill(328, 43, 54, 3, 0xffffff)
        current, boxes, errors = self.layout()
        self.assertFalse(errors)
        self.assertEqual(boxes["标签下划线"], reference["标签下划线"])
        self.assertEqual(boxes["标签选中"], [328, 382, 46, 76])
        issues = verify(current, boxes, colors, (colors, reference), "standard", "normal", 0xd56199)
        self.assertEqual(len(issues), 1)
        self.assertIn("标签选中边界", issues[0])

    def test_switch_requires_new_selection(self):
        errors = self.layout("changed")[2]
        self.assertIn("主侧栏选中行错误或导航背景重复染色", errors)
        self.assertIn("选中标签缺少强调色下划线", errors)

    def test_identical_but_wrong_reference(self):
        native, boxes, _ = self.layout()
        colors = dict(native, 主侧栏=0xeae4e9, 次侧栏=0xeae4e9)
        issues = verify(colors, boxes, native, (colors, boxes), "soft", "normal", 0xd56199)
        self.assertIn("主次侧栏层次不符", issues)
        self.assertTrue(any("按原生底色" in message for message in issues))
        independent = dict(native, 次侧栏=native["主侧栏"])
        self.assertFalse(verify(colors, boxes, independent, None, "soft", "isolated", 0xd56199))
