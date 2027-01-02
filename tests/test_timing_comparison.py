# SPDX-License-Identifier: GPL-3.0-or-later
"""合成两版的退出记录。只测试重算和调度，不启动桌面。"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests.test_workspace_benchmark import sample_plan, sample_run
from tools.visual.timing_comparison import __main__ as cli
from tools.visual.timing_comparison.project import invoke
from tools.visual.timing_comparison.review import check_environment
from tools.visual.workspace.replay.launch import gtk4_delivery
from tools.visual.workspace.benchmark.plan import request, slots
from tools.visual.workspace.benchmark.report import slot_path
from tools.visual.workspace.benchmark.stats import ACTIONS, derive
from tools.visual.workspace.replay.session import WORKSPACE, write
from tools.visual.workspace.spec.validate import read_json


def sample(req):
    run = sample_run(req)
    env = run["environment"]
    env.update(refreshHz=50, theme="ThemeBridge-soft-blue", xDamage="1.1", screenPx=[2880, 2048], toolkit={"gtkVersion": "3.24"})
    raw = run["raw"]
    raw.update(display={k: env[k] for k in ("font", "renderer", "theme", "xDamage", "screenPx")},
               loadStart=[.5, .6, .7], loadEnd=[.4, .4, .6])
    raw["display"]["xrandr"] = "  workspace 50.00* "
    for phase in raw["phases"].values():
        load = dict(gtkVersion="3.24", theme=env["theme"], marker=True)
        phase["state"]["load"] = load
        phase["load"] = dict(load, managed=True, mapped=["build/bundle/gtk3/libthemebridge-gtk3.so"])
    if "paint" in req:
        env["paint"] = req["paint"]
        env["layout"] = req["options"]["layout"]
        for phase in raw["phases"].values():
            phase["state"]["layout"] = env["layout"]
        target = 202 if env["layout"] == "classic" else 201
        raw["phases"]["switch"]["state"]["window"]["xid"] = target
        frames = []
        for i, action in enumerate(ACTIONS, 1):
            base = i * 200000000
            raw["phases"][action]["originNs"] = base
            for offset in (1000000, 13000000):
                start = base + offset
                frames.append(dict(pid=101, xid=201, startNs=start, endNs=start+2000000, previousWriteNs=0))
        for xid, begin, end in ((201, 754, 760), (target, 775, 800)):
            frames.append(dict(pid=101, xid=xid, startNs=begin*1000000, endNs=end*1000000, previousWriteNs=0))
        raw["paint"] = dict(method=req["paint"], frames=frames, openedNs=1, closedNs=900000000)
    return run


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.base = self.root / "baseline"
        self.output = self.root / "comparison"
        self.trees = {side: self.root / side for side in ("old", "new")}
        for tree in self.trees.values():
            tree.mkdir()
            (tree / "tokens.json").write_text("{}")
        self.base.mkdir()
        self.old = sample_plan()
        self.old.update(schema=1, protocol=dict(benchmark="v1", measure="v1", replay="v1", x11="v1"))
        self.changes = {}
        self.jobs = []
        self.time = 10
        self.fail_at = None
        self.enterContext(patch.object(cli, "invoke", side_effect=self.collect))
        self.enterContext(patch("builtins.print"))

    def setup_baseline(self, **config):
        self.old["config"].update(config)
        self.new = deepcopy(self.old)
        self.new["builds"]["gtk3"]["bundle"] = "new"
        write(self.base / "plan.json", self.old)
        for slot in slots(self.old["config"]):
            self.capture(self.base, self.old, slot, "old")

    def capture(self, root, manifest, slot, side):
        folder = slot_path(root, slot)
        attempt = 1 + len(list(folder.glob("try-*")))
        path = folder / f"try-{attempt}"
        path.mkdir(parents=True)
        self.time += 2
        req = request(manifest, slot, str(self.time))
        write(path / "request.json", req)
        if self.fail_at == len(self.jobs):
            raise RuntimeError("中断采集")
        run = sample(req)
        handler = self.changes.get((side, slot[2]))
        if handler:
            handler(run)
        run.update(derive(run["raw"]))
        write(path / "run.json", run)
        stamp = sha256((path / "run.json").read_bytes()).hexdigest()
        write(folder / "accepted.json", dict(attempt=attempt, sha256=stamp, startedUtcSeconds=self.time,
                                             endedUtcSeconds=self.time + 1))

    def collect(self, tree, config, job=None):
        manifest = self.old if tree == self.trees["old"] else self.new
        if job:
            root, expected, slot = job
            self.assertEqual(manifest, expected)
            self.jobs.append((tree.name, slot[2], slot[3]))
            self.capture(Path(root), manifest, slot, tree.name)
        return deepcopy(manifest)

    def execute(self, mode=None):
        return cli.run(self.output, self.base, {} if mode == "report" else self.trees, mode)

    def test_alternating_order_and_read_only_report(self):
        self.setup_baseline()
        report = self.execute()
        self.assertEqual(self.jobs, [(v, "C", n) for n in range(1, 6) for v in ("old", "new")])
        self.assertEqual(report["status"], "pending")
        checks = report["groups"]["gtk3-modern"]["checks"]
        self.assertEqual(checks["coldMs"]["status"], "pass")
        for key in ("feedbackMs", "completeMs", "scroll.slowPercent", "resize.repaintP95Ms"):
            self.assertEqual(checks[key]["status"], "pending")
            self.assertFalse(checks[key]["precisionOk"])
        for name in ("feedbackMs", "completeMs"):
            self.assertIn("XDamage", checks[name]["reason"])
            for stage in ("comparison", "calibration"):
                self.assertIsNone(checks[name][stage]["old"])
                self.assertIsNone(checks[name][stage]["new"])
        with patch.object(cli, "invoke") as execute, patch.object(cli, "write") as write_file:
            self.assertEqual(report, self.execute("report"))
            execute.assert_not_called()
            write_file.assert_not_called()
        with self.assertRaisesRegex(ValueError, "没有需独立复测"):
            self.execute("repeat")
        with self.assertRaisesRegex(ValueError, "已存在"):
            self.execute()

    def test_confirmation_needs_fresh_pairs(self):
        self.setup_baseline()
        for label in ("C", "D"):
            self.changes["new", label] = lambda r: r["raw"]["memory"]["end"].update(highWaterBytes=2048)
        first = self.execute()
        self.assertEqual(first["needsRepeat"], ["gtk3-modern"])
        self.assertEqual(first["status"], "pending")
        second = self.execute("repeat")
        self.assertEqual(second["status"], "fail")
        self.assertEqual(len(self.jobs), 20)
        self.assertEqual(self.jobs[10:], [(v, "D", i) for i in range(1, 6) for v in ("old", "new")])
        self.assertEqual(self.execute("report"), second)
        with self.assertRaises(FileExistsError):
            self.execute("repeat")

    def test_contradiction_and_unstable_calibration(self):
        self.changes["old", "B"] = lambda r: r["raw"]["memory"]["end"].update(highWaterBytes=2048)
        self.changes["new", "C"] = lambda r: r["raw"]["phases"]["cold"].update(readyNs=60000000)
        self.setup_baseline()
        self.assertEqual(self.execute()["groups"]["gtk3-modern"]["unstable"], ["peakBytes"])
        result = self.execute("repeat")["groups"]["gtk3-modern"]["checks"]
        self.assertEqual(result["peakBytes"]["reason"], "旧版波动超限")
        self.assertIn("不一致", result["coldMs"]["reason"])

    def test_smoke_cannot_become_a_verdict(self):
        self.setup_baseline(smoke=True, runs=1, batches=1)
        with self.assertRaisesRegex(ValueError, "两批"):
            self.execute()
        self.assertEqual(self.execute("smoke")["status"], "smoke")
        self.assertEqual(len(self.jobs), 2)
        self.assertEqual(self.execute("report")["status"], "smoke")

    def test_paint_excludes_direct_measurements_and_unsettled_actions(self):
        self.setup_baseline(paint=True)
        self.changes["new", "C"] = lambda r: r["raw"]["phases"]["selection"].update(settled=False)
        checks = self.execute()["groups"]["gtk3-modern"]["checks"]
        self.assertEqual(checks["scroll.repaintP95Ms"]["status"], "pass")
        self.assertEqual(checks["resize.slowPercent"]["status"], "pass")
        self.assertFalse(checks["coldMs"]["precisionOk"])
        self.assertFalse(checks["selection.repaintP95Ms"]["precisionOk"])

    def test_missing_frames_or_late_dispatch_cannot_pass(self):
        self.setup_baseline(paint=True)

        def disturb(run):
            raw = run["raw"]
            raw["paint"]["frames"].pop(-3)
            event = raw["phases"]["resize"]["inputs"][-1]
            event.update(sentNs=120000000, releasedNs=121000000)

        self.changes["new", "C"] = disturb
        report = self.execute()
        self.assertEqual(report["scopeStatus"], "pending")
        checks = report["groups"]["gtk3-modern"]["checks"]
        self.assertIn("不足两帧", checks["scroll.slowPercent"]["reason"])
        self.assertIn("迟到", checks["resize.repaintP95Ms"]["reason"])

    def test_switch_original_window_after_dialog_is_not_completion(self):
        self.setup_baseline(paint=True, layouts=["classic"])

        def redraw(run):
            frames = run["raw"]["paint"]["frames"]
            frames.append(dict(frames[-1], xid=201, startNs=810000000, endNs=830000000))

        self.changes["new", "C"] = redraw
        group = self.execute()["groups"]["gtk3-classic"]
        self.assertEqual(group["scopeStatus"], "pass")
        self.assertEqual(group["status"], "pending")
        for key, value in (("feedbackMs", 10), ("completeMs", 50)):
            check = group["checks"][key]
            self.assertTrue(check["precisionOk"])
            self.assertEqual(check["status"], "pass")
            self.assertEqual(check["comparison"]["new"], value)
            self.assertEqual(check["calibration"]["old"], value)

    def test_switch_one_full_frame_can_be_both_feedback_and_completion(self):
        self.changes["old", "A"] = lambda r: r["raw"]["paint"]["frames"].pop(-2)
        for side, batch in (("old", "B"), ("old", "C"), ("new", "C")):
            self.changes[side, batch] = self.changes["old", "A"]
        self.setup_baseline(paint=True)
        group = self.execute()["groups"]["gtk3-modern"]
        self.assertEqual(group["scopeStatus"], "pass")
        for key in ("feedbackMs", "completeMs"):
            self.assertEqual(group["checks"][key]["comparison"]["old"], 50)

    def test_switch_initial_overrun_and_confirmation(self):
        self.setup_baseline(paint=True)

        def slow(run):
            first, final = run["raw"]["paint"]["frames"][-2:]
            first["endNs"] += 2000000
            final["endNs"] += 6000000

        self.changes["new", "C"] = self.changes["new", "D"] = slow
        report = self.execute()
        self.assertEqual(report["needsRepeat"], ["gtk3-modern"])
        self.assertEqual(report["groups"]["gtk3-modern"]["needsRepeat"], ["feedbackMs", "completeMs"])
        self.assertEqual(report["scopeStatus"], "pending")
        second = self.execute("repeat")
        self.assertEqual(second["scopeStatus"], "fail")
        for key, delta in (("feedbackMs", 20), ("completeMs", 12)):
            check = second["groups"]["gtk3-modern"]["checks"][key]
            self.assertEqual(check["status"], "fail")
            self.assertEqual(check["comparison"]["change"], delta)
            self.assertEqual(check["comparison"], check["repeat"])
        self.assertEqual(second, self.execute("report"))

    def test_switch_uncertain_calibration_and_reversed_confirmation(self):
        def slow_feedback(run):
            run["raw"]["paint"]["frames"][-2]["endNs"] += 2000000

        def slow_both(run):
            slow_feedback(run)
            run["raw"]["paint"]["frames"][-1]["endNs"] += 6000000

        self.changes["old", "B"] = slow_feedback
        self.changes["new", "C"] = slow_both
        self.setup_baseline(paint=True)
        first = self.execute()["groups"]["gtk3-modern"]
        self.assertEqual(first["unstable"], ["feedbackMs"])
        self.assertEqual(first["needsRepeat"], ["completeMs"])
        second = self.execute("repeat")["groups"]["gtk3-modern"]
        self.assertEqual(second["scopeStatus"], "pending")
        self.assertIn("旧版波动", second["checks"]["feedbackMs"]["reason"])
        self.assertIn("不一致", second["checks"]["completeMs"]["reason"])

    def test_switch_repeat_with_one_missing_target_cannot_confirm_overrun(self):
        def slow(run):
            run["raw"]["paint"]["frames"][-1]["endNs"] += 6000000

        def incomplete(run):
            slow(run)
            if self.jobs[-1][2] == 5:
                run["raw"]["paint"]["frames"].pop()

        self.setup_baseline(paint=True)
        self.changes["new", "C"] = slow
        self.changes["new", "D"] = incomplete
        self.assertEqual(self.execute()["needsRepeat"], ["gtk3-modern"])
        second = self.execute("repeat")
        self.assertEqual(second["scopeStatus"], "pending")
        check = second["groups"]["gtk3-modern"]["checks"]["completeMs"]
        self.assertEqual(check["repeat"]["new"], 56)
        self.assertIsNone(check["repeat"]["over"])
        self.assertFalse(check["precisionOk"])
        self.assertIn("目标窗口", check["reason"])
        self.assertEqual(self.execute("report"), second)

    def test_switch_no_target_frame_cannot_be_filled_by_main_or_xdamage(self):
        self.setup_baseline(paint=True, layouts=["classic"])
        self.changes["new", "C"] = lambda r: r["raw"]["paint"]["frames"][-1].update(xid=201)
        group = self.execute()["groups"]["gtk3-classic"]
        self.assertEqual(group["scopeStatus"], "pending")
        self.assertEqual(group["checks"]["feedbackMs"]["status"], "pass")
        check = group["checks"]["completeMs"]
        self.assertIn("目标窗口", check["reason"])
        self.assertIsNone(check["comparison"]["new"])
        self.assertFalse(check["precisionOk"])
        self.assertEqual(group["needsRepeat"], [])

    def test_switch_missing_unsettled_or_delayed(self):
        self.setup_baseline(paint=True)

        def late_release(run):
            event = run["raw"]["phases"]["switch"]["inputs"][0]
            event.update(releaseSentNs=40000000, releasedNs=41000000)
            run["raw"]["paint"]["frames"][-1].update(startNs=791000000, endNs=830000000)

        def no_frames(run):
            del run["raw"]["paint"]["frames"][-2:]

        for i, (change, reason) in enumerate((
            (no_frames, "完整应用帧"),
            (lambda r: r["raw"]["phases"]["switch"].update(settled=False), "仍有更新"),
            (late_release, "迟到"),
        )):
            with self.subTest(reason=reason):
                self.output = self.root / f"trial-{i}"
                self.changes["new", "C"] = change
                group = self.execute()["groups"]["gtk3-modern"]
                self.assertEqual(group["scopeStatus"], "pending")
                for key in ("feedbackMs", "completeMs"):
                    check = group["checks"][key]
                    self.assertFalse(check["precisionOk"])
                    self.assertIn(reason, check["reason"])
                self.assertEqual(group["needsRepeat"], [])

    def test_switch_wrong_hit_or_replaced_frame_index_stops_review(self):
        self.setup_baseline(paint=True)
        self.changes["new", "C"] = lambda r: r["raw"]["phases"]["switch"]["inputs"][0].update(pointPx=[0, 0])
        with self.assertRaisesRegex(ValueError, "切换入口"):
            self.execute()
        folder = self.base / "gtk3-modern/B-002"
        path = folder / "try-1/run.json"
        item = read_json(path)
        item["switchFrames"]["complete"] -= 1
        write(path, item)
        marker = folder / "accepted.json"
        write(marker, dict(read_json(marker), sha256=sha256(path.read_bytes()).hexdigest()))
        with self.assertRaisesRegex(ValueError, "原始时点"):
            self.execute("resume")

    def test_resume_preserves_failure_and_checks_prefix(self):
        self.setup_baseline()
        self.fail_at = 4
        with self.assertRaisesRegex(RuntimeError, "中断"):
            self.execute()
        self.fail_at = None
        self.execute("resume")
        self.assertEqual(len(self.jobs), 11)
        self.assertEqual(self.jobs[3], self.jobs[4])
        folder = self.output / "comparison/new/gtk3-modern/C-002"
        self.assertTrue((folder / "try-1/request.json").is_file())
        self.assertEqual(read_json(folder / "accepted.json")["attempt"], 2)
        (folder / "accepted.json").unlink()
        with self.assertRaisesRegex(ValueError, "不连续"):
            self.execute("resume")
        self.assertEqual(len(self.jobs), 11)

    def test_changed_old_project_cannot_reuse_identity(self):
        self.setup_baseline()
        self.old["protocol"]["benchmark"] = "changed"
        with self.assertRaisesRegex(ValueError, "原始基线"):
            self.execute()
        self.assertFalse(self.jobs)

    def test_recheck_only_affected_groups(self):
        self.setup_baseline()
        self.old["config"].update(frameworks=["qt6", "gtk3"], layouts=["modern", "classic"])
        plan = dict(projects=dict(old=dict(manifest=self.old)), smoke=False)
        jobs = list(cli.schedule(plan, "D", ["qt6-classic"]))
        self.assertEqual(jobs, [(side, ("qt6", "classic", "D", i))
                                for i in range(1, 6) for side in ("old", "new")])

    def test_source_or_build_drift_before_resume(self):
        self.setup_baseline()
        self.fail_at = 2
        with self.assertRaises(RuntimeError):
            self.execute()
        (self.trees["old"] / "tokens.json").write_text("changed")
        with self.assertRaisesRegex(ValueError, "源码"):
            self.execute("resume")
        self.assertEqual(len(self.jobs), 2)

    def test_drift_during_run_does_not_seal_report(self):
        self.setup_baseline()
        self.changes["new", "C"] = lambda r: (self.trees["new"] / "tokens.json").write_text("changed")
        with self.assertRaisesRegex(ValueError, "采集期间"):
            self.execute()
        with self.assertRaisesRegex(ValueError, "前后指纹"):
            self.execute("report")

    def test_wrong_method_host_engine_or_machine(self):
        self.setup_baseline()
        for key, value in (("protocol", {"benchmark": "other"}), ("machine", {"id": "other"}),
                           ("config", {"paint": True}), ("builds", {"gtk3": self.old["builds"]["gtk3"]}),
                           ("builds", {"gtk3": dict(self.new["builds"]["gtk3"], executable="old")})):
            with self.subTest(key=key), patch.dict(self.new[key], value), self.assertRaises(ValueError):
                self.execute()
        self.assertFalse(self.jobs)

    def test_foreign_plugin_and_changed_environment(self):
        self.setup_baseline()
        for i, edit in enumerate((lambda r: r["raw"]["phases"]["warm"]["load"].update(mapped=[]),
                                  lambda r: r["environment"].update(refreshHz=120))):
            self.output = self.root / f"trial-{i}"
            self.changes["new", "C"] = edit
            with self.assertRaisesRegex(ValueError, "插件|环境"):
                self.execute()

    def test_reordered_or_duplicated_record(self):
        self.setup_baseline()
        self.execute()
        first = self.output / "comparison/old/gtk3-modern/C-001"
        second = self.output / "comparison/new/gtk3-modern/C-001"
        marker = read_json(second / "accepted.json")
        write(second / "accepted.json", dict(marker, startedUtcSeconds=1))
        with self.assertRaisesRegex(ValueError, "乱序"):
            self.execute("report")
        for name in ("request.json", "run.json"):
            path = second / "try-1" / name
            write(path, dict(read_json(path), id=read_json(first / "try-1" / name)["id"]))
        stamp = sha256((second / "try-1/run.json").read_bytes()).hexdigest()
        write(second / "accepted.json", dict(marker, sha256=stamp))
        with self.assertRaisesRegex(ValueError, "重复"):
            self.execute("report")

    def test_changed_request_raw_value_or_missing_baseline(self):
        self.setup_baseline()
        directory = self.base / "gtk3-modern/A-001"
        path = directory / "try-1/request.json"
        req = read_json(path)
        write(path, dict(req, count=24))
        with self.assertRaisesRegex(ValueError, "采集计划"):
            self.execute()
        write(path, req)
        path = path.parent / "run.json"
        write(path, dict(read_json(path), coldMs=1))
        stamp = sha256(path.read_bytes()).hexdigest()
        marker = directory / "accepted.json"
        write(marker, dict(read_json(marker), sha256=stamp))
        with self.assertRaisesRegex(ValueError, "原始时点"):
            self.execute()
        marker.unlink()
        with self.assertRaisesRegex(ValueError, "完整退出"):
            self.execute()
        self.assertFalse(self.jobs)


class Gtk4ComparisonTests(unittest.TestCase):
    def test_legacy_delivery_requires_both_legacy_registrations_and_adapter(self):
        legacy = SimpleNamespace(files=("themes/{theme}/gtk-4.0/gtk.css",))
        engines = SimpleNamespace(REGISTRY={"gtk4": legacy, "libadwaita": legacy})
        self.assertEqual(gtk4_delivery(), "module")
        with patch("themebridge.engines", engines):
            with self.assertRaisesRegex(ValueError, "声明不完整"):
                gtk4_delivery()
            with patch("themebridge.gtk_adapter", SimpleNamespace()):
                self.assertEqual(gtk4_delivery(), "css")
                engines.REGISTRY["gtk4"] = SimpleNamespace(files=("gtk4/other.so",))
                with self.assertRaisesRegex(ValueError, "声明不完整"):
                    gtk4_delivery()

    def test_each_version_requires_its_own_actual_gtk4_load(self):
        from themebridge.engines import GTK4_MODULE
        plan = sample_plan()
        build = plan["builds"]["gtk3"]
        for key in ("gtk4", "libadwaita"):
            run = sample(request(plan, ("gtk3", "modern", "A", 1), "entry"))
            env = run["environment"]
            toolkit = dict(gtkVersion="4.22")
            if key == "libadwaita":
                toolkit["adwVersion"] = "1.9"
            env.update(framework=key, toolkit=toolkit)
            for phase in run["raw"]["phases"].values():
                load = dict(toolkit, marker=True, theme=env["theme"])
                phase["state"]["load"] = load
                mapped = ["/usr/lib/libadwaita-1.so.0"] if key == "libadwaita" else []
                phase["load"] = dict(load, managed=True, mapped=mapped)
            check_environment(run, plan["config"], build, gtk4_delivery="css")
            for mode in ("module", None, "other"):
                with self.assertRaises(ValueError):
                    check_environment(run, plan["config"], build, gtk4_delivery=mode)
            for phase in run["raw"]["phases"].values():
                phase["load"]["mapped"].insert(0, "build/bundle/" + GTK4_MODULE)
            check_environment(run, plan["config"], build, gtk4_delivery="module")
            with self.assertRaises(ValueError):
                check_environment(run, plan["config"], build, gtk4_delivery="css")

    def test_comparison_cannot_guess_gtk4_delivery_from_missing_files(self):
        plan = sample_plan()
        plan.update(schema=1, protocol=dict(benchmark="v1", measure="v1", replay="v1", x11="v1"))
        plan["config"]["frameworks"] = ["gtk4"]
        plan["builds"]["gtk4"] = plan["builds"].pop("gtk3")
        new = deepcopy(plan)
        new["builds"]["gtk4"]["bundle"] = "new"
        new["protocol"]["gtk4Delivery"] = "module"
        with self.assertRaisesRegex(ValueError, "入口声明"):
            cli.validate(plan, new, True)
        plan["protocol"]["gtk4Delivery"] = "css"
        cli.validate(plan, new, True)


class ProjectTests(unittest.TestCase):
    def test_subprocess_checks_the_selected_project_without_building(self):
        root = Path(self.enterContext(TemporaryDirectory())) / "旧 树"
        source = root / "tools/visual/workspace"
        copytree(WORKSPACE.parent, source.parent)
        (root / "build/bundle").mkdir(parents=True)
        config = sample_plan()["config"]
        result = invoke(root, config)
        (root / "build/bundle/token").touch()
        self.assertNotEqual(result["builds"], invoke(root, config)["builds"])
        with self.assertRaisesRegex(RuntimeError, "宿主"):
            invoke(root, dict(config, frameworks=["qt6"]))
        self.assertFalse((root / "build/workspace").exists())
        host = root / "build/workspace/widgets/qt6"
        host.parent.mkdir(parents=True)
        host.write_bytes(b"old")
        host.chmod(0o755)
        write(host.with_suffix(".build.json"), dict(source="stale", compiler="c++",
                                                    executable=sha256(b"old").hexdigest()))
        with self.assertRaisesRegex(RuntimeError, "不符"):
            invoke(root, dict(config, frameworks=["qt6"]))
        self.assertEqual(host.read_bytes(), b"old")

    def test_attempt_is_dispatched_in_each_selected_tree(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        for side in ("old", "new"):
            tree = root / side
            source = tree / "tools/visual/workspace"
            (source / "benchmark").mkdir(parents=True)
            (source / "replay").mkdir()
            (source / "replay/session.py").write_text("from pathlib import Path\nROOT = Path.cwd()\n")
            (source / "benchmark/plan.py").write_text("def plan(config):\n    return config\n")
            (source / "benchmark/__main__.py").write_text(
                "from pathlib import Path\ndef attempt(root, manifest, slot):\n"
                "    (root / slot[0]).write_text(str(Path.cwd()))\n")
            invoke(tree, {}, [str(root), {}, [side + ".txt"]])
            self.assertEqual((root / (side + ".txt")).read_text(), str(tree))
