# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from themebridge.definition import resolve_theme
from themebridge.rules import parse_json
from tools.visual.navigation_review import check_focus, inspect_theme, render

ROOT = Path(__file__).resolve().parents[1]


class NavigationReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plans = inspect_theme("navigation.tbtheme", "selected+focus")
        cls.tokens = parse_json((ROOT / "tokens.json").read_text())

    def test_focus_must_have_four_correct_edges(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "case.png"
            sample = self.plans["standard"]
            expected = sample["layout"]["rects"]["item"]
            color = sample["frames"][0]["values"]["focus"]
            check_focus(render(sample, path), expected, color, 2)
            for edge, rect in (("左", [7, 6, 227, 36]), ("右", [6, 6, 227, 36]),
                               ("上", [6, 7, 228, 35]), ("下", [6, 6, 228, 35]),
                               ("左", sample["layout"]["lines"][0]["rect"])):
                bad = deepcopy(sample)
                bad["frames"][0]["paint"][-2]["rect"] = rect
                with self.subTest(rect=rect), self.assertRaisesRegex(ValueError, "焦点" + edge):
                    check_focus(render(bad, path), expected, color, 2)

    def test_only_label_pixels_move(self):
        with tempfile.TemporaryDirectory() as folder:
            pictures = [render(self.plans[k], Path(folder) / f"{k}.png") for k in ("standard", "wide")]
            a, b = [bytes(picture.get_data()) for picture in pictures]
            self.assertNotEqual(a, b)
            for y in range(96):
                offset = y * 240 * 4
                self.assertEqual(a[offset:offset + 44 * 4], b[offset:offset + 44 * 4])
                self.assertEqual(a[offset + 44 * 4:offset + 106 * 4],
                                 b[offset + 48 * 4:offset + 110 * 4])
                self.assertEqual(a[offset + 110 * 4:offset + 240 * 4],
                                 b[offset + 110 * 4:offset + 240 * 4])

    def test_outline_radius_and_unsupported_button_effects(self):
        data = parse_json((ROOT / "tests/fixtures/navigation.tbtheme").read_text())
        controls = data["defaults"]["controls"]
        controls["navigation"].update(stroke=1, radius=9)
        result = resolve_theme(data, self.tokens)["standard"]
        self.assertEqual(result["controls"]["navigation"]["horizontal"]["values"]["radius"], 9)
        for field in ("border", "borderWidth", "gradient", "innerShadow", "outerShadow"):
            controls["button"] = {field: 1}
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, r"controls\.button\." + field):
                resolve_theme(data, self.tokens)
