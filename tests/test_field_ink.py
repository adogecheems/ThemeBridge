# SPDX-License-Identifier: GPL-3.0-or-later
"""模拟路径框内的笔画，验证吞字、空值和越界都会被检出。"""
import unittest

import cairo

from tools.visual.field_ink import difference, masks


def sample(width=96, scale=1, missing=False, left=12):
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, width*scale, 40*scale)
    cr = cairo.Context(surface)
    cr.scale(scale, scale)
    cr.set_source_rgb(1, 1, 1)
    cr.paint()
    if left is not None:
        cr.set_source_rgb(.1, .1, .1)
        for i in range(int(missing), 5):
            cr.rectangle(left+i*7, 10, 3, 17)
        cr.fill()
    return surface


class FieldInkTests(unittest.TestCase):
    def test_moving_content_preserves_all_strokes(self):
        for scale in (1, 2):
            small = masks(sample(96, scale), [0, 0, 96, 40], scale)
            wide = masks(sample(250, scale, left=75), [0.0, 0.0, 250.0, 40.0], scale)
            self.assertEqual(small, wide)
            self.assertEqual(set(small), {100, 135, 165})

    def test_missing_first_stroke(self):
        cropped = masks(sample(missing=True), [0, 0, 96, 40], 1)
        full = masks(sample(220), [0, 0, 220, 40], 1)
        for row in difference(cropped, full).values():
            self.assertEqual(row, dict(smallWidth=24, wideWidth=31, missing=51, extra=0))

    def test_reject_empty_clipped_or_outside(self):
        for left, width in ((None, 96), (4, 96), (12, 100)):
            with self.assertRaises(ValueError):
                masks(sample(left=left), [0, 0, width, 40], 1)
