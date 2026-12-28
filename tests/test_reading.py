# SPDX-License-Identifier: GPL-3.0-or-later
"""不启动桌面，用简单色块检验整窗测量和各项回归条件。"""
import argparse
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cairo

from themebridge import core
from themebridge.engines import KIRIGAMI_PLUGIN, REGISTRY
from tools.visual.reading import add_frameworks, verify_qt_plugins
from tools.visual.reading_layout import deviations, focus_ring, measure


def sample(scale=1, row=44, gap=1, fill=0xc7e3e8, show_title=True, omit="", title_color=0):
    image = cairo.ImageSurface(cairo.FORMAT_RGB24, 480 * scale, 384 * scale)
    ctx = cairo.Context(image)
    ctx.scale(scale, scale)

    def box(x, y, w, h, rgb):
        ctx.set_source_rgb(*(v / 255 for v in rgb.to_bytes(3, "big")))
        ctx.rectangle(x, y, w, h)
        ctx.fill()

    box(0, 0, 480, 384, 0xfafafb)
    if show_title:
        box(24, 28, 70, 15, title_color)
    box(344, 28, 58, 15, 0)
    box(410, 22, 46, 26, 0x2190a4)
    box(433, 25, 20, 20, 0xffffff)
    box(24, 62, 432, row * 3 + gap * 2, 0xffffff)
    box(24, 62 + row + gap, 432, row, fill)
    for i in range(3):
        box(40, 62 + i * (row + gap) + row // 2 - 7, 112, 14, 0)
    box(24, 245, 58, 15, 0)
    if omit != "百分数":
        box(420, 245, 34, 15, 0)
    box(36, 293, 261, 4, 0x2190a4)
    if omit != "未读轨道":
        box(317, 293, 127, 4, 0xdcdcdc)
    if omit != "滑块圆钮":
        box(297, 285, 20, 20, 0xffffff)
    box(289, 326, 64, 34, 0xe6e6e7)
    box(363, 326, 93, 34, 0x2190a4)
    # 模拟大圆角在顶边和底边占用的区域。
    for y in (326, 359):
        box(289, y, 12, 1, 0xfafafb)
        box(444, y, 12, 1, 0xfafafb)
    box(308, 336, 26, 14, 0)
    if omit != "主按钮":
        box(380, 336, 58, 14, 0xffffff)
    return measure(image, scale)


class ReadingTests(unittest.TestCase):
    def test_optional_platform_is_only_skipped_by_default_when_absent(self):
        def parse(*args):
            parser = argparse.ArgumentParser()
            add_frameworks(parser)
            return parser.parse_args(args).framework

        with tempfile.TemporaryDirectory() as folder, patch.object(core, "BUNDLE", Path(folder)):
            self.assertNotIn("kirigami", parse())
            self.assertIn("quick", parse())
            self.assertEqual(parse("--framework", "kirigami"), ["kirigami"])
            plugin = Path(folder) / KIRIGAMI_PLUGIN
            plugin.parent.mkdir(parents=True)
            plugin.touch()
            self.assertIn("kirigami", parse())

    def test_kirigami_checks_both_plugins_in_the_preview_process(self):
        def mapping(key):
            path = (core.BUNDLE / REGISTRY[key].files[0]).resolve()
            return f"1000-2000 r-xp 0000 00:00 42   {path}\n"

        quick, platform = mapping("quick"), mapping("kirigami")
        verify_qt_plugins(REGISTRY["quick"], quick)
        verify_qt_plugins(REGISTRY["kirigami"], platform + quick)
        for partial in (quick, platform, quick + platform.replace(".so", ".so.old"),
                        quick + platform.replace("r-xp", "r--p")):
            with self.assertRaisesRegex(RuntimeError, "未加载指定 Qt 插件"):
                verify_qt_plugins(REGISTRY["kirigami"], partial)

    def test_original_height_gap_is_detected_at_both_scales(self):
        for scale in (1, 2):
            native = sample(scale)
            self.assertEqual(native["geometry"]["列表"], [62, 196])
            for button in ("主按钮", "重置"):
                self.assertEqual(native["geometry"][button][:2], [326, 360])
            old = sample(scale, row=26, gap=0)
            self.assertEqual(old["geometry"]["列表"], [62, 140])
            self.assertTrue(any("列表坐标" in msg for msg in deviations(native, old)))

    def test_single_channel_threshold_and_missing_text(self):
        self.assertEqual(deviations(sample(), sample(2, fill=0xc7e4e8)), [])
        self.assertTrue(any("选区颜色" in msg for msg in deviations(sample(), sample(fill=0xc7e5e8))))
        self.assertTrue(any("标题文字颜色" in msg for msg in deviations(sample(), sample(title_color=2))))
        with self.assertRaisesRegex(ValueError, "文字"):
            sample(show_title=False)

    def test_missing_slider_and_button_content(self):
        for name in ("主按钮", "百分数", "滑块圆钮", "未读轨道"):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                sample(omit=name)

    def test_button_interior_is_not_keyboard_focus(self):
        before = cairo.ImageSurface(cairo.FORMAT_RGB24, 340, 416)
        after = cairo.ImageSurface(cairo.FORMAT_RGB24, 340, 416)
        ctx = cairo.Context(after)
        ctx.set_source_rgb(1, 1, 1)
        ctx.rectangle(223, 358, 93, 34)
        ctx.fill()
        bounds = [358, 392, 223, 316]
        self.assertFalse(focus_ring(before, after, 1, bounds))
        ctx.rectangle(221, 356, 97, 38)
        ctx.stroke()
        self.assertTrue(focus_ring(before, after, 1, bounds))
