# SPDX-License-Identifier: GPL-3.0-or-later
"""用人工标注的逻辑坐标独立验证文件选择器的布局读取。"""
from copy import deepcopy
import unittest

from tools.visual.workspace.chooser import review


class ChooserTests(unittest.TestCase):
    def setUp(self):
        self.parts = {
            "sidebar": {"type": "SideBar_QMLTYPE_18", "rect": [21, 61, 140, 290]},
            "firstRow": {"rect": [27, 67, 128, 36], "icon": [41, 77, 16, 16],
                         "text": [65, 75, 75, 20], "baseline": 90.5},
            "buttons": {"type": "GtkButtonBox", "rect": [13, 347, 474, 40],
                        "actions": [[320, 347, 80, 40], [407, 347, 80, 40]]},
        }
        self.objects = {
            "chooser": {"rect": [1, 1, 498, 398]},
            "chooserCancel": {"rect": [320, 347, 80, 40]},
        }
        self.dialog = dict(window=dict(width=500, height=400, scale=2), objects=self.objects,
                           values=dict(choosing=True, chooserParts=self.parts), load=dict(direction="ltr"))

    def test_separate_window_dialog_sidebar_and_content(self):
        before = deepcopy(self.dialog)
        result = review(self.dialog)
        self.assertEqual(self.dialog, before)
        self.assertEqual(set(result), {"chooserSidebar", "chooserFirstRow", "chooserRowContent",
                                       "chooserButtons", "chooserCancelEdges"})
        self.assertTrue(all(r["status"] == "observed" for r in result.values()))
        self.assertEqual(result["chooserSidebar"]["source"], "SideBar")
        row = result["chooserFirstRow"]["metrics"]
        self.assertEqual((row["window.left"], row["outer.left"], row["sidebar.left"]), (27, 26, 6))
        content = result["chooserRowContent"]["metrics"]
        self.assertEqual((content["gap"], content["baseline"], content["padding.left"]), (8, 90.5, 14))
        buttons = result["chooserButtons"]
        self.assertEqual(buttons["position"], "bottom")
        self.assertEqual((buttons["metrics"]["outer.left"], buttons["metrics"]["actions.left"]), (12, 319))
        cancel = result["chooserCancelEdges"]["metrics"]
        self.assertEqual((cancel["window.bottom"], cancel["outer.bottom"]), (13, 12))

    def test_headerbar(self):
        self.parts["buttons"].update(headerBar=True, rect=[1, 1, 498, 50],
                                     actions=[[5, 6, 70, 40], [415, 6, 80, 40]])
        self.objects["chooserCancel"]["rect"] = [5, 6, 70, 40]
        buttons = review(self.dialog)["chooserButtons"]
        self.assertTrue(buttons["headerBar"])
        self.assertEqual(buttons["position"], "top")
        self.assertIn("标题栏", buttons["reason"])
        self.assertEqual(buttons["metrics"]["actions.top"], 5)

    def test_side_buttons(self):
        for x, side in ((10, "left"), (410, "right")):
            with self.subTest(side=side):
                self.parts["buttons"].update(rect=[x, 286, 80, 92], actions=[[x, 286, 80, 40], [x, 338, 80, 40]])
                self.objects["chooserCancel"]["rect"] = [x, 338, 80, 40]
                self.assertEqual(review(self.dialog)["chooserButtons"]["position"], side)

    def test_clipped_row_keeps_full_width(self):
        self.parts["firstRow"].update(rect=[27, 67, 225, 36], clip=[27, 67, 128, 36])
        metrics = review(self.dialog)["chooserFirstRow"]["metrics"]
        self.assertEqual((metrics["rect.width"], metrics["clip.width"], metrics["sidebar.right"]), (225, 128, -91))

    def test_rtl(self):
        self.parts["firstRow"]["icon"] = [145, 77, 10, 16]
        self.dialog["load"]["direction"] = "rtl"
        self.assertEqual(review(self.dialog)["chooserRowContent"]["metrics"]["gap"], 5)

    def assert_missing(self, record):
        self.assertEqual(record["status"], "missing")
        self.assertTrue(record["reason"])
        self.assertEqual(record["metrics"], {})

    def test_no_parts_cannot_be_reconstructed_from_cancel(self):
        self.parts.clear()
        records = review(self.dialog)
        self.assertEqual(records.pop("chooserCancelEdges")["status"], "observed")
        for record in records.values():
            self.assert_missing(record)

    def test_unmapped_or_invalid_frame(self):
        self.dialog["values"]["choosing"] = False
        for record in review(self.dialog).values():
            self.assert_missing(record)
        self.dialog["values"]["choosing"] = True
        for frame in (None, [0, 0, 20], [0, 0, 0, 20], [0, 0, float("nan"), 20], [550, 10, 30, 30]):
            with self.subTest(frame=frame):
                self.objects["chooser"]["rect"] = frame
                for record in review(self.dialog).values():
                    self.assert_missing(record)

    def test_unrelated_or_missing_group(self):
        for buttons in ([], [[320, 347, 80, 40]], [[120, 347, 80, 40], [218, 347, 80, 40]],
                        [[320, 347, 80, 40], [320, 347, 80, 40]]):
            with self.subTest(buttons=buttons):
                self.parts["buttons"]["actions"] = buttons
                self.assert_missing(review(self.dialog)["chooserButtons"])

    def test_missing_or_offscreen_row(self):
        for row in (None, {"rect": [200, 64, 120, 30]}, {"pending": True, "reason": "尚未分配"}):
            self.parts["firstRow"] = row
            result = review(self.dialog)
            self.assert_missing(result["chooserFirstRow"])
            self.assert_missing(result["chooserRowContent"])

    def test_incomplete_row_geometry_does_not_hide_row(self):
        for icon in (None, [0, 0, 0, 0], [201, 77, 16, 16]):
            self.parts["firstRow"]["icon"] = icon
            result = review(self.dialog)
            self.assert_missing(result["chooserRowContent"])
            self.assertEqual(result["chooserFirstRow"]["status"], "observed")
