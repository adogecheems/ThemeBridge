# SPDX-License-Identifier: GPL-3.0-or-later
"""受管前后对照必须同时证明干预能生效和主题能抵消干预。"""
from copy import deepcopy
import unittest

import cairo

from tools.visual import navigation_host as host
from tools.visual.workspace.replay.catalog import imported_selection
from tools.visual.workspace.replay.session import WORKSPACE


class HostSpacingTests(unittest.TestCase):
    def test_same_perturbation_in_disposable_hosts_only(self):
        for name in host.SOURCES:
            original = (WORKSPACE / name).read_text()
            changed = host.perturb(name, original)
            with self.subTest(name=name):
                self.assertGreater(changed.count(str(host.SPACING)), original.count(str(host.SPACING)))
                self.assertEqual(original, (WORKSPACE / name).read_text())
                with self.assertRaises(ValueError):
                    host.perturb(name, "")
                with self.assertRaises(ValueError):
                    host.perturb(name, original+original)

    def test_coverage_and_isolation(self):
        plan = dict(host.cases())
        self.assertEqual(len(plan), 28)
        for name, options in plan.items():
            self.assertNotIn("navigationProbe", options)
            self.assertNotIn("navigation", options)
            if name.startswith("managed/"):
                original = plan[name.replace("managed/", "original/")]
                self.assertEqual(options["catalogSource"]["variant"], "standard")
                self.assertEqual(options["style"], original["style"])
                expected = imported_selection(options)
                controls = expected["profile"]["controls"]
                self.assertTrue(controls.pop("navigation"))
                if not controls:
                    del expected["profile"]["controls"]
                self.assertEqual(expected, imported_selection(original))
                self.assertNotIn("navigation", original["catalogSource"]["theme"]["defaults"].get("controls", {}))

    def test_inert_spacing_and_changed_focus_cannot_pass(self):
        rows = {name: dict(gap=0, ink="0000") for name in ("horizontal", "vertical")}
        data = {side: {mode: deepcopy(rows) for mode in ("original", "managed")}
                for side in ("base", "changed")}
        self.assertEqual(len(host.differences(data)), 2)
        for row in data["changed"]["original"].values():
            row["gap"] = 13
        self.assertFalse(host.differences(data))
        data["changed"]["managed"]["horizontal"]["ink"] = "1111"
        self.assertIn("horizontal", host.differences(data)[0])

    def test_digest_uses_only_original_pixels(self):
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, 54, 30)
        ctx = cairo.Context(image)
        rect = [10, 5, 30, 20]
        initial = host.digest(image, rect)
        for x in (40, 39):
            ctx.set_source_rgb(1, 0, 0)
            ctx.rectangle(x, 7, 1, 1)
            ctx.fill()
            self.assertEqual(host.digest(image, rect) == initial, x == 40)
        with self.assertRaises(ValueError):
            host.digest(image, [-1, 5, 30, 20])
