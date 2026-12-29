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
from tools.visual.workspace.benchmark import __main__ as cli, plan as planning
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
