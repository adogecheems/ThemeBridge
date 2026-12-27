# SPDX-License-Identifier: GPL-3.0-or-later
"""不启动桌面，用简单色块检验整窗测量和各项回归条件。"""
import unittest

import cairo

from tools.visual.reading_layout import deviations, measure


def sample(scale=1, row=44, gap=1, fill=0xc7e3e8, show_title=True):
    image = cairo.ImageSurface(cairo.FORMAT_RGB24, 480 * scale, 384 * scale)
    ctx = cairo.Context(image)
    ctx.scale(scale, scale)

    def box(x, y, w, h, rgb):
        ctx.set_source_rgb(*(v / 255 for v in rgb.to_bytes(3, "big")))
        ctx.rectangle(x, y, w, h)
        ctx.fill()

    box(0, 0, 480, 384, 0xfafafb)
    if show_title:
        box(24, 28, 70, 15, 0)
    box(410, 22, 46, 26, 0x2190a4)
    box(433, 25, 20, 20, 0xffffff)
    box(24, 62, 432, row * 3 + gap * 2, 0xffffff)
    box(24, 62 + row + gap, 432, row, fill)
    for i in range(3):
        box(40, 62 + i * (row + gap) + row // 2 - 7, 112, 14, 0)
    box(24, 245, 58, 15, 0)
    box(36, 293, 264, 4, 0x2190a4)
    box(289, 326, 64, 34, 0xe6e6e7)
    box(363, 326, 93, 34, 0x2190a4)
    return measure(image, scale)


class ReadingTests(unittest.TestCase):
    def test_original_height_gap_is_detected_at_both_scales(self):
        for scale in (1, 2):
            native = sample(scale)
            self.assertEqual(native["geometry"]["列表"], [62, 196])
            old = sample(scale, row=26, gap=0)
            self.assertEqual(old["geometry"]["列表"], [62, 140])
            self.assertTrue(any("列表坐标" in msg for msg in deviations(native, old)))

    def test_single_channel_threshold_and_missing_text(self):
        self.assertEqual(deviations(sample(), sample(2, fill=0xc7e4e8)), [])
        self.assertTrue(any("选区颜色" in msg for msg in deviations(sample(), sample(fill=0xc7e5e8))))
        with self.assertRaisesRegex(ValueError, "文字"):
            sample(show_title=False)
