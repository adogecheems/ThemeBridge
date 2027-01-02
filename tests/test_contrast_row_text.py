# SPDX-License-Identifier: GPL-3.0-or-later
"""固定实际前景和行底，验证字形测量与轮廓取样分离。"""
import unittest

from tools.visual.contrast_rows import row_ink


class CardTypography(unittest.TestCase):
    def test_same_ink_can_move_or_gain_weight(self):
        for scale in (1, 2):
            width = 256 * scale
            for ink, fill in ((0x282d32, 0xc7e3e8), (0xffffff, 0x2e4a52)):
                image = [fill] * (width * 72 * scale)

                def measure():
                    return row_ink(image, width, scale, ink, fill)

                image[24 * scale * width + 24 * scale] = ink
                self.assertIsNone(measure(), "焦点圆角进入文字测量")
                start = 30 * scale * width + 32 * scale
                image[start] = ink
                first = measure()
                self.assertEqual(first["bounds"], [32 * scale, 30 * scale, 32 * scale + 1, 30 * scale + 1])
                image[start + 1] = ink
                self.assertEqual(measure()["pixels"], 2)
                image[start] = fill
                self.assertNotEqual(first["bounds"], measure()["bounds"])
                self.assertEqual(first["pixels"], measure()["pixels"])
