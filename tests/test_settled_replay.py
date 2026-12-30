# SPDX-License-Identifier: GPL-3.0-or-later
"""补采只改变普通帧就绪等待，保留原输入、时点、构建和轮次。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import cairo

from tools.visual import settled_replay as replay


class SettledTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/"build/journeys"
        self.root.mkdir(parents=True)
        self.key = "quick/classic/columns/soft-blue-default-1x"
        self.plan = replay.matrix.get_plan({"matrix": "journeys"})
        self.case = self.plan["cases"][self.key]
        self.stamp = dict(commit="A", builds={"quick": {"bundle": "B"}})
        replay.write(self.root/"plan.json", self.plan)
        replay.write(self.root/"build.json", self.stamp)
        self.old = self.root/"cases"/self.key/"run-1"
        self.old.mkdir(parents=True)
        self.dest = self.old.with_name("run-2")
        tree = patch.object(replay, "ROOT", Path(tmp.name))
        tree.start()
        self.addCleanup(tree.stop)

    def test_plan_keys_and_attempts(self):
        self.assertEqual(replay.selected(self.root, [self.key]), {self.key: self.case})
        for bad in ([], [self.key, self.key], ["bogus"]):
            with self.assertRaises(ValueError):
                replay.selected(self.root, bad)
        self.assertEqual(replay.next_attempt(self.root, self.key), self.dest)
        self.dest.with_name("run-2-error.json").write_text("{}")
        self.assertEqual(replay.next_attempt(self.root, self.key).name, "run-3")
        self.plan["cases"].popitem()
        replay.write(self.root/"plan.json", self.plan)
        with self.assertRaises(ValueError):
            replay.selected(self.root, [self.key])

    def test_commit_or_binary_change_blocks_launch(self):
        for invalid in (dict(self.stamp, commit="B"), dict(self.stamp, builds={})):
            with patch.object(Path, "cwd", return_value=replay.ROOT), \
                    patch.object(replay.matrix, "identity", return_value=invalid), \
                    self.assertRaisesRegex(ValueError, "指纹"):
                replay.run_case(self.case, self.dest)
        self.assertFalse(self.dest.exists())

    def test_old_attempt_and_number_gap_rejected(self):
        (self.old/"result.json").write_text("原始资料")
        with patch.object(Path, "cwd", return_value=replay.ROOT), \
                patch.object(replay.matrix, "identity", return_value=self.stamp):
            for dest in (self.old, self.old.with_name("run-3")):
                with self.assertRaisesRegex(ValueError, "下一轮"):
                    replay.run_case(self.case, dest)
        self.assertEqual((self.old/"result.json").read_text(), "原始资料")

    def test_linked_evidence_and_wrong_case_rejected(self):
        with self.assertRaises(ValueError):
            replay.check_plan(self.dest, dict(self.case, layout="modern"))
        self.dest.symlink_to(self.old)
        with self.assertRaises(ValueError):
            replay.check_plan(self.dest, self.case)

    def test_abnormal_exit_rejects_complete_report(self):
        def failure(dest, timeout):
            replay.write(dest/"result.json", dict(run="bad", complete=True))
            return 2
        with patch.object(Path, "cwd", return_value=replay.ROOT), \
                patch.object(replay.matrix, "identity", return_value=self.stamp), \
                patch.object(replay, "execute", side_effect=failure), self.assertRaisesRegex(ValueError, "退出"):
            replay.run_case(self.case, self.dest)
        self.assertTrue(self.old.is_dir())
        self.assertTrue(self.dest.with_name("run-2-error.json").exists())
        self.assertEqual(replay.read_json(self.dest/"exit.json")["status"], 2)

    def test_driver_and_inputs_checked_as_plain_files(self):
        self.dest.mkdir()
        replay.write(self.dest/"request.json", self.case)
        identity = replay.provenance(self.dest, self.case, self.stamp)
        replay.write(self.dest/"controller.json", identity)
        archive = self.dest/replay.SCRIPT.name
        archive.write_bytes(replay.SOURCE)
        self.assertEqual(replay.check_files(self.dest, self.case, self.stamp), identity)
        archive.write_text("替换")
        with self.assertRaises(ValueError):
            replay.check_files(self.dest, self.case, self.stamp)
        archive.write_bytes(replay.SOURCE)
        replay.write(self.dest/"request.json", dict(self.case, scale=2))
        with self.assertRaises(ValueError):
            replay.check_files(self.dest, self.case, self.stamp)
        replay.write(self.dest/"request.json", self.case)
        (self.dest/"result.json").symlink_to(archive)
        with self.assertRaises(ValueError):
            replay.check_files(self.dest, self.case, self.stamp)


class ReadinessTests(TestCase):
    def setUp(self):
        self.state = dict(window=dict(width=60, height=50, scale=1), objects={}, values={})

    def test_clear_rejects_empty_and_clipped_rows(self):
        objects = self.state["objects"]
        def accepts(name):
            return replay.ready("columns", {"id": name}, self.state, None)
        self.assertFalse(accepts("clear"))
        self.assertTrue(accepts("none"))
        objects["row.t01"] = dict(rect=[0, 70, 30, 20])
        self.assertFalse(accepts("clear"))
        objects["row.t01"]["rect"][1] = 0
        objects["row.t03"] = dict(rect=[0, 20, 30, 20])
        self.assertTrue(accepts("clear"))
        self.assertFalse(accepts("none"))

    def test_invalid_message_must_be_below_path(self):
        self.state["objects"].update(path=dict(rect=[10, 20, 20, 10]), invalid=dict(rect=[0, 0, 30, 5]))
        self.assertFalse(replay.ready("form-draft", dict(id="invalid"), self.state, None))
        self.state["objects"]["invalid"]["rect"][1] = 31
        self.assertTrue(replay.ready("form-draft", dict(id="invalid"), self.state, None))

    def test_partial_text_is_not_ready(self):
        previous = dict(values=dict(text="名字", selection=[1, 1]))
        step = dict(id="write", text="draft")
        for text in ("名d字", "名字draft", "名draft字"):
            self.state["values"].update(dirty=True, text=text)
            self.assertEqual(replay.ready("edit-draft", step, self.state, previous), text == "名draft字")

    def test_cursor_only_and_outside_region_do_not_count(self):
        self.state["objects"]["body"] = dict(rect=[10, 10, 30, 20])
        a, b = [cairo.ImageSurface(cairo.FORMAT_RGB24, 60, 50) for _ in range(2)]
        painter = cairo.Context(b)
        painter.set_source_rgb(1, 1, 1)
        for x, width, ready in [(0, 8, False), (10, 1, False), (12, 5, True)]:
            painter.rectangle(x, 12, width, 10)
            painter.fill()
            self.assertEqual(replay.changed(a, b, self.state, "body"), ready)

    def test_timed_and_transient_records_go_straight_to_original(self):
        driver = object.__new__(replay.Driver)
        for action, deferred, target in [("press", True, 80), ("click", True, 100), ("click", False, 80),
                                         ("release-at", False, None), ("wait", False, None), ("click", True, None)]:
            step = dict(action=action)
            if target:
                step["atMs"] = target
            driver.defer = deferred
            with patch.object(replay.worker.Driver, "record") as record, \
                    patch.object(replay.worker.Driver, "collect") as collect:
                driver.collect(step, {}, 5)
                driver.record(step, {}, self.state, 5, target)
                collect.assert_called_once_with(step, {}, 5)
                record.assert_called_once_with(step, {}, self.state, 5, target)

    def test_ordinary_delay_never_shortens_existing_wait(self):
        driver = object.__new__(replay.Driver)
        driver.defer = False
        for original in [0, 650]:
            step = dict(action="click", settleMs=original)
            with patch.object(replay.worker.Driver, "collect") as collect:
                driver.collect(step, {}, 5)
                self.assertEqual(collect.call_args.args[0]["settleMs"], max(original, replay.STABLE_MS))
                self.assertEqual(step["settleMs"], original)

    def test_second_read_cannot_use_changed_state_or_pixels(self):
        driver = object.__new__(replay.Driver)
        display = object.__new__(replay.Display)
        display.xid, display.origin, display.request_ns = 9, [0, 0], 1
        driver.display = display
        driver.defer = False
        driver.report = dict(steps=[], settled={})
        driver.options = dict(scenario="handoff")
        initial = dict(self.state, seq=1)
        first, changed = [cairo.ImageSurface(cairo.FORMAT_RGB24, 60, 50) for _ in range(2)]
        painter = cairo.Context(changed)
        painter.set_source_rgb(1, 1, 1)
        painter.paint()

        def original(*args):
            display.capture_frame()
            return True

        for state, after, accepted in [(dict(initial, seq=2), first, False), (initial, changed, False),
                                       (initial, first, True)]:
            with patch.object(driver, "read", side_effect=[initial, initial, state]), \
                    patch.object(replay.worker.Display, "capture_frame", side_effect=[first, after]), \
                    patch.object(replay.worker.Driver, "record", side_effect=original), \
                    patch.object(replay.time, "sleep"):
                self.assertEqual(driver.record(dict(id="ready"), {}, initial, 0, None), accepted)
                self.assertIsNone(display.check)
                self.assertEqual("ready" in driver.report["settled"], accepted)

    def test_missing_keys_digest_or_too_close_probe_rejected(self):
        with TemporaryDirectory() as folder:
            dest = Path(folder)
            frame = cairo.ImageSurface(cairo.FORMAT_RGB24, 60, 50)
            frame.write_to_png(str(dest/"shot.png"))
            first = 1 + 1_000_000 * replay.STABLE_MS
            stamp = dict(firstNs=first, lastNs=first + 1_000_000 * replay.GAP_MS,
                         firstRgbSha256=replay.rgb_digest(frame), seq=1)
            item = dict(input={}, state=dict(self.state, seq=1), screenshot="shot.png")
            entry = dict(item, input=dict(completedNs=1, keys="qq"))
            report = dict(options=dict(scenario="example"), steps=[item, entry],
                          settled=dict(ready=stamp, change=stamp))
            scenario = dict(steps=[dict(id="change", action="type", text="qq")])
            with patch.object(replay.worker, "scenario_for", return_value=scenario):
                replay.verify_steps(dest, report)
                for delta in (dict(lastNs=stamp["lastNs"]-1), dict(firstRgbSha256="other"), dict(seq=2)):
                    report["settled"]["change"] = dict(stamp, **delta)
                    with self.assertRaises(ValueError):
                        replay.verify_steps(dest, report)
                report["settled"]["change"] = stamp
                entry["input"]["keys"] = "q"
                with self.assertRaisesRegex(ValueError, "按键"):
                    replay.verify_steps(dest, report)
