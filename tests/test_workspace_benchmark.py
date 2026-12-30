# SPDX-License-Identifier: GPL-3.0-or-later
"""独立手写的时点和错误样本，不把合成记录作为实窗证据。"""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tools.visual.workspace import matrix
from tools.visual.workspace.benchmark import __main__ as cli, paint, plan as planning
from tools.visual.workspace.benchmark.plan import request, slots
from tools.visual.workspace.benchmark.report import accepted, slot_path, summarize, verify
from tools.visual.workspace.benchmark.stats import ACTIONS, derive, observation_summary, phase_metrics, variation
from tools.visual.workspace.benchmark.worker import refresh
from tools.visual.workspace.replay.session import write


def sample_plan():
    config = dict(frameworks=["gtk3"], layouts=["modern"], runs=5, batches=2, count=6, scale=1, style="soft")
    return dict(config=config, builds={"gtk3": {"spec": "data", "frontend": "sample", "bundle": "test"}},
                machine={"id": "fixture"}, protocol={"version": "test"})


def event(ms, timestamp=None):
    return dict(firstNs=ms * 1000000, lastNs=ms * 1000000, serverMs=ms if timestamp is None else timestamp,
                rectangles=1, boundsPx=[10, 10, 30, 20])


def sample_run(req):
    phases = {}
    for name in ("cold", "warm", *ACTIONS, "restore", "switch", "cancel"):
        state = dict(active=True, page="preferences" if name == "switch" else "transfers",
                     pid=100 if name == "cold" else 101, framework="gtk3", layout="modern",
                     window=dict(scale=1, xid=200 if name == "cold" else 201))
        count = req["count"] if name in ACTIONS else 1
        inputs = [dict(scheduledNs=i * 20000000, sentNs=i * 20000000, releasedNs=i * 20000000 + 10000000) for i in range(count)]
        phases[name] = dict(readyNs=30000000, endNs=130000000, damage=[event(5), event(16), event(41)],
                            state=state, load=dict(managed=True), windowPx=[0, 0, 100, 100], beforePx=[0, 0, 100, 100],
                            inputs=inputs, settled=True)
    phases["scroll"]["state"]["window"].update(width=100, height=100)
    phases["scroll"]["state"]["objects"] = {"preferences": dict(rect=[10, 10, 40, 30])}
    phases["switch"].update(originNs=750000000, matchedNs=60000000)
    phases["switch"]["state"]["objects"] = {key: {} for key in ("cancel", "nav.general", "nav.network")}
    phases["switch"]["inputs"][0].update(target="preferences", pointPx=[30, 25],
                                         releaseSentNs=20000000, releasedNs=21000000)
    raw = dict(phases=phases, memory=dict(idle=dict(pid=101, rssBytes=512), end=dict(pid=101, highWaterBytes=1024)))
    environment = dict(machine=req["machine"], framework="gtk3", layout="modern", scenario="example",
                       renderer="cairo", refreshHz=60, font="Example 11", scale=1,
                       data=req["build"]["spec"], actionCount=req["count"])
    return dict(id=req["id"], version=req["version"], environment=environment, load=.5, raw=raw, **derive(raw))


def seal(root, plan, slot):
    path = slot_path(root, slot)
    out = path / "try-1"
    out.mkdir(parents=True)
    req = request(plan, slot, path.name)
    write(out / "request.json", req)
    write(out / "run.json", sample_run(req))
    write(path / "accepted.json", dict(attempt=1, sha256=sha256((out / "run.json").read_bytes()).hexdigest()))
    return out


class PaintTests(unittest.TestCase):
    def setUp(self):
        plan = sample_plan()
        plan["config"]["paint"] = True
        self.req = request(plan, next(slots(plan["config"])), "painted")
        self.run_data = sample_run(self.req)
        self.run_data["environment"]["paint"] = self.req["paint"]
        self.raw = self.run_data["raw"]
        frames = []
        for i, action in enumerate(ACTIONS, 1):
            base = i * 200000000
            self.raw["phases"][action]["originNs"] = base
            for begin, end in ((-2, 1), (3, 5), (19, 20), (36, 45), (129, 132)):
                frames.append(dict(pid=101, xid=201, startNs=base+begin*1000000, endNs=base+end*1000000,
                                   previousWriteNs=5000 if frames else 0))
        for begin, end in ((754, 762), (770, 799)):
            frames.append(dict(pid=101, xid=201, startNs=begin*1000000, endNs=end*1000000, previousWriteNs=5000))
        self.raw["paint"] = dict(method=self.req["paint"], frames=frames, openedNs=1, closedNs=900000000)
        self.run_data.update(derive(self.raw))

    def test_whole_frames_only_and_physical_presentation_not_inferred(self):
        verify(self.run_data, self.req)
        self.assertEqual(self.run_data["selection"]["frameIndices"], [1, 2, 3])
        for name in ACTIONS:
            self.assertEqual(self.run_data[name]["repaintsMs"], [2, 1, 9])
            self.assertEqual(self.run_data[name]["intervalsMs"], [15, 25])
        summary = observation_summary([self.run_data])
        self.assertEqual(summary["resize.repaintP95Ms"]["median"], 9)
        self.assertEqual(summary["scroll.slowPercent"]["median"], 50)
        self.assertFalse(summary["selection.repaintP95Ms"]["ready"])

    def test_switch_keeps_window_updates_separate_and_requires_own_last_frame(self):
        item = self.run_data
        verify(item, self.req)
        self.assertEqual((item["feedbackMs"], item["completeMs"]), (12, 49))
        self.assertEqual(item["switchFrames"], dict(feedback=15, complete=16))
        self.assertEqual(item["windowUpdates"], dict(feedbackMs=5, completeMs=41))
        item["environment"]["layout"] = self.req["options"]["layout"] = "classic"
        for phase in self.raw["phases"].values():
            phase["state"]["layout"] = "classic"
        switch = self.raw["phases"]["switch"]
        switch["state"]["window"]["xid"] = 210
        item.update(derive(self.raw))
        verify(item, self.req)
        self.assertIsNone(item["completeMs"])
        frame = self.raw["paint"]["frames"][-1]
        frame.update(xid=210, previousWriteNs=0)
        self.raw["paint"]["frames"].append(dict(frame, xid=201, startNs=800000000, endNs=805000000))
        item.update(derive(self.raw))
        verify(item, self.req)
        self.assertEqual(item["completeMs"], 49)
        switch["settled"] = False
        self.assertIsNone(derive(self.raw)["completeMs"])
        switch["settled"] = True
        for change in (dict(xid=211), dict(previousWriteNs=1), dict(startNs=769000000)):
            bad = deepcopy(item)
            bad["raw"]["paint"]["frames"][-2].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify(bad, self.req)

    def test_switch_rejects_missed_target_false_timing_and_incomplete_page(self):
        for change in (dict(pointPx=[1, 2]), dict(target="search"), dict(releaseSentNs=19999999),
                       dict(releaseSentNs=30000000), dict(sentNs=-1)):
            bad = deepcopy(self.run_data)
            bad["raw"]["phases"]["switch"]["inputs"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify(bad, self.req)
        for change in (dict(matchedNs=19), dict(originNs=0), dict(settled=1)):
            bad = deepcopy(self.run_data)
            bad["raw"]["phases"]["switch"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify(bad, self.req)
        self.raw["phases"]["switch"]["state"]["objects"].pop("cancel")
        with self.assertRaises(ValueError):
            verify(self.run_data, self.req)

    def test_mismatched_identity_time_and_write_duration_are_rejected(self):
        first = self.raw["paint"]["frames"][0]
        for changes in (dict(pid=100), dict(xid=202), dict(startNs=False), dict(endNs=first["startNs"]),
                        dict(endNs=first["endNs"] + 9000000), dict(previousWriteNs=1)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                bad = deepcopy(self.run_data)
                bad["raw"]["paint"]["frames"][0].update(changes)
                verify(bad, self.req)
        for changes in (dict(openedNs=210000000), dict(closedNs=610000000), dict(method="quick-sync-render"),
                        dict(frames=[])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                bad = deepcopy(self.run_data)
                bad["raw"]["paint"].update(changes)
                verify(bad, self.req)

    def test_missing_or_injected_trace_cannot_change_measurement_scope(self):
        with self.assertRaises(ValueError):
            verify(self.run_data, {k: v for k, v in self.req.items() if k != "paint"})
        self.raw.pop("paint")
        with self.assertRaises(ValueError):
            verify(self.run_data, self.req)
        with self.assertRaises(ValueError):
            planning.check(dict(sample_plan()["config"], paint=1))

    def test_changed_metric_or_input_outside_the_phase_is_invalid(self):
        for target in ("intervalsMs", "repaintsMs", "frameIndices"):
            bad = deepcopy(self.run_data)
            bad["scroll"][target][0] += 1
            with self.assertRaises(ValueError):
                verify(bad, self.req)
        self.raw["phases"]["selection"]["inputs"][1]["releasedNs"] = 140000000
        with self.assertRaises(ValueError):
            verify(self.run_data, self.req)

    def test_missing_frames_cannot_be_filled_from_window_updates(self):
        self.raw["paint"]["frames"] = self.raw["paint"]["frames"][:5]
        self.run_data.update(derive(self.raw))
        self.assertEqual(self.run_data["resize"]["intervalsMs"], [])
        self.assertIsNone(observation_summary([self.run_data])["resize.repaintP95Ms"]["median"])

    def test_report_exposes_one_frame_gaps_and_excludes_unmeasured_final_write(self):
        plan = sample_plan()
        plan["config"].update(paint=True, runs=1, batches=1)
        slot = next(slots(plan["config"]))
        req = request(plan, slot, "painted")
        with TemporaryDirectory() as root:
            root = Path(root)
            path = slot_path(root, slot)
            out = path / "try-1"
            out.mkdir(parents=True)
            write(out / "request.json", req)
            for count, complete in ((17, True), (2, False)):
                self.raw["paint"]["frames"] = self.raw["paint"]["frames"][:count]
                self.run_data.update(derive(self.raw))
                write(out / "run.json", self.run_data)
                stamp = sha256((out / "run.json").read_bytes()).hexdigest()
                write(path / "accepted.json", dict(attempt=1, sha256=stamp))
                report = summarize(root, plan)
                self.assertTrue(report["complete"])
                self.assertFalse(report["precisionOk"])
                self.assertEqual(report["applicationFrames"]["complete"], complete)
                group = report["groups"]["gtk3-modern"]
                self.assertEqual(group["diagnostics"]["paint"]["writes"], count - 1)
                self.assertEqual(group["diagnostics"]["paint"]["writeP95Us"], 5)
            self.assertEqual({row["action"] for row in report["applicationFrames"]["gaps"]},
                             {"selection", "resize", "scroll", "switch"})

    def test_in_memory_channel_is_opt_in_and_rejects_partial_data(self):
        raw = {}
        original = {paint.FD: "1"}
        with paint.channel(original, None, raw) as (env, descriptors):
            self.assertNotIn(paint.FD, env)
            self.assertFalse(descriptors)
        self.assertNotIn("paint", raw)
        with paint.channel(original, "widgets-update", raw) as (env, descriptors):
            self.assertEqual(tuple(map(str, descriptors)), (env[paint.FD],))
            os.write(descriptors[0], paint.RECORD.pack(100, 201, 12, 45, 0))
        self.assertEqual(original[paint.FD], "1")
        self.assertEqual(raw["paint"]["frames"][0]["startNs"], 12)
        with self.assertRaises(OSError):
            os.fstat(descriptors[0])
        for bad in (b"", b"partial"):
            with self.assertRaises(ValueError):
                paint.decode(bad)


class TimingTests(unittest.TestCase):
    def setUp(self):
        plan = sample_plan()
        self.req = request(plan, next(slots(plan["config"])), "x")
        self.run_data = sample_run(self.req)

    def test_first_and_last_update_exclude_wait_and_outside_events(self):
        phase = self.run_data["raw"]["phases"]["switch"]
        outside = dict(event(100), boundsPx=[200, 200, 210, 210])
        phase["damage"].extend([outside])
        values = derive(self.run_data["raw"])
        self.assertEqual((values["feedbackMs"], values["completeMs"]), (5, 41))
        phase["settled"] = False
        self.assertIsNone(derive(self.run_data["raw"])["completeMs"])
        phase["damage"] = [outside]
        self.assertIsNone(derive(self.run_data["raw"])["feedbackMs"])

    def test_updates_do_not_fabricate_presented_frames(self):
        phase = self.run_data["raw"]["phases"]["scroll"]
        phase["damage"] = [event(5, (1 << 32) - 8), event(23, 10)]
        result = phase_metrics(phase)
        self.assertEqual(result["updateIntervalsMs"], [18])
        self.assertEqual(result["nextUpdateMs"], [5, 3, None, None, None, None])
        self.assertEqual(result["unobserved"], 4)
        self.assertEqual(result["nextUpdateP95Ms"], 5)
        summary = observation_summary([self.run_data])
        self.assertIsNone(summary["scroll.repaintP95Ms"]["median"])
        self.assertIsNone(summary["scroll.slowPercent"]["median"])
        self.assertEqual(summary["scroll.slowUpdatesPercent"]["median"], 50)
        self.assertTrue(summary["scroll.slowUpdatesPercent"]["proxy"])

    def test_two_batches_median_variation_uses_absolute_delta(self):
        first = observation_summary([dict(self.run_data, id=str(i)) for i in range(5)])
        second = deepcopy(first)
        second["feedbackMs"]["median"] = 4.5
        second["idleBytes"]["median"] = 400
        second["scroll.slowUpdatesPercent"]["median"] += 1.01
        diff = variation(first, second)
        self.assertFalse(diff["feedbackMs"]["over"])
        self.assertTrue(diff["idleBytes"]["over"])
        self.assertTrue(diff["scroll.slowUpdatesPercent"]["over"])
        self.assertIsNone(diff["scroll.repaintP95Ms"]["over"])

    def test_inconsistent_raw_samples(self):
        for mutate in (
            lambda r: r.update(completeMs=1),
            lambda r: r["environment"].update(machine="changed"),
            lambda r: r["raw"]["phases"]["warm"]["state"].update(pid=100),
            lambda r: r["raw"]["memory"]["end"].update(pid=333),
            lambda r: r["raw"]["phases"]["cancel"]["state"]["window"].update(xid=0),
            lambda r: r["raw"]["phases"]["scroll"]["inputs"].pop(),
            lambda r: r["raw"]["phases"]["switch"]["load"].update(managed=False),
            lambda r: r["raw"]["phases"]["warm"].update(damage=[]),
        ):
            current = deepcopy(self.run_data)
            mutate(current)
            with self.assertRaises(ValueError):
                verify(current, self.req)

    def test_xrandr_uses_actual_mode_and_rejects_unknown(self):
        with patch("subprocess.check_output", return_value="  workspace  59.33* "):
            self.assertEqual(refresh()[0], 59.33)
        with patch("subprocess.check_output", return_value="  unmeasured 0.00*"):
            with self.assertRaises(RuntimeError):
                refresh()


class ReportTests(unittest.TestCase):
    def test_resume_ignores_partial_and_rejects_tampering(self):
        plan = sample_plan()
        slot = next(slots(plan["config"]))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = seal(root, plan, slot)
            self.assertIsNotNone(accepted(root, plan, slot))
            changed = deepcopy(plan)
            changed["builds"]["gtk3"]["bundle"] = "different"
            with self.assertRaises(ValueError):
                accepted(root, changed, slot)
            path = out / "run.json"
            path.write_bytes(path.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                accepted(root, plan, slot)
            (out.parent / "accepted.json").unlink()
            self.assertIsNone(accepted(root, plan, slot))

    def test_missing_pair_is_not_a_valid_batch(self):
        plan = sample_plan()
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            jobs = list(slots(plan["config"]))
            for slot in jobs[:-1]:
                seal(root, plan, slot)
            partial = summarize(root, plan)
            self.assertEqual(partial["validPairs"], 9)
            self.assertFalse(partial["complete"])
            self.assertIsNone(partial["groups"]["gtk3-modern"]["variation"]["coldMs"]["over"])
            seal(root, plan, jobs[-1])
            report = summarize(root, plan)
            self.assertTrue(report["complete"])
            self.assertFalse(report["groups"]["gtk3-modern"]["variation"]["coldMs"]["over"])
            self.assertEqual(report["status"], "pending")
            self.assertFalse(report["precisionOk"])
            self.assertEqual(report, json.loads((root / "report.json").read_text()))

    def test_reject_unknown_and_repeated_targets(self):
        plan = sample_plan()
        for key, values in (("frameworks", ["gtk3", "gtk3"]), ("layouts", ["../../"]),
                            ("runs", 0), ("count", 0)):
            with self.assertRaises(ValueError):
                list(slots(dict(plan["config"], **{key: values})))


class HostBuildTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())) / "另一构建目录"
        source = self.root / "tools/visual/workspace"
        for module in (matrix, planning):
            self.enterContext(patch.multiple(module, ROOT=self.root, WORKSPACE=source))
        self.enterContext(patch.dict(os.environ, CXX="c++"))
        self.config = dict(sample_plan()["config"], frameworks=["qt5", "qt6", "quick", "kirigami"])
        (self.root / "build/bundle").mkdir(parents=True)
        for folder in ("quick", "widgets", "gtk3"):
            directory = source / folder
            directory.mkdir(parents=True)
            (directory / "run").touch(mode=0o755)
        (source.parent / "x11.py").touch()
        self.hosts = self.root / "build/workspace"
        for path in ("widgets/qt5", "widgets/qt6", "quick/host"):
            host = self.hosts / path
            host.parent.mkdir(exist_ok=True, parents=True)
            host.write_bytes(b"manual")
            host.chmod(0o755)

        def compile_host(argv, *, cwd, check):
            self.assertEqual(cwd, self.root)
            self.assertTrue(check)
            name = argv[1] if len(argv) > 1 else "host"
            (self.hosts / argv[0].parent.name / name).write_bytes(name.encode())

        self.compiler = self.enterContext(patch.object(matrix.subprocess, "run", side_effect=compile_host))

    def test_manual_builds_need_matrix_records_and_shared_host_only_once(self):
        with self.assertRaisesRegex(ValueError, "构建记录"):
            planning.builds(self.config)
        self.compiler.assert_not_called()
        builds = planning.builds(self.config, prepare=True)
        self.assertEqual(self.compiler.call_count, 3)
        self.assertEqual(builds["quick"], builds["kirigami"])
        self.assertNotEqual(builds["qt5"]["executable"], builds["qt6"]["executable"])
        self.assertEqual(builds, planning.builds(self.config, prepare=True))
        self.assertEqual(builds, planning.builds(self.config))
        self.assertEqual(self.compiler.call_count, 3)

    def test_source_binary_and_compiler_drift_require_new_collection(self):
        planning.builds(self.config, prepare=True)
        for path, count in ((planning.WORKSPACE / "widgets/main.cpp", 2),
                            (self.hosts / "quick/host", 1),
                            (self.hosts / "widgets/qt5", 1)):
            self.compiler.reset_mock()
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "不符"):
                planning.builds(self.config)
            self.compiler.assert_not_called()
            planning.builds(self.config, prepare=True)
            self.assertEqual(self.compiler.call_count, count)
        with patch.dict(os.environ, CXX="another-compiler"), self.assertRaisesRegex(ValueError, "编译器"):
            planning.builds(self.config)

    def test_resume_refuses_drift_before_attempt_and_preserves_old_plan(self):
        path = self.root / "build/baseline"
        path.mkdir()
        args = SimpleNamespace(resume=False, report=False, smoke=False, framework=["quick"],
                               layout=["modern"], actions=6, scale=1, style="soft", runs=1, batches=1)
        with self.assertRaisesRegex(ValueError, "已存在"):
            cli.run(path, args)
        self.compiler.assert_not_called()
        path.rmdir()
        with patch.object(cli, "attempt") as attempt, patch("builtins.print"):
            self.assertEqual(cli.run(path, args), 1)
            attempt.assert_called_once()
            attempt.reset_mock()
            plan_path = path / "plan.json"
            original = plan_path.read_bytes()
            (planning.WORKSPACE / "quick/host.cpp").write_text("changed")
            self.compiler.reset_mock()
            args.resume = True
            with self.assertRaisesRegex(ValueError, "不符"):
                cli.run(path, args)
            self.compiler.assert_not_called()
            planning.builds({"frameworks": ["quick"]}, prepare=True)
            with self.assertRaisesRegex(ValueError, "已变化"):
                cli.run(path, args)
            self.assertEqual(self.compiler.call_count, 1)
            attempt.assert_not_called()
            self.assertEqual(plan_path.read_bytes(), original)
            args.report, args.resume = True, False
            self.assertEqual(cli.run(path, args), 1)
            self.assertEqual(self.compiler.call_count, 1)
