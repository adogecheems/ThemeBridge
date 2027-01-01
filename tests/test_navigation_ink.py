# SPDX-License-Identifier: GPL-3.0-or-later
"""颜色单项覆盖既要命中目标，也要保持其他部分的原始像素。"""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.visual import navigation_ink as probe


class NavigationInkTests(unittest.TestCase):
    def test_inputs(self):
        plan = probe.cases()
        self.assertEqual(len(plan), 42)
        for key, opts in plan.items():
            group, part = key.rsplit("/", 1)
            original = plan[group + "/original"]
            if part != "original":
                copy = deepcopy(opts)
                nav = copy["navigation"]["theme"]["defaults"]["controls"]["navigation"]
                self.assertEqual(nav.pop("states"), {"selected": {part: "#8a1543"}})
                self.assertEqual(copy, original)
                colors = json.loads(probe.runtime(opts)[0])["horizontal"]["states"]["selected+focus"]
                self.assertEqual(colors[part], "#8a1543")
                self.assertNotEqual(colors["icon"], colors["text"])
        plan = probe.cases(2, True, True, True, True, "qt5", "modern")
        self.assertEqual(len(plan), 3)
        self.assertEqual(len({probe.runtime(opts)[1] for opts in plan.values()}), 1)

    def test_only_the_requested_pixels_change(self):
        record = dict(color="#112233", sha256="first", foregroundPixels=12)
        base = dict(vertical=dict(geometry=[1, 2, 3, 4], text=record, icon=dict(record)))
        changed = deepcopy(base)
        self.assertTrue(probe.compare(base, changed, "text", False))
        self.assertFalse(probe.compare(base, changed, "text", True))
        changed["vertical"]["text"]["color"] = "#908070"
        self.assertTrue(probe.compare(base, changed, "text", False))
        changed["vertical"]["text"]["sha256"] = "second"
        self.assertFalse(probe.compare(base, changed, "text", False))
        self.assertTrue(probe.compare(base, changed, "text", True))
        changed["vertical"]["icon"]["sha256"] = "third"
        changed["vertical"]["geometry"][0] += 1
        self.assertEqual(len(probe.compare(base, changed, "text", False)), 2)

    def test_missing_evidence(self):
        with TemporaryDirectory() as tmp:
            result = probe.review(Path(tmp), probe.cases())
        self.assertEqual(result["passed"], 0)
        self.assertEqual(len(result["failures"]), 42)
