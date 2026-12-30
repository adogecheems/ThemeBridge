# SPDX-License-Identifier: GPL-3.0-or-later
"""以人工记录检验离线拒绝条件，不把测试数据当作实测。"""
from copy import deepcopy
from pathlib import Path
from shutil import copytree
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
    return dict(state=state, xid=1, scenario="page", held=False, originPx=[0, 0], pointerPx=[5, 5], sizePx=[10, 10],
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

    def test_supplement_cannot_fall_back_to_ordinary_replay(self):
        for field in ("controller", "settled"):
            with self.subTest(field=field):
                write(self.folder/"result.json", dict(self.data, **{field: {}}))
                self.assertEqual(self.replay()["status"], "error")
                self.assertFalse(self.accepted)
        write(self.folder/"result.json", self.data)
        write(self.folder/"controller.json", {})
        self.assertEqual(self.replay()["status"], "error")
        self.assertFalse(self.accepted)

    def test_offline_driver_identity_exit_and_verified_frames(self):
        driver = sources.settled_replay
        folder = self.root/"cases"/sources.matrix.case_key(self.options)/"run-2"
        folder.mkdir(parents=True)
        write(self.root/"plan.json", {"cases": {sources.matrix.case_key(self.options): self.options}})
        write(self.root/"build.json", self.stamp)
        write(folder/"request.json", self.options)
        (folder/driver.SCRIPT.name).write_bytes(driver.SOURCE)
        identity = driver.provenance(folder, self.options, self.stamp)
        data = dict(self.data, controller=identity)
        write(folder/"controller.json", identity)
        write(folder/"result.json", data)
        record = dict(status=0, run=data["run"], resultSha256=sources.digest(folder/"result.json"))
        write(folder/"exit.json", record)
        args = self.root, folder, self.options, self.stamp, data
        with patch.object(driver, "verify_steps") as verify:
            self.assertEqual(sources.verify_settled(*args), driver.controller()["sha256"])
            verify.assert_called_once_with(folder, data)
        with self.assertRaises((KeyError, ValueError)):
            sources.verify_settled(*args)
        for name in ("exit.json", "controller.json", "request.json", "result.json", driver.SCRIPT.name):
            with self.subTest(name=name):
                path = folder/name
                original = path.read_bytes()
                path.write_bytes(b"{}")
                with self.assertRaises(ValueError):
                    sources.verify_settled(*args)
                path.write_bytes(original)

    def test_audits_replay_despite_untrusted_previous_summary(self):
        write(self.root/"results.json", dict(passed=0))
        self.assertEqual(self.replay()["status"], "audited")
        self.assertEqual(self.accepted, [self.data])
        self.assertEqual(read_json(self.root/"results.json"), dict(passed=0))

    def test_stale_or_unsure_picture_is_not_an_observed_state(self):
        for status, expected in (("difference", "error"), ("missing", "error"), ("review", "review")):
            issue = dict(status=status, pairs=[dict(status=status, same=True)])
            with patch.object(sources, "review_changes", return_value=issue):
                row = self.replay()
            self.assertEqual(row["status"], expected)
            self.assertEqual(row["changes"], issue)
            self.assertFalse(self.accepted)

    def test_allowed_static_image_keeps_the_reason(self):
        allowed = dict(status="pass", pairs=[dict(status="pass", same=True, reason="只读框")])
        with patch.object(sources, "review_changes", return_value=allowed):
            row = self.replay()
        self.assertEqual(row["status"], "audited")
        self.assertEqual(row["changes"], allowed)
        self.assertEqual(self.accepted, [self.data])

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

    def special_replay(self, section="files"):
        accepted = []
        rows = sources.replay(self.root, {"key": self.options}, self.stamp, set(),
                              lambda p, d, c: accepted.append((d["run"], c)), section=section)
        return rows["key"]["status"], accepted

    def test_special_requires_own_audit_and_exit_not_regular_timing(self):
        self.data.pop("timingVersion")
        write(self.folder/"result.json", self.data)
        with patch.object(sources.joint.editor, "audit") as audit:
            self.assertEqual(self.special_replay("editor"), ("error", []))
            audit.assert_not_called()
            write(self.folder/"joint-exit.json", dict(ok=True))
            self.assertEqual(self.special_replay("editor"), ("audited", [("base", {})]))
            audit.assert_called_once_with(self.folder, self.options, self.data["build"])
            audit.side_effect = ValueError("编辑区原图或输入法记录不符")
            self.assertEqual(self.special_replay("editor"), ("error", []))
        self.assertEqual(self.replay()["status"], "error")

    def test_special_rejects_mixed_build_changed_evidence_and_failure_marker(self):
        write(self.folder/"joint-exit.json", dict(ok=True))
        build = dict(self.data["build"], **sources.joint.inputs())
        with patch.object(sources.joint.files, "audit", return_value=build) as audit:
            self.assertEqual(self.special_replay(), ("audited", [("base", {})]))
            audit.return_value = dict(build, bundle="other")
            self.assertEqual(self.special_replay(), ("error", []))

            def replace_result(folder, options):
                write(folder/"result.json", dict(self.data, run="changed"))
                return build

            audit.side_effect = replace_result
            self.assertEqual(self.special_replay(), ("error", []))
            audit.side_effect = None
            audit.return_value = build
            write(self.folder/"result.json", self.data)
            write(self.folder.parent/"run-1-error.json", {})
            self.assertEqual(self.special_replay(), ("error", []))
            with self.assertRaises(ValueError):
                self.special_replay("other")

    def managed_plan(self, label="followup", sha="a"*64, marked=True):
        spec = plan.make(framework="gtk4", layout="modern", page="controls", objects=["action"],
                         states=["inactive"])
        root = self.root/label
        folder = self.supplemental(root, spec, run=label)
        script = root/"state_followup.py"
        script.write_bytes(b'raise AssertionError("archived script")\n')
        marker = dict(version=1, script=script.name, sha256=sources.digest(script),
                      planSha256=sources.digest(root/"plan.json"))
        write(root/"controller.json", marker)
        config = dict(version=1, name="IceWM", path="/offline/bin/icewm", sha256=sha,
                      planSha256=marker["planSha256"], controllerSha256=marker["sha256"],
                      preferences="ShowTaskBar=0\n")
        write(root/"wm.json", config)
        path = folder/"result.json"
        data = read_json(path)
        frames = [frame(0, ["normal"], action="ready"),
                  frame(1, ["inactive" if marked else "normal"], action="deactivate", focusXid=7),
                  frame(2, ["normal"], action="activate")]
        wm = dict(config=config, pid=42, checkXid=11, wmName="IceWM 4.2.0", display=":19", frames=[])
        for i, item in enumerate(frames):
            active = i != 1
            item["state"]["active"] = active
            item.update(focusXid=6 if active else 7, screenshot=self.digest+".png", sha256=self.digest)
            wm["frames"].append(dict(xid=1, clientPid=9, focusXid=item["focusXid"], netActive=1 if active else 7,
                                     focusChain=[6, 1, 3] if active else [7, 4], clientChain=[1, 3],
                                     netFocused=active, requestNs=item["requestNs"]))
        write(path, dict(data, controller=marker, frames=frames, windowManager=wm))
        return root, path

    def test_manager_status_only_counts_with_widget_mark(self):
        from tools.visual.state_audit.__main__ import inactive
        root, path = self.managed_plan()
        other, _ = self.managed_plan("absent", marked=False)
        result = inactive([root], self.root, self.stamp, set(), 1)
        self.assertEqual(result["targets"], 1)
        self.assertEqual(result["counts"], {"observed": 1})
        self.assertTrue((self.root/result["records"][0]["image"]).is_file())
        again = inactive([root, other], self.root, self.stamp, set(), 2)
        self.assertEqual(again["counts"], {"no-feedback": 1})
        self.assertEqual(len(again["plans"]), 2)
        with self.assertRaisesRegex(ValueError, "重复"):
            inactive([root], self.root, self.stamp, {"followup"}, 1)

    def test_manager_records_not_interchangeable_with_ordinary_inputs(self):
        root, path = self.managed_plan()
        with self.assertRaisesRegex(ValueError, "wm-exercise"):
            list(sources.exercises([root], self.stamp, set()))
        (root/"wm.json").unlink()
        with self.assertRaisesRegex(ValueError, "混入"):
            list(sources.exercises([root], self.stamp, set()))
        with self.assertRaisesRegex(ValueError, "缺少"):
            list(sources.exercises([root], self.stamp, set(), managed=True))

    def test_manager_rejects_missing_proof_wrong_target_and_changed_configuration(self):
        root, path = self.managed_plan()
        data = read_json(path)
        missing = deepcopy(data)
        del missing["windowManager"]
        wrong = deepcopy(data)
        wrong["windowManager"]["frames"][-1]["focusChain"] = [6, 2, 3]
        changed = deepcopy(data)
        changed["windowManager"]["config"]["sha256"] = "f"*64
        for variant in (missing, wrong, changed):
            write(path, variant)
            with self.assertRaisesRegex(ValueError, "窗口|焦点"):
                list(sources.exercises([root], self.stamp, set(), managed=True))
        write(path, data)
        other, _ = self.managed_plan("changed", sha="f"*64)
        with self.assertRaisesRegex(ValueError, "配置不一致"):
            list(sources.exercises([root, other], self.stamp, set(), managed=True))

    def controller_plan(self):
        root = self.root/"followup"
        folder = self.supplemental(root)
        script = root/"state_followup.py"
        script.write_bytes(b'raise AssertionError("do not execute archived input")\n')
        marker = dict(version=1, script=script.name, sha256=sources.digest(script),
                      planSha256=sources.digest(root/"plan.json"))
        write(root/"controller.json", marker)
        path = folder/"result.json"
        write(path, dict(read_json(path), controller=marker))
        return root, path, marker

    def test_input_controller_verified_without_execution(self):
        root, path, marker = self.controller_plan()
        _, rows, summary = next(sources.exercises([root], self.stamp, set()))
        self.assertEqual(summary["controller"], marker)
        self.assertEqual(summary["counts"], {"observed": 2})
        self.assertEqual(rows[0]["missing"], [])
        (root/marker["script"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "输入程序"):
            list(sources.exercises([root], self.stamp, set()))
        (root/marker["script"]).unlink()
        with self.assertRaisesRegex(ValueError, "原文"):
            list(sources.exercises([root], self.stamp, set()))
        (root/marker["script"]).symlink_to(path)
        with self.assertRaisesRegex(ValueError, "链接"):
            list(sources.exercises([root], self.stamp, set()))

    def test_input_controller_cannot_be_relabelled_as_regular(self):
        root, path, marker = self.controller_plan()
        (root/"controller.json").unlink()
        with self.assertRaisesRegex(ValueError, "输入程序"):
            list(sources.exercises([root], self.stamp, set()))
        (root/marker["script"]).unlink()
        for data in (read_json(path), dict(read_json(path), complete=False), dict(read_json(path), controller=None)):
            write(path, data)
            with self.assertRaisesRegex(ValueError, "输入程序"):
                list(sources.exercises([root], self.stamp, set()))

    def test_input_controller_plan_and_every_completed_result_must_match(self):
        root, path, marker = self.controller_plan()
        for change in (dict(version=True), dict(script="../state_followup.py"), dict(planSha256="0"*64),
                       dict(sha256="0"*64), dict(extra=1)):
            with self.subTest(change=change):
                write(root/"controller.json", dict(marker, **change))
                with self.assertRaisesRegex(ValueError, "输入程序"):
                    list(sources.exercises([root], self.stamp, set()))
                write(root/"controller.json", marker)
                write(path, dict(read_json(path), controller=dict(marker, **change)))
                with self.assertRaisesRegex(ValueError, "输入程序"):
                    list(sources.exercises([root], self.stamp, set()))
        data = read_json(path)
        del data["controller"]
        write(path, data)
        with self.assertRaisesRegex(ValueError, "缺少补采"):
            list(sources.exercises([root], self.stamp, set()))
        write(path, dict(data, complete=False))
        _, rows, info = next(sources.exercises([root], self.stamp, set()))
        self.assertEqual(info["counts"], {"error": 2})
        self.assertFalse(rows[0]["evidence"])

    def test_input_controller_changed_during_review(self):
        root, path, marker = self.controller_plan()
        collect = report.collect

        def replace(*args):
            result = collect(*args)
            write(path, dict(read_json(path), run="replacement"))
            return result

        with patch.object(report, "collect", side_effect=replace), self.assertRaisesRegex(ValueError, "记录改变"):
            list(sources.exercises([root], self.stamp, set()))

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

    def test_parallel_replay_keeps_input_order_duplicates_and_failed_last(self):
        for key in ("repeat", "broken"):
            copytree(self.folder, self.root/"cases"/key/"run-1")
        write(self.root/"cases"/"broken"/"run-2-error.json", {"error": "failed"})
        keys = ["key", "missing", "repeat", "broken"]

        def run(jobs):
            runs, accepted = set(), []
            rows = sources.replay(self.root, dict.fromkeys(keys, self.options), self.stamp, runs,
                                  lambda p, *_: accepted.append(p), jobs=jobs)
            self.assertEqual(list(rows), keys)
            self.assertEqual([r["status"] for r in rows.values()], ["audited", "not-run", "error", "error"])
            self.assertIn("重复", rows["repeat"]["error"])
            self.assertEqual(accepted, [self.folder])
            self.assertEqual(runs, {"base"})
            return rows

        self.assertEqual(run(1), run(2))

    def test_parallel_plans_require_origin_and_unique_runs(self):
        one, two = self.root/"a", self.root/"b"
        self.supplemental(one, hover=False)
        self.supplemental(two, retry_plan(one), run="two")
        expected = list(sources.exercises([one, two], self.stamp, set()))
        self.assertEqual(list(sources.exercises([one, two], self.stamp, set(), jobs=2)), expected)
        with self.assertRaisesRegex(ValueError, "原计划"):
            list(sources.exercises([two, one], self.stamp, set(), jobs=2))
        with self.assertRaisesRegex(ValueError, "重复"):
            list(sources.exercises([one, two], self.stamp, {"two"}, jobs=2))

    def test_parallel_worker_bounds(self):
        for jobs in (0, False, 2.5, 5):
            with self.subTest(jobs=jobs), self.assertRaises(ValueError):
                list(sources.ordered(str, [], jobs))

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


class JourneyInteractions(unittest.TestCase):
    """只构造经场景复审后要交给控件清单的局部序列。"""

    @staticmethod
    def step(index, scenario, label, xid, focus, objects, **event):
        item = frame(index, [], **event)
        item.update(xid=xid, scenario=scenario, step=label, screenshot=f"{label}.png")
        state = item["state"]
        state.update(page="preferences", focus=focus, layout="classic",
                     objects={name: dict(rect=[1, 1, 8, 8], states=flags) for name, flags in objects.items()})
        state["window"]["xid"] = xid
        return item

    def navigation(self, key, source, target, step):
        frames = []
        for i, (selected, other) in enumerate(((source, target), (target, source))):
            item = self.step(i, "form-draft", step if i else "before", 1, selected,
                             {selected: ["selected", "focused"], other: ["normal"]},
                             action="key", keys=key, target=source)
            item["state"]["values"]["section"] = selected.split(".")[1]
            frames.append(item)
        return frames

    def test_direction_key_needs_selection_focus_and_section_change(self):
        for key, source, target, step in (("Down", "nav.general", "nav.network", "down"),
                                          ("Left", "stacked.network", "stacked.general", "left")):
            frames = self.navigation(key, source, target, step)
            self.assertEqual(replay_proof(frames, 1, target, "focused"), [0, 1])
            for change in ("key", "tab", "source", "section", "old-section", "new-selection", "old-selection",
                           "old-focus", "new-focus", "wrong-window", "stale-window", "wrong-page", "not-sent"):
                with self.subTest(step=step, change=change):
                    case = deepcopy(frames)
                    old, new = [item["state"] for item in case]
                    event = case[1]["input"]
                    if change in ("key", "tab"):
                        event["keys"] = "Tab" if change == "tab" else "Up"
                    elif change == "source":
                        event["target"] = target
                    elif change == "section":
                        new["values"] = old["values"]
                    elif change == "old-section":
                        old["values"] = {}
                    elif change == "new-selection":
                        new["objects"][target]["states"] = ["focused"]
                    elif change == "old-selection":
                        old["objects"][source]["states"] = ["focused"]
                    elif change == "old-focus":
                        old["focus"] = None
                    elif change == "new-focus":
                        new["focus"] = None
                    elif change == "wrong-window":
                        event["beforeXid"] = 3
                    elif change == "stale-window":
                        new["window"]["xid"] = 3
                    elif change == "wrong-page":
                        old["page"] = new["page"] = "files"
                    else:
                        event["dispatched"] = False
                    self.assertFalse(replay_proof(case, 1, target, "focused"))

    def dialog(self):
        before = self.step(0, "form-fields", "louder", 1, None, {"browse": ["normal"]})
        opened = self.step(1, "form-fields", "browse", 2, "pathDialog", {"pathDialog": ["focused"]},
                           action="click", target="browse", pointPx=[4, 4])
        closed = self.step(2, "form-fields", "close", 1, "browse", {"browse": ["focused"]},
                           action="key", target=None, keys="Escape")
        closed["input"]["beforeXid"] = 2
        return [before, opened, closed]

    def test_closed_dialog_is_recorded_on_original_object_with_both_images(self):
        frames = self.dialog()
        coverage = Coverage(Path("out"))
        case = plan.make(framework="gtk4", layout="classic", objects=["pathDialog"])
        opts = plan.options(case, case["batches"][0])
        opts.update(page=None, scenario="form-fields")
        coverage.replay("journeys", Path("sample"), dict(options=opts, steps=frames), {})
        result = coverage.results["gtk4", "classic", "preferences", "pathDialog"]
        for name in ("dismiss", "refocus"):
            proof = result[name]["journeys"]
            self.assertEqual(proof["frames"], [0, 1, 2])
            self.assertTrue(proof["image"].endswith("/close.png"))
            self.assertTrue(proof["openedImage"].endswith("/browse.png"))
        self.assertEqual(result["focused"]["journeys"]["status"], "unconfirmed")

    def test_button_dismissal_requires_correct_window_control_and_hit(self):
        from tools.visual.state_audit.interactions import popup
        frames = self.dialog()
        for item, step in zip(frames, ("last", "choose", "cancel")):
            item.update(scenario="file-interactions", step=step)
            item["state"]["page"] = "files"
        before, opened, closed = frames
        for item in (before, closed):
            objects = item["state"]["objects"]
            objects["choose"] = objects.pop("browse")
        closed["state"]["focus"] = "choose"
        opened["input"]["target"] = "choose"
        opened["state"].update(focus="chooser", objects={
            "chooser": dict(rect=[0, 0, 10, 10], states=["focused"]),
            "chooserCancel": dict(rect=[1, 1, 4, 4], states=["normal"])})
        closed["input"].update(action="click", pointPx=[3, 3], target="chooserCancel")
        closed["input"].pop("keys")
        self.assertEqual(popup(frames, 2), ("chooser", ["dismiss", "refocus"]))
        for changed in (dict(target="choose"), dict(beforeXid=1), dict(dispatched=False),
                        dict(pointPx=[7, 7]), dict(action="key", keys="Escape")):
            case = deepcopy(frames)
            case[2]["input"].update(changed)
            self.assertIsNone(popup(case, 2), changed)
        opened["state"]["objects"]["chooserCancel"]["states"] = ["disabled"]
        self.assertIsNone(popup(frames, 2))

    def test_keep_draft_returns_to_body_without_claiming_trigger_focus(self):
        from tools.visual.state_audit.interactions import popup
        before = self.step(0, "editorcheck", "replace", 1, "body", {"close": ["normal"]}, action="click")
        opened = self.step(1, "editorcheck", "prompt", 2, "keep", {"unsaved": ["normal"], "keep": ["focused"]},
                           action="click", target="close", pointPx=[4, 4])
        closed = self.step(2, "editorcheck", "keep", 1, "body", {"close": ["normal"], "body": ["focused"]},
                           action="click", target="keep", pointPx=[4, 4])
        closed["input"]["beforeXid"] = 2
        for item in (before, opened, closed):
            item["state"]["page"] = "editor"
        self.assertEqual(popup([before, opened, closed], 2), ("unsaved", ["dismiss"]))
        closed["input"]["target"] = "discard"
        self.assertIsNone(popup([before, opened, closed], 2))

    def test_editor_selection_requires_same_draft_chord_range_and_focus(self):
        frames = [self.step(0, "editorcheck", "draft", 1, "body", {"body": ["focused"]}, action="type"),
                  self.step(1, "editorcheck", "select", 1, "body", {"body": ["focused", "selection"]},
                            action="chord", keys=["Shift_L", "Home"], target="body")]
        for item, start in zip(frames, (5, 0)):
            item["state"].update(page="editor", values=dict(selection=[start, 5], text="draft全文", dirty=True))
        self.assertEqual(replay_proof(frames, 1, "body", "selection"), [0, 1])
        for part, field, value in (("input", "target", "find"), ("input", "keys", ["Home"]),
                                   ("input", "beforeXid", 2), ("state", "focus", "find"),
                                   ("values", "selection", [5, 5]), ("values", "text", "draft其他正文")):
            case = deepcopy(frames)
            (case[1]["state"]["values"] if part == "values" else case[1][part])[field] = value
            self.assertFalse(replay_proof(case, 1, "body", "selection"), (part, field))

    def test_dialog_closed_without_refocus(self):
        from tools.visual.state_audit.interactions import popup

        for missing in ("focus", "object"):
            frames = self.dialog()
            state = frames[-1]["state"]
            if missing == "focus":
                state["focus"] = None
            else:
                state["objects"]["browse"]["states"] = ["normal"]
            self.assertEqual(popup(frames, 2), ("pathDialog", ["dismiss"]))

    def test_popup_requires_real_click_escape_and_visible_target(self):
        from tools.visual.state_audit.interactions import popup

        self.assertFalse(popup(self.dialog()[:2], 1))
        for change in ("wrong-window", "wrong-source", "wrong-page", "wrong-origin", "old-dialog", "still-visible",
                       "clipped", "press", "not-dispatched", "miss", "wrong-key", "inactive", "stale", "other-pid"):
            with self.subTest(change=change):
                frames = self.dialog()
                before, opened, closed = frames
                if change == "wrong-window":
                    closed["xid"] = closed["state"]["window"]["xid"] = 3
                elif change == "wrong-source":
                    opened["input"]["target"] = "apply"
                elif change == "wrong-page":
                    opened["state"]["page"] = "files"
                elif change == "wrong-origin":
                    closed["input"]["beforeXid"] = 1
                elif change in ("old-dialog", "still-visible"):
                    frames[0 if change == "old-dialog" else 2]["state"]["objects"].update(opened["state"]["objects"])
                elif change == "clipped":
                    opened["state"]["objects"]["pathDialog"]["clip"] = [20, 20, 10, 10]
                elif change == "press":
                    opened["input"]["action"] = "press"
                elif change == "not-dispatched":
                    closed["input"]["dispatched"] = False
                elif change == "miss":
                    opened["input"]["pointPx"] = [0, 0]
                elif change == "wrong-key":
                    closed["input"]["keys"] = "Return"
                elif change == "inactive":
                    opened["state"]["active"] = False
                elif change == "stale":
                    closed["state"]["seq"] = opened["state"]["seq"]
                else:
                    closed["state"]["pid"] += 1
                self.assertFalse(popup(frames, 2))

    def test_settings_dialog_requires_classic_window_and_transfer_origin(self):
        from tools.visual.state_audit.interactions import popup

        frames = self.dialog()
        for i, (item, label) in enumerate(zip(frames, ("cancel", "unchanged", "escape"))):
            item.update(step=label, scenario="form-draft")
            state = item["state"]
            old, new = ("pathDialog", "settingsDialog") if i == 1 else ("browse", "preferences")
            state["page"] = "preferences" if i == 1 else "transfers"
            state["objects"][new] = state["objects"].pop(old)
            if state["focus"]:
                state["focus"] = new
        frames[1]["input"]["target"] = "preferences"
        self.assertEqual(popup(frames, 2), ("settingsDialog", ["dismiss", "refocus"]))
        for item in frames:
            item["state"]["layout"] = "modern"
        self.assertFalse(popup(frames, 2))

    def test_tab_requires_correct_source_destination_and_path(self):
        before = self.step(0, "form-draft", "down", 1, "nav.network",
                           {"nav.network": ["focused", "selected"], "notify": ["normal"]})
        after = self.step(1, "form-draft", "tab", 1, "notify",
                          {"nav.network": ["selected"], "notify": ["focused"]},
                          action="key", target="nav.network", keys="Tab")
        for item in (before, after):
            item["state"]["values"]["section"] = "network"
        self.assertEqual(replay_proof([before, after], 1, "notify", "focused"), [0, 1])
        after["input"]["target"] = "path"
        self.assertFalse(replay_proof([before, after], 1, "notify", "focused"))
        after["input"].update(action="tab-to", target="notify", tabs=["notify", "path"])
        self.assertFalse(replay_proof([before, after], 1, "notify", "focused"))

    def test_traversal_can_only_refine_missing_evidence(self):
        from tools.visual.state_audit.interactions import review_tab

        for tabs, expected in ((["other"], "unreached"), (["action", "other"], "transit"),
                               (["action"], "no-feedback")):
            first = frame(0, ["normal"], action="ready")
            step = frame(1, ["normal"], action="tab", target=tabs[-1], tabs=tabs)
            step["state"]["focus"] = tabs[-1]
            result = dict(status="no-feedback", frames=[])
            review_tab([first, step], dict(object="action", results={"focused": result}))
            self.assertEqual(result["rawStatus"], "no-feedback")
            self.assertEqual(result["tabFrames"], [1])
            self.assertEqual(result["status"], expected)
            self.assertEqual(result["frames"], [])

    def test_other_tab_cannot_indicate_focus_or_pointer_switch(self):
        from tools.visual.workspace.exercise.evidence import proof

        frames = [frame(0, ["normal"], action="ready"),
                  frame(1, ["focused"], action="tab", target="other", tabs=["action", "other"]),
                  frame(2, ["hover"], action="hover", target="action", pointPx=[5, 5])]
        frames[1]["state"]["focus"] = "other"
        self.assertFalse(proof(frames, "action", "focused"))
        self.assertFalse(proof(frames, "action", "pointer"))


class GapReview(unittest.TestCase):
    def gap(self, frames, flag, name="action", status="no-feedback"):
        from tools.visual.state_audit.diagnostics import review_gaps

        result = dict(status=status, frames=[])
        row = dict(object=name, missing=[flag], results={flag: result})
        if name != "action":
            for item in frames:
                objects = item["state"]["objects"]
                if "action" in objects:
                    objects[name] = objects.pop("action")
        review_gaps(frames, row)
        self.assertEqual(result["status"], status)
        self.assertEqual(result["frames"], [])
        self.assertEqual(row["missing"], [flag])
        return result.get("diagnosis")

    def test_window_inactive_alone_does_not_prove_object_inactive(self):
        before = frame(0, ["normal"], action="ready")
        after = frame(1, ["normal"], action="deactivate")
        after.update(focusXid=2)
        self.assertIn("未确认", self.gap([before, after], "inactive")["reason"])
        after["state"]["active"] = False
        note = self.gap([before, after], "inactive")
        self.assertIn("未报告失活", note["reason"])
        self.assertEqual(note["frames"], [0, 1])
        after["state"]["objects"].clear()
        self.assertIn("已改变", self.gap([before, after], "inactive")["reason"])

    def test_determinate_progress_keeps_loading_gap(self):
        for name in ("battery", "progress.t03", "spinner"):
            item = frame(0, ["normal"], action="ready")
            item["state"]["values"] = {"transferStatus": "running", "loading": True}
            self.assertEqual(bool(self.gap([item], "loading", name, "unconfirmed")), name != "spinner")
            item["state"]["active"] = False
            self.assertIsNone(self.gap([item], "loading", name))

    def test_tab_moves_row_offscreen_with_no_click(self):
        before = frame(0, ["normal"], action="ready")
        after = frame(1, ["normal"], action="tab", target="list", tabs=["list"])
        before["state"]["values"]["scroll"] = 720
        after["state"]["values"]["scroll"] = 0
        after["state"]["objects"].clear()
        for flag in ("selected", "selected-hover", "selected-pressed"):
            self.assertIn("滚动位置", self.gap([before, after], flag, "row.t31", "not-run")["reason"])
        after["state"]["values"]["scroll"] = 720
        self.assertIsNone(self.gap([before, after], "selected", "row.t31"))
        after["state"]["values"]["scroll"] = 0
        after["xid"] = 2
        self.assertIsNone(self.gap([before, after], "selected", "row.t31"))

    def test_selected_hover_requires_more_than_late_or_stale_feedback(self):
        old = frame(0, ["selected"], action="ready")
        hover = frame(1, ["selected"], action="hover", target="action")
        hover["state"]["seq"] = 1
        self.assertIn("序号未变", self.gap([old, hover], "selected-hover")["reason"])
        late = frame(2, ["selected", "hover"], action="observe")
        late["input"]["dispatched"] = False
        self.assertIn("被动观察", self.gap([old, hover, late], "selected-hover")["reason"])
        late["pointerPx"] = [0, 0]
        self.assertIn("序号未变", self.gap([old, hover, late], "selected-hover")["reason"])
        old["state"]["objects"]["action"]["states"] = ["normal"]
        self.assertIn("未选中", self.gap([old, hover], "selected-hover")["reason"])

    def test_tab_and_pointer_diagnostics_are_not_observations(self):
        old = frame(0, ["focused"], action="ready")
        old["state"]["focus"] = "list"
        self.assertIsNone(self.gap([old], "focused"))
        other = frame(1, ["normal"], action="tab", target="other", tabs=["other"])
        other["state"]["focus"] = "other"
        self.assertIn("标识不同", self.gap([old, other], "focused")["reason"])
        step = frame(1, ["focused"], action="tab", target="action", tabs=["action"])
        step["state"]["focus"] = "action"
        miss = frame(2, ["focused"], action="hover", target="action")
        self.assertIn("未出现", self.gap([old, step, miss], "pointer")["reason"])
        step["state"]["objects"]["action"]["states"].append("hover")
        self.assertIn("已经悬停", self.gap([old, step, miss], "pointer")["reason"])

    def test_summary_only_counts_remaining_gaps_and_links_to_failed_frames(self):
        coverage = Coverage(Path("/tmp/out"))
        result = dict(status="not-run", frames=[], diagnosis=dict(reason="未执行", frames=[1, 2]))
        row = dict(framework="gtk4", layout="modern", page="controls", object="action", batch="batches/0000",
                   evidence={}, results=dict(pointer=result))
        coverage.exercise(Path("/tmp/source"), [row])
        rows, _, stats = coverage.finish()
        self.assertEqual(stats["diagnoses"]["未执行"], {"gtk4": 1})
        target = next(r for r in rows if plan.key(r) == plan.key(row))
        self.assertIn("result.json", combined.detail(target)[-2])
        self.assertIn("帧 1、2", combined.detail(target)[-2])
        coverage.results[plan.key(row)]["pointer"]["matrix"] = dict(status="observed", image="frame.png")
        _, _, stats = coverage.finish()
        self.assertFalse(stats["diagnoses"])
