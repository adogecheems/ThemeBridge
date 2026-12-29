# SPDX-License-Identifier: GPL-3.0-or-later
"""以人工记录检验离线拒绝条件，不把测试数据当作实测。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cairo

from themebridge.core import theme_name
from tools.visual.state_audit import sources, report as combined
from tools.visual.state_audit.coverage import Coverage, replay_flags, replay_proof
from tools.visual.workspace.exercise import plan, report
from tools.visual.workspace.exercise.__main__ import retry_plan
from tools.visual.workspace.replay.session import FRONTENDS, ROOT, WORKSPACE, fingerprint, write
from tools.visual.workspace.spec.validate import read_json


def save_plan(root, spec):
    write(root/"plan.json", spec)
    (root/"plan.sha256").write_text(sources.digest(root/"plan.json"))


def frame(index, flags, **event):
    theme = theme_name("blue", False, "soft")
    obj = dict(rect=[1, 1, 8, 8], states=flags)
    load = dict(theme=theme, marker=True, gtkVersion="4.24")
    state = dict(version=1, status="ready", seq=index+1, pid=9, framework="gtk4", layout="modern", page="controls",
                 active=True, window=dict(xid=1, title="测试", width=10, height=10, scale=1), values={}, focus=None,
                 load=load, objects=dict(action=obj))
    return dict(state=state, xid=1, held=False, originPx=[0, 0], pointerPx=[5, 5], sizePx=[10, 10],
                load=dict(load, managed=True, mapped=[]), requestNs=10*index+2,
                input=dict(startedNs=10*index, completedNs=10*index+1, dispatched=True, beforeSeq=index,
                           beforeXid=1, **event))


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = plan.make(framework="gtk4", layout="modern", page="controls", objects=["action"],
                             states=["normal", "hover"])

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.stamp = dict(commit="sample", workspace="a", core="b", builds={"gtk4": dict(bundle="c")})
        self.options = plan.options(self.spec, self.spec["batches"][0])
        self.environment = dict(theme=theme_name("blue", False, "soft"))
        self.folder = self.root/"cases"/"key"/"run-1"
        self.folder.mkdir(parents=True)
        (self.folder/"data.json").write_bytes((WORKSPACE/"spec/data.json").read_bytes())
        write(self.folder/"request.json", self.options)
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, 10, 10)
        context = cairo.Context(image)
        context.set_source_rgb(1, 0, 0)
        context.rectangle(1, 1, 6, 7)
        context.fill()
        image.write_to_png(str(self.folder/"00-ready.png"))
        self.digest = sources.digest(self.folder/"00-ready.png")
        step = frame(0, ["normal"], action="ready")
        step.update(step="ready", run="base", build=self.stamp["builds"]["gtk4"], framework="gtk4", layout="modern",
                    page="controls", scenario="page", timestamp="time", screenshot="00-ready.png", sha256=self.digest)
        self.data = dict(run="base", steps=[step], complete=True, pid=9, timingVersion=1, options=self.options,
                         build=step["build"], environment=self.environment)
        write(self.folder/"result.json", self.data)

    def replay(self, runs=None):
        self.accepted = []
        rows = sources.replay(self.root, {"key": self.options}, self.stamp, runs or set(),
                              lambda p, d, c: self.accepted.append(d))
        return rows["key"]

    def supplemental(self, root, spec=None, *, run="one", hover=True):
        spec = spec or self.spec
        folder = root/"batches/0000"
        folder.mkdir(parents=True)
        save_plan(root, spec)
        write(root/"build.json", self.stamp)
        request = report.batch_request(spec["batches"][0], spec, self.stamp)
        write(folder/"request.json", request)
        (folder/"data.json").write_bytes((self.folder/"data.json").read_bytes())
        name = self.digest+".png"
        (folder/name).write_bytes((self.folder/"00-ready.png").read_bytes())
        frames = [frame(0, ["normal"], action="ready"),
                  frame(1, ["hover" if hover else "normal"], action="hover", target="action",
                        originPx=[0, 0], pointPx=[5, 5])]
        for item in frames:
            item.update(screenshot=name, sha256=self.digest)
        write(folder/"result.json", dict(run=run, request=request, build=request["build"], pid=9, frames=frames,
                                         complete=True, environment=self.environment, options=self.options, issues={}))
        return folder

    def test_audits_replay_despite_untrusted_previous_summary(self):
        write(self.root/"results.json", dict(passed=0))
        self.assertEqual(self.replay()["status"], "audited")
        self.assertEqual(self.accepted, [self.data])
        self.assertEqual(read_json(self.root/"results.json"), dict(passed=0))

    def test_error_marker_without_directory_is_latest_attempt(self):
        (self.folder.parent/"run-10-error.json").write_text("{}")
        (self.folder.parent/"run-2").mkdir()
        row = self.replay()
        self.assertEqual(row["attempts"], ["run-1", "run-2", "run-10"])
        self.assertEqual(row["status"], "error")
        self.assertFalse(self.accepted)

    def test_bad_last_attempt_never_reuses_previous_success(self):
        (self.folder.parent/"run-2").mkdir()
        self.assertEqual(self.replay()["status"], "error")
        self.assertFalse(self.accepted)

    def test_wrong_theme_build_duplicate_and_missing_original(self):
        self.assertEqual(self.replay({"base"})["status"], "error")
        write(self.folder/"result.json", dict(self.data, environment=dict(theme="other")))
        self.assertEqual(self.replay()["status"], "error")
        write(self.folder/"result.json", self.data)
        self.stamp["builds"]["gtk4"]["bundle"] = "d"
        self.assertEqual(self.replay()["status"], "error")
        self.stamp["builds"]["gtk4"]["bundle"] = "c"
        (self.folder/"00-ready.png").unlink()
        self.assertEqual(self.replay()["status"], "error")

    def test_missing_supplemental_image_rejects_entire_batch(self):
        root = self.root/"states"
        folder = self.supplemental(root)
        (folder/(self.digest+".png")).unlink()
        write(root/"summary.json", dict(audited=1))
        _, rows, detail = next(sources.exercises([root], self.stamp, set()))
        self.assertEqual(detail["counts"], {"error": 2})
        self.assertFalse(rows[0]["evidence"])

    def test_latest_independent_batch_replaces_previous_hit_and_preserves_reason(self):
        one, two = self.root/"a", self.root/"b"
        self.supplemental(one)
        self.supplemental(two, run="two", hover=False)
        coverage = Coverage(self.root/"output")
        for root, rows, info in sources.exercises([one, two], self.stamp, set()):
            self.assertEqual(info["audited"], 1)
            coverage.exercise(root, rows)
        _, _, stats = coverage.finish()
        self.assertEqual(stats["replaced"], 2)
        self.assertEqual(stats["counts"]["observed"], 1)
        self.assertEqual(stats["counts"]["no-feedback"], 1)

    def test_retry_requires_exact_origin_and_actual_gaps(self):
        one, two = self.root/"a", self.root/"b"
        self.supplemental(one, hover=False)
        spec = retry_plan(one)
        self.supplemental(two, spec, run="two")
        with self.assertRaisesRegex(ValueError, "原计划"):
            list(sources.exercises([two], self.stamp, set()))
        _, retry = list(sources.exercises([one, two], self.stamp, set()))
        self.assertEqual(retry[2]["counts"], {"observed": 1})
        spec["batches"][0]["targets"][0]["states"] = ["normal"]
        save_plan(two, spec)
        with self.assertRaisesRegex(ValueError, "原始批次"):
            list(sources.exercises([one, two], self.stamp, set()))

    def test_duplicate_runs_and_mixed_builds_are_rejected(self):
        one, two = self.root/"a", self.root/"b"
        self.supplemental(one)
        self.supplemental(two)
        with self.assertRaisesRegex(ValueError, "重复"):
            list(sources.exercises([one, two], self.stamp, set()))
        for name in ("core", "workspace", "commit", "builds"):
            write(two/"build.json", dict(self.stamp, **{name: "other"}))
            with self.assertRaisesRegex(ValueError, "联合构建"):
                list(sources.exercises([two], self.stamp, set()))

    def test_deduplicates_expanded_objects_and_all_sources(self):
        coverage = Coverage(self.root/"out")
        for source in ("matrix", "journeys"):
            coverage.replay(source, self.folder, self.data, {})
        one = self.root/"a"
        self.supplemental(one)
        _, rows, _ = next(sources.exercises([one], self.stamp, set()))
        coverage.exercise(one, rows)
        rows, groups, stats = coverage.finish()
        self.assertEqual((stats["objects"], stats["states"]), (2912, 17843))
        self.assertEqual(len(groups)*7, 17843)
        self.assertEqual(stats["counts"]["observed"], 2)
        self.assertEqual(stats["mixed"], 2)
        self.assertEqual(stats["bySource"], {"matrix": 1, "journeys": 1, "exercise": 2})
        self.assertFalse(any("*" in row["object"] for row in rows))

    def test_all_frameworks_must_share_one_condition_and_step(self):
        coverage = Coverage(self.root/"out")
        for framework in FRONTENDS:
            case = deepcopy(self.data)
            case["options"].update(framework=framework, scale=2 if framework == "qt5" else 1)
            coverage.replay("matrix", self.folder, case, {})
        _, _, stats = coverage.finish()
        self.assertEqual(stats["allObserved"], 1)
        self.assertEqual(stats["commonSteps"], 0)
        case["options"].update(framework="qt5", scale=1)
        coverage.replay("matrix", self.folder, case, {})
        _, _, stats = coverage.finish()
        self.assertEqual(stats["commonSteps"], 1)
        self.assertEqual(stats["counts"]["observed"], 7)

    def test_failed_last_exercise_overrides_success_and_is_visible_in_summary(self):
        one, two = self.root/"a", self.root/"b"
        self.supplemental(one)
        folder = self.supplemental(two, run="two")
        (folder/"result.json").unlink()
        coverage = Coverage(self.root/"out")
        for root, rows, _ in sources.exercises([one, two], self.stamp, set()):
            coverage.exercise(root, rows)
        _, _, stats = coverage.finish()
        self.assertEqual(stats["exercise"], {"error": 2})
        self.assertEqual(stats["counts"]["observed"], 0)
        self.assertEqual(stats["counts"]["error"], 2)

    def test_orphan_supplemental_failure_marker(self):
        root = self.root/"a"
        folder = self.supplemental(root)
        write(folder.parent/"0001-error.json", dict(error="失败"))
        with self.assertRaisesRegex(ValueError, "失败标记"):
            list(sources.exercises([root], self.stamp, set()))

    def test_visual_differences_and_inconclusive_measurements_are_separate(self):
        checks = {"focus": dict(status="difference", checks={"left": dict(status="difference", delta=4)}),
                  "apply": dict(status="missing", reason="无可见对象"), "sidebar": dict(status="pass")}
        info = combined.measurements([dict(options=self.options, checks=checks, path="sample")])
        self.assertEqual(info["counts"], {"difference": 1, "missing": 1, "pass": 1})
        self.assertEqual(info["examples"]["focus"]["detail"]["delta"], 4)
        self.assertEqual(info["examples"]["apply"]["status"], "missing")

    def test_old_host_source_and_replaced_binary(self):
        bundle = self.root/"bundle"
        bundle.mkdir()
        builds = {}
        for key, folder in FRONTENDS.items():
            entry = builds[key] = dict(frontend=fingerprint(WORKSPACE/folder), spec=fingerprint(WORKSPACE/"spec"),
                                       bundle=fingerprint(bundle))
            if folder in ("quick", "widgets"):
                host = self.root/"workspace"/folder/("host" if folder == "quick" else key)
                host.parent.mkdir(parents=True, exist_ok=True)
                host.write_text(key if folder == "widgets" else "quick")
                entry["executable"] = sources.digest(host)
                write(host.with_suffix(".build.json"), dict(source=entry["frontend"], compiler="cc",
                                                           executable=entry["executable"]))
        stamp = dict(commit="1"*40, builds=builds, workspace=fingerprint(WORKSPACE), core=fingerprint(ROOT/"themebridge"))
        with patch.object(sources.subprocess, "run") as run:
            run.return_value.returncode = 0
            sources.verify_build(stamp, self.root)
            host = self.root/"workspace/quick/host"
            record = host.with_suffix(".build.json")
            original = read_json(record)
            write(record, dict(original, source="old"))
            with self.assertRaisesRegex(ValueError, "宿主"):
                sources.verify_build(stamp, self.root)
            write(record, original)
            host.write_text("old")
            with self.assertRaisesRegex(ValueError, "宿主"):
                sources.verify_build(stamp, self.root)


class Sequence(unittest.TestCase):
    def test_click_focus_cannot_replace_tab(self):
        frames = [frame(0, ["normal"]), frame(1, ["focused"], target="action", action="click")]
        frames[1]["state"]["focus"] = "action"
        self.assertFalse(replay_proof(frames, 1, "action", "focused"))
        frames[1]["input"].update(action="tab-to", tabs=["action"])
        self.assertEqual(replay_proof(frames, 1, "action", "focused"), [0, 1])
        self.assertFalse(replay_proof(frames, 1, "action", "pointer"))

    def test_overlay_needs_same_selection_and_a_hit(self):
        frames = [frame(0, ["selected"]), frame(1, ["selected", "hover"], target="action", action="hover",
                                                    pointPx=[4, 4])]
        self.assertIn("selected-hover", replay_flags(frames[1], "action"))
        self.assertEqual(replay_proof(frames, 1, "action", "selected-hover"), [0, 1])
        case = deepcopy(frames)
        case[0]["state"]["objects"]["action"]["states"] = ["normal"]
        self.assertFalse(replay_proof(case, 1, "action", "selected-hover"))
        frames[1]["input"]["pointPx"] = [9, 9]
        self.assertFalse(replay_proof(frames, 1, "action", "hover"))
