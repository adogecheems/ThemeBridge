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

    def test_settings_variant_binds_plan_and_build(self):
        for name in ("standard", "wide"):
            filters = dict(scenario="settings", settings_variant=name)
            plan = matrix.get_plan(filters)
            self.assertEqual(len(plan["cases"]), 14)
            self.assertTrue(all(c["navigation"]["variant"] == name for c in plan["cases"].values()))
            filtered = matrix.get_plan(dict(filters, framework="gtk4"))
            stamp = matrix.identity(filtered["cases"].values())
            actual = stamp["builds"]["gtk4"]
            self.assertTrue(all(len(actual[k]) == 64 for k in ("navigation", "navigationLoader", "settingsLayout")))
            if name == "standard":
                original = actual
            else:
                self.assertNotEqual(original["navigation"], actual["navigation"])
                with self.assertRaisesRegex(ValueError, "不同的设置定义"):
                    matrix.identity([*earlier, *filtered["cases"].values()])
                combined = matrix.get_plan(dict(filters, framework="gtk3"))
                with self.assertRaisesRegex(ValueError, "不同的设置定义"):
                    matrix.identity([*earlier, *combined["cases"].values()])
                ordinary = matrix.get_plan(dict(framework="gtk4", scenario="settings"))
                with self.assertRaisesRegex(ValueError, "不能合用"):
                    matrix.identity([*earlier, *ordinary["cases"].values()])
            earlier = list(filtered["cases"].values())
        for override in (dict(native=True), dict(matrix="all"), dict(page="files"),
                         dict(scenario="handoff"), dict(settings_variant="different"), dict(style="enhanced")):
            with self.subTest(override=override), self.assertRaises(ValueError):
                matrix.get_plan(filters | override)

    def test_import_plan_freezes_source_variant_and_resolved_style(self):
        from tools.visual.workspace.replay.catalog import read_source, manifest
        package = matrix.ROOT / "tools/takeover/harbor.tbtheme"
        copy = self.root/"input.tbtheme"
        copy.write_bytes(package.read_bytes())
        source = read_source(copy, "dawn")
        filters = dict(catalogSource=source, scenario="handoff", sizes=True)
        plan = matrix.get_plan(filters)
        matrix.write(self.root/"plan.json", plan)
        copy.unlink()
        self.assertEqual(matrix.read_plan(self.root), plan)
        self.assertEqual(len(plan["cases"]), 14)
        self.assertTrue(all(key.endswith("/handoff/user-harbor-dawn-blue-default-1x-sizes")
                            for key in plan["cases"]))
        cases = [c for c in plan["cases"].values() if c["framework"] == "gtk4"]
        fields = manifest(cases[0])
        stamp = matrix.identity(cases)["builds"]["gtk4"]
        self.assertEqual({k: stamp[k] for k in fields}, fields)
        for other in (dict(cases[1], style="user-harbor-other"), dict(self.case, framework="gtk4")):
            with self.assertRaisesRegex(ValueError, "不能混用"):
                matrix.identity([cases[0], other])
        changed = dict(source, theme=dict(source["theme"], name="港口"))
        alternate = dict(cases[1], catalogSource=changed)
        with self.assertRaisesRegex(ValueError, "不能混用"):
            matrix.identity([cases[0], alternate])
        self.assertNotEqual(manifest(alternate)["catalogSource"], fields["catalogSource"])

    def test_personal_metrics_and_sidebar_come_from_the_import(self):
        from tools.visual.workspace.replay.catalog import read_source
        source = read_source(matrix.ROOT/"tools/takeover/harbor.tbtheme", "dawn")
        cases = matrix.get_plan(dict(catalogSource=source))["cases"]
        case = next(iter(cases.values()))
        self.assertEqual(review.sidebar_rgb(case), [230, 241, 249])
        self.assertEqual(review.sidebar_rgb(dict(case, scheme="prefer-dark")), [27, 37, 49])
        metrics = review.settings_profile(case)
        self.assertEqual(review.navigation_metrics(metrics, "horizontal")["gap"], 12)
        self.assertEqual(review.navigation_metrics(metrics, "vertical")["gap"], 8)
        self.assertIsNone(review.navigation_metrics({"controls": {}}, "horizontal"))
        state = dict(page="preferences", window=dict(width=200, height=120),
                     objects={"nav.general": dict(rect=[0, 0, 160, 36], icon=[14, 10, 16, 16],
                                                  text=[42, 10, 48, 16])})
        record = dict(step="ready", state=state, page="preferences")
        result = review.review(self.root, dict(options=case, steps=[record]))
        self.assertEqual(result["nav.general"]["checks"]["gap"]["status"], "pass")
        state["objects"]["nav.general"]["text"][0] = 38
        result = review.review(self.root, dict(options=case, steps=[record]))
        self.assertEqual(result["nav.general"]["checks"]["gap"]["delta"], -4)

    def test_import_rejects_ambiguous_plans(self):
        from tools.visual.workspace.replay.catalog import read_source
        source = read_source(matrix.ROOT/"tools/takeover/harbor.tbtheme", "dawn")
        for override in (dict(native=True), dict(style="standard"), dict(settings_variant="wide"),
                         dict(matrix="all"), dict(matrix="accessibility"), dict(catalogSource=None),
                         dict(catalogSource=dict(source, variant="absent"))):
            with self.subTest(override=override), self.assertRaises(ValueError):
                matrix.get_plan(dict(catalogSource=source) | override)
        for scope, count in (("core", 392), ("journeys", 126)):
            plan = matrix.get_plan(dict(catalogSource=source, matrix=scope))
            self.assertEqual(len(plan["cases"]), count)
            self.assertTrue(all(c["style"] == "user-harbor-dawn" for c in plan["cases"].values()))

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
        self.assertEqual(row["unattempted"], [self.key])
        self.assertEqual(row["failed"], [])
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
        self.assertEqual(row["unattempted"], [])
        self.assertEqual(row["failed"], [self.key])
        self.assertEqual(row["retried"], [self.key])

    def test_exit_error_overrides_a_complete_frame_log_and_preserves_attempt_number(self):
        folder = self.root / "cases" / self.key
        prior = folder / "run-1"
        prior.mkdir(parents=True)
        matrix.write(folder / "run-1-error.json", {"error": "进程退出异常"})
        matrix.write(folder / "run-2-error.json", {"error": "尚未创建目录"})
        with patch.object(matrix, "audit", return_value={"build": {"bundle": "one"}, "options": self.case}):
            with self.assertRaisesRegex(ValueError, "失败标记"):
                matrix.verify_case(prior, self.case, self.stamp)
            row = report.publish(self.root, self.plan, self.stamp)
            self.assertEqual(row["failed"], [self.key])
            self.assertTrue(row["cases"][self.key]["attempts"][-1].endswith("/run-2"))
            with (patch.object(matrix, "run_case", return_value={"build": {"bundle": "one"}}) as run,
                  patch.object(matrix, "identity", return_value=self.stamp)):
                matrix.run_batch(self.root, self.plan, self.stamp, 1)
                run.assert_called_once_with(self.case, folder / "run-3")
        self.assertEqual(validate.read_json(folder / "run-2-error.json"), {"error": "尚未创建目录"})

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

    def test_focus_comparison_requires_same_item_window_and_selection(self):
        item = dict(rect=[10, 20, 80, 40], states=["selected"])
        state = dict(objects={"stacked.general": item}, window=dict(width=120, height=80),
                     page="preferences", focus="nav.general")
        before = dict(state=state, sizePx=[120, 80], xid=7)
        after = dict(before, state=dict(state, focus="stacked.general"))
        for changed in (dict(after, xid=8), dict(after, sizePx=[200, 80]), before):
            result = review.focus_pair(self.root, before, changed, "stacked.general", self.case)
            self.assertEqual(result["status"], "missing")
        for obj in (dict(item, states=["focused"]), dict(item, clip=[16, 20, 74, 40]),
                    dict(item, rect=[10, 21, 80, 40]), dict(item, text=[24, 26, 48, 20])):
            other = dict(after, state=dict(after["state"], objects={"stacked.general": obj}))
            self.assertEqual(review.focus_pair(self.root, before, other, "stacked.general", self.case)["status"],
                             "missing")

    def test_vertical_focus_is_measured_independently_of_horizontal(self):
        snapshots = []
        objects = {"nav.general": dict(rect=[10, 10, 90, 36], states=["selected"]),
                   "stacked.general": dict(rect=[110, 10, 60, 68], states=["selected"])}
        for step, key in (("ready", "cancel"), ("horizontal", "nav.general"), ("vertical", "stacked.general")):
            surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 200, 100)
            ctx = cairo.Context(surface)
            ctx.set_source_rgb(1, 1, 1)
            ctx.paint()
            ctx.set_source_rgb(.2, .2, .2)
            ctx.rectangle(25, 19, 54, 16)
            ctx.rectangle(125, 54, 30, 13)
            ctx.fill()
            if step != "ready":
                ctx.set_source_rgb(0, 0, 1)
                # 横向实线完整，纵向只圈文字。
                ctx.rectangle(*(11, 11, 88, 34) if step == "horizontal" else (119, 51, 42, 21))
                ctx.set_line_width(2)
                ctx.stroke()
            surface.write_to_png(str(self.root / (step + ".png")))
            state = dict(objects=objects, window=dict(width=200, height=100), page="preferences", focus=key)
            snapshots.append(dict(step=step, state=state, page="preferences", xid=42,
                                  sizePx=[200, 100], screenshot=step + ".png"))
        result = review.review(self.root, dict(options=self.case, steps=snapshots))
        self.assertEqual(result["focus.horizontal"]["status"], "pass")
        self.assertEqual(result["focus.vertical"]["status"], "difference")
        self.assertEqual(result["focus.vertical"]["before"], "horizontal")
        self.assertEqual(result["focus.vertical"]["target"], "stacked.general")

    def test_chooser_side_actions_do_not_use_bottom_bar_expectation(self):
        dialog = dict(objects=dict(chooser=dict(rect=[0, 0, 600, 400]),
                                   chooserCancel=dict(rect=[488, 190, 80, 34])))
        state = dict(objects={}, page="files", window=dict(width=1100, height=760))
        data = dict(options=self.case, steps=[dict(step="ready", state=state, page="files"),
                                               dict(step="choose", state=dialog)])
        for where in ("right", "left", "top", "bottom", None):
            button = dict(status="observed" if where else "missing", position=where)
            with patch.object(review.chooser, "review", return_value=dict(chooserButtons=button)):
                records = review.review(self.root, data)
                self.assertEqual(records["chooserButtons"], button)
                self.assertEqual("chooserCancel" in records, where == "bottom")
