# SPDX-License-Identifier: GPL-3.0-or-later
"""综合样例协议的静态检查和只读回放断言，不连接桌面。"""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from themebridge.engines import REGISTRY
from tools.visual.workspace.spec import validate as spec


class WorkspaceSpecTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data = spec.read_json(spec.ROOT / "data.json")
        self.manifest = spec.read_json(spec.ROOT / "manifest.json")
        self.plan = spec.load_manifest()
        self.ready = spec.read_json(spec.ROOT / "ready.json")
        self.multi = spec.read_json(spec.ROOT / "multi.json")

    def load(self):
        path = self.root / "manifest.json"
        spec.write_state(path, self.manifest)
        spec.write_state(self.root / "data.json", self.data)
        return spec.load_manifest(path)

    def test_registry_and_coverage(self):
        self.assertEqual(set(self.plan["frameworks"]), set(REGISTRY))
        self.assertEqual(len(self.plan["frameworks"]) * len(self.plan["layouts"]) * len(self.plan["pages"]), 84)
        self.assertEqual(set(self.plan["environment"]["accents"]),
                         set(spec.read_json(spec.ROOT.parents[3] / "tokens.json")["accents"]))
        self.assertEqual({s["start"] for s in self.plan["scenarios"].values()}, spec.PAGES)
        self.assertEqual({p["id"] for p in self.data["pages"]}, spec.PAGES)
        self.assertEqual(self.load(), self.plan)

    def test_fresh_data_and_stable_row_ids(self):
        self.data["transfers"].reverse()
        self.assertEqual(self.load()["pages"]["transfers"], self.plan["pages"]["transfers"])
        self.data["preferences"]["notify"] = False
        self.assertTrue(spec.read_json(spec.ROOT / "data.json")["preferences"]["notify"])
        rows = spec.read_json(spec.ROOT / "data.json")["transfers"]
        filtered = [item["id"] for item in rows if "sync" in item["name"].lower()]
        self.assertEqual(filtered[:2], ["t01", "t03"])
        self.assertGreater(len(filtered), 30)

    def test_reject_duplicate_json_fields_and_nonfinite(self):
        path = self.root / "test.json"
        for text in ('{"a":{"b":1,"b":2}}', '{"x":NaN}', '{"x":Infinity}'):
            path.write_text(text)
            with self.assertRaises(ValueError):
                spec.read_json(path)

    def test_missing_page_and_unsupported_version(self):
        for obj, key in ((self.data, "version"), (self.manifest, "version")):
            for value in (0, 2, True):
                obj[key] = value
                with self.assertRaisesRegex(ValueError, "版本"):
                    self.load()
            obj[key] = 1
        page = self.data["pages"].pop()
        with self.assertRaisesRegex(ValueError, "六页"):
            self.load()
        self.data["pages"].append(page)
        del self.manifest["pages"]["editor"]
        with self.assertRaisesRegex(ValueError, "editor"):
            self.load()

    def test_duplicate_records_and_steps(self):
        for field in ("pages", "navigation", "categories", "transfers", "files", "devices"):
            self.data[field].append(self.data[field][0])
            with self.assertRaisesRegex(ValueError, "重复"):
                self.load()
            self.data[field].pop()
        steps = self.manifest["scenarios"]["handoff"]["steps"]
        steps.append(steps[0])
        with self.assertRaisesRegex(ValueError, "步骤重复"):
            self.load()

    def test_reject_missing_scenario_and_page_expectations(self):
        del self.manifest["scenarios"]["edit-draft"]
        with self.assertRaisesRegex(ValueError, "起始页"):
            self.load()
        self.manifest["pages"]["files"]["checks"]["tree"] = ""
        with self.assertRaisesRegex(ValueError, "检查预期"):
            self.load()

    def test_reject_unknown_objects_missing_expected_and_invalid_action(self):
        steps = self.manifest["scenarios"]["handoff"]["steps"]
        original = steps[0]
        for key, value in (("target", "row.t99"), ("target", "nav.general"), ("sample", []),
                           ("action", "set-focus"), ("sample", ["missing"]), ("expect", {}),
                           ("expect", {"page": "transfers", "values": {"selected": ["t99"]}}),
                           ("expect", {"page": "transfers", "focus": "device.phone"}),
                           ("expect", {"page": "transfers", "values": {"scroll": {"same": "restore"}}}),
                           ("expect", {"page": "transfers", "states": {"list": ["bad"]}})):
            steps[0] = {**original, key: value}
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.load()
        steps[0] = original.copy()
        del steps[0]["expect"]
        with self.assertRaisesRegex(ValueError, "expect"):
            self.load()

    def test_reject_missing_press_time_and_unmatched_release(self):
        steps = self.manifest["scenarios"]["button-states"]["steps"]
        del steps[1]["atMs"]
        with self.assertRaisesRegex(ValueError, "取样时间"):
            self.load()
        del steps[1]
        with self.assertRaisesRegex(ValueError, "配对"):
            self.load()

    def test_sample_roundtrip_and_polling(self):
        path = self.root / "state.json"
        for state in [self.ready, self.multi, spec.read_json(spec.ROOT / "error.json")]:
            spec.write_state(path, state)
            self.assertEqual(spec.read_json(path), state)
            spec.validate_state(state, self.plan)
        self.assertEqual(list(self.root.iterdir()), [path])
        self.assertFalse(spec.matches(spec.read_json(path), {"page": "transfers"}))
        with self.assertRaises(ValueError):
            spec.write_state(path, {"bad": float("nan")})
        self.assertEqual(spec.read_json(path)["status"], "error")

    def test_state_rejects_wrong_identity_geometry_and_missing_objects(self):
        for key, value in (("framework", "fake"), ("layout", "wide"), ("page", "files"),
                           ("seq", 0), ("active", 1), ("focus", "row.t99"), ("objects", {}),
                           ("window", {}), ("values", {"scroll": False})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                spec.validate_state({**self.ready, key: value}, self.plan)
        for key, value in (("rect", [1, 1, 0, 10]), ("hit", [0, False]), ("baseline", float("inf")),
                           ("states", ["unknown"]), ("states", ["selected", "selected"])):
            state = deepcopy(self.ready)
            state["objects"]["search"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                spec.validate_state(state, self.plan)

    def test_matches_requires_correct_row_page_focus_activation_and_samples(self):
        scenario = self.plan["scenarios"]["handoff"]
        self.assertTrue(spec.matches(self.ready, scenario["before"]))
        step = next(s for s in scenario["steps"] if s["id"] == "multi")
        expect = step["expect"]
        self.assertTrue(spec.matches(self.multi, expect, sample=step["sample"]))
        self.assertFalse(spec.matches(self.multi, expect, sample=["row.t02"]))
        self.assertFalse(spec.matches(self.ready, expect))
        self.assertFalse(spec.matches(self.multi, {**expect, "focus": "row.t03"}))
        self.assertFalse(spec.matches(self.multi, {**expect, "absent": ["row.t03"]}))
        self.assertTrue(spec.matches(self.multi, {**expect, "states": {"row.t03": ["hover"]}}))
        self.assertFalse(spec.matches(self.multi, {**expect, "states": {"row.t01": ["hover"]}}))
        for change in ({"active": False}, {"page": "files"}, {"values": {"selected": ["t01", "t02"]}}):
            self.assertFalse(spec.matches({**self.multi, **change}, expect))

    def test_scroll_must_change_and_restore_observed_offset(self):
        steps = self.plan["scenarios"]["handoff"]["steps"]
        scroll, restore = [s["expect"] for s in steps if s["id"] in ("scroll", "restore")]
        self.assertFalse(spec.matches(self.multi, scroll))
        self.multi["values"]["scroll"] = 92.5
        self.assertTrue(spec.matches(self.multi, scroll))
        history = {"scroll": deepcopy(self.multi)}
        self.assertFalse(spec.matches(self.multi, restore))
        self.assertTrue(spec.matches(self.multi, restore, history))
        self.multi["values"]["scroll"] = 92
        self.assertFalse(spec.matches(self.multi, restore, history))
        del self.multi["values"]["scroll"]
        self.assertFalse(spec.matches(self.multi, scroll))

    def test_cli_reports_failure(self):
        for source, code in (("ready", 2), ("multi", 0), ("error", 2)):
            result = subprocess.run([sys.executable, str(spec.ROOT / "validate.py"),
                                     "--state", str(spec.ROOT / f"{source}.json"),
                                     "--scenario", "handoff", "--step", "multi"],
                                    text=True, capture_output=True, cwd=self.root)
            self.assertEqual(result.returncode, code, result.stderr)
            if code:
                self.assertNotIn("通过", result.stdout)
                self.assertNotIn("Traceback", result.stderr)
