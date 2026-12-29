# SPDX-License-Identifier: GPL-3.0-or-later
"""工作区矩阵的正反例。这里的标注图和模拟数据不计入实际覆盖率。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cairo

from tools.visual.workspace import matrix, report, review
from tools.visual.workspace.replay.worker import scenario_for
from tools.visual.workspace.spec import validate


class MatrixTests(unittest.TestCase):
    def setUp(self):
        home = TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        self.plan = matrix.get_plan(dict(framework="qt6", layout="modern", page="transfers"))
        (self.key, self.case), = self.plan["cases"].items()
        self.stamp = dict(builds={"qt6": {"bundle": "one"}})

    def test_plan_is_independent_of_files(self):
        counts = dict(all=840, core=392, variants=336, native=56, accessibility=56)
        for scope, count in counts.items():
            self.assertEqual(len(matrix.get_plan(dict(matrix=scope))["cases"]), count)
        m = validate.load_manifest()
        cases = matrix.cases_for(m, {"matrix": "core"})
        seen = {(c["framework"], c["layout"], m["scenarios"][c["scenario"]]["start"]) for c in cases}
        self.assertEqual(len(seen), 84)
        self.assertTrue(all(c["sizes"] and not c["native"] for c in cases))
        for style in ("standard", "enhanced"):
            for scene in ("handoff", "file-chooser", "device-pair"):
                selection = dict(matrix="variants", style=style, scenario=scene)
                self.assertEqual(len(matrix.cases_for(m, selection)), 56)

    def test_narrow_and_wide_in_each_scenario(self):
        m = validate.load_manifest()
        for name, original in m["scenarios"].items():
            run = scenario_for(m, {"scenario": name, "sizes": True})
            self.assertEqual([s["size"] for s in run["steps"] if s["action"] == "resize"], ["small", "wide"])
            self.assertEqual(run["steps"][-len(original["steps"]):], original["steps"])

    def test_filtered_plan_and_native(self):
        self.assertEqual(self.case["scenario"], "page")
        p = matrix.get_plan(dict(matrix="all", framework="libadwaita", layout="modern",
                                 scenario="settings", native=True))
        self.assertEqual(len(p["cases"]), 4)
        self.assertTrue(all(v["native"] for v in p["cases"].values()))
        with self.assertRaises(ValueError):
            matrix.get_plan(dict(native=True, framework="gtk3"))
        with self.assertRaises(ValueError):
            matrix.get_plan(dict(matrix="core", style="standard"))

    def test_plan_tampering_or_invalid_path(self):
        for change in (dict(cases={}), dict(filters=dict(page="../../x")), dict(filters=dict(scale=True))):
            matrix.write(self.root / "plan.json", dict(self.plan, **change))
            with self.assertRaises(ValueError):
                matrix.read_plan(self.root)
        (self.root / "cases").symlink_to(self.root)
        with self.assertRaises(ValueError):
            matrix.attempt_paths(self.root, self.key)

    def test_rejects_build_and_request_changes(self):
        data = {"build": {"bundle": "one"}, "options": self.case}
        with patch.object(matrix, "audit", return_value=data):
            self.assertIs(matrix.verify_case(self.root, self.case, self.stamp), data)
            with self.assertRaisesRegex(ValueError, "参数"):
                matrix.verify_case(self.root, dict(self.case, style="enhanced"), self.stamp)
            data.update(build={"bundle": "other"})
            with self.assertRaisesRegex(ValueError, "构建"):
                matrix.verify_case(self.root, self.case, self.stamp)

    def test_missing_and_malformed_attempts_never_pass(self):
        row = report.publish(self.root, self.plan, self.stamp)
        self.assertFalse(row["complete"])
        self.assertEqual(row["pages"], [])
        self.assertEqual(len(row["plannedPages"]), 1)
        folder = self.root / "cases" / self.key
        for number in (1, 10, 2):
            (folder / f"run-{number}").mkdir(parents=True)
        (folder / "run-10/result.json").write_text("[]")
        matrix.write(folder / "run-10/request.json", self.case)
        row = report.publish(self.root, self.plan, self.stamp)
        self.assertFalse(row["complete"])
        self.assertTrue(row["cases"][self.key]["attempts"][-1].endswith("run-10"))

    def test_failed_attempt_can_be_retried_without_overwrite(self):
        seen = []

        def fake(case, dest):
            dest.mkdir(parents=True)
            seen.append(dest.name)
            if len(seen) == 1:
                raise RuntimeError("首次启动超时")
            return dict(build=self.stamp["builds"][case["framework"]])

        with (patch.object(matrix, "run_case", fake), patch.object(matrix, "identity", return_value=self.stamp),
              patch.object(matrix, "verify_case", side_effect=[ValueError(), {}])):
            for _ in range(3):
                matrix.run_batch(self.root, self.plan, self.stamp, 1)
        self.assertEqual(seen, ["run-1", "run-2"])
        self.assertIn("首次启动超时", (self.root / "cases" / self.key / "run-1-error.json").read_text())

    def test_observed_states_do_not_imply_unperformed_actions(self):
        cov = review.Coverage(validate.read_json(validate.ROOT / "manifest.json"))
        state = validate.read_json(validate.ROOT / "ready.json")
        cov.plan(self.case)
        cov.observe(self.case, dict(steps=[dict(page="transfers", state=state, screenshot="frame.png")]), "origin")
        row, = (r for r in cov.rows() if r["object"] == "row.*")
        self.assertIn("normal", row["evidence"])
        self.assertIn("pressed", row["missing"])
        self.assertIn("inactive", row["missing"])

    def test_padding_and_focus_and_tint_fail_independently(self):
        frame = cairo.ImageSurface(cairo.FORMAT_RGB24, 140, 100)
        ctx = cairo.Context(frame)
        ctx.set_source_rgb(1, 1, 1)
        ctx.paint()
        ctx.set_source_rgb(.3, .3, .3)
        ctx.rectangle(44, 22, 33, 13)
        ctx.fill()
        frame.write_to_png(str(self.root / "before.png"))
        ctx.set_source_rgb(0, 0, 1)
        ctx.set_line_width(2)
        ctx.rectangle(41, 19, 40, 20)
        ctx.stroke()
        frame.write_to_png(str(self.root / "after.png"))
        window = dict(width=140, height=100)
        obj = dict(rect=[6, 10, 120, 36], states=["selected"], icon=[34, 20, 16, 16], text=[58, 20, 28, 16])
        state = dict(window=window, page="preferences", objects={"nav.general": obj}, focus="cancel")
        before = dict(step="open", state=state, screenshot="before.png", sizePx=[140, 100])
        after = dict(before, step="keyboard", state=dict(state, focus="nav.general"), screenshot="after.png")
        first = dict(before, step="ready", page="transfers", state=dict(
            window=window, objects={"sidebar": dict(rect=[0, 0, 140, 100])}))
        checks = review.review(self.root, dict(options=self.case, steps=[first, before, after]))
        self.assertEqual(checks["nav.general"]["checks"]["padding.left"]["delta"], 14)
        self.assertEqual(checks["nav.general"]["checks"]["gap"]["status"], "pass")
        self.assertEqual(checks["focus"]["status"], "difference")
        self.assertEqual(checks["sidebar"]["status"], "difference")
        self.assertEqual(checks["apply"]["status"], "missing")
