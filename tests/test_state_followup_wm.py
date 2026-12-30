# SPDX-License-Identifier: GPL-3.0-or-later
"""用独立的人工记录检查窗口管理器证据，不连接用户桌面。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools.visual import state_followup as follow
from tools.visual.workspace.replay.session import write


class InactiveWindowManager(unittest.TestCase):
    def setUp(self):
        self.identity = follow.controller("a"*64)
        self.config = dict(version=1, name="IceWM", path="/private/icewm", sha256="b"*64,
                           planSha256="a"*64, controllerSha256=self.identity["sha256"], preferences="ShowTaskBar=0\n")
        self.wm = dict(config=deepcopy(self.config), pid=490, checkXid=25, wmName="IceWM 4.2.0", display=":12",
                       frames=[])
        self.target = dict(framework="gtk4", object="button", states=["inactive"])
        self.batch = dict(framework="gtk4", targets=[self.target])
        self.spec = dict(batches=[self.batch])
        self.data = dict(complete=True, pid=501, controller=self.identity, request=dict(batch=self.batch),
                         windowManager=self.wm, frames=[])
        for index, action in enumerate(("ready", "deactivate", "activate")):
            active = action != "deactivate"
            focus = 71 if active else 81
            chain = [71, 70, 69, 68] if active else [81, 80, 79]
            event = dict(action=action, dispatched=index > 0)
            if not active:
                event["focusXid"] = focus
            self.wm["frames"].append(dict(xid=70, clientPid=501, focusXid=focus, focusChain=chain,
                                          clientChain=[70, 69, 68], netActive=70 if active else 81,
                                          netFocused=active, requestNs=100+index))
            state = dict(pid=501, active=active, window=dict(xid=70))
            self.data["frames"].append(dict(xid=70, state=state, input=event, focusXid=focus, requestNs=100+index))

    def test_descendant_focus_is_preserved_even_without_live_binary(self):
        with patch.object(follow.subprocess, "Popen", side_effect=AssertionError):
            follow.check_wm_result(self.data, self.config)
        self.assertEqual([f["focusXid"] for f in self.data["frames"]], [71, 81, 71])

    def test_configuration_is_strictly_bound_to_plan_and_driver(self):
        for change in (dict(version=True), dict(unknown=1), dict(name="another"), dict(path="icewm"),
                       dict(path="/private/../icewm"), dict(path="/private/other"), dict(path=None),
                       dict(preferences=""), dict(sha256="z"*64), dict(controllerSha256="0"*64),
                       dict(planSha256="1"*64)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                follow.check_wm_config(self.config | change, "a"*64, self.identity["sha256"])

    def test_reject_non_gtk_or_mixed_state_before_archiving(self):
        with TemporaryDirectory() as directory, patch.object(follow, "load_plan", return_value=(self.spec, "a"*64)), \
                patch.object(follow, "execute") as launch:
            root = Path(directory)
            for framework, states in (("qt5", ["inactive"]), ("gtk3", ["inactive", "hover"]), ("gtk4", [])):
                self.batch["framework"] = self.target["framework"] = framework
                self.target["states"] = states
                with self.assertRaises(ValueError):
                    follow.run(root, False, 0, Path("/private/icewm"))
            self.assertFalse(list(root.iterdir()))
            launch.assert_not_called()

    def test_resume_needs_an_explicit_unchanged_binary(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root/"icewm"
            path.write_bytes(b"test fixture")
            path.chmod(0o700)
            config = follow.wm_config(path, self.identity)
            with self.assertRaises(ValueError):
                follow.load_wm(root, self.spec, self.identity, path)
            write(root/"wm.json", config)
            self.assertEqual(follow.load_wm(root, self.spec, self.identity, path), config)
            path.write_bytes(b"changed")
            for chosen in (None, path):
                with self.assertRaises(ValueError):
                    follow.load_wm(root, self.spec, self.identity, chosen)
            path.unlink()
            self.assertEqual(follow.load_wm(root, self.spec, self.identity, None, audit=True), config)

    def test_offline_audit_rejects_partial_pairs_before_original_summary(self):
        with TemporaryDirectory() as directory, patch.object(follow, "load_plan", return_value=(self.spec, "a"*64)), \
                patch.object(follow.report, "summarize") as summary:
            root = Path(directory)
            write(root/"controller.json", self.identity)
            write(root/"build.json", {})
            (root/follow.SCRIPT.name).write_bytes(follow.SCRIPT.read_bytes())
            folder = root/"batches/0000"
            folder.mkdir(parents=True)
            write(folder/"result.json", self.data)
            with self.assertRaises(ValueError):
                follow.run(root, True, 0)
            write(root/"wm.json", self.config)
            self.data.pop("windowManager")
            write(folder/"result.json", self.data)
            with self.assertRaises(ValueError):
                follow.run(root, True, 0)
            summary.assert_not_called()

    def test_missing_or_mismatched_identity_is_not_accepted(self):
        for change in (dict(config=self.config | dict(sha256="0"*64)), dict(pid=501), dict(pid=True),
                       dict(checkXid=70), dict(display="remote:2"), dict(wmName="unknown"),
                       dict(frames=self.wm["frames"][:2])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                follow.check_wm_result(self.data | dict(windowManager=self.wm | change), self.config)
        for change in (dict(complete=False), dict(error="失败"), dict(pid=999), dict(windowManager=None)):
            with self.assertRaises(ValueError):
                follow.check_wm_result(self.data | change, self.config)

    def test_original_states_anchors_and_order_are_required(self):
        for index, change in ((0, dict(focusXid=70)), (0, dict(xid=90)), (1, dict(requestNs=199)),
                              (1, dict(input=dict(action="deactivate", focusXid=81, dispatched=False))),
                              (1, dict(input=dict(action="deactivate", focusXid=70, dispatched=True))),
                              (2, dict(input=dict(action="observe")))):
            data = deepcopy(self.data)
            data["frames"][index].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                follow.check_wm_result(data, self.config)
        self.data["frames"][1]["state"]["active"] = True
        with self.assertRaises(ValueError):
            follow.check_wm_result(self.data, self.config)

    def test_ancestor_substitution_foreign_client_and_stale_records_are_rejected(self):
        for index, change in ((0, dict(clientPid=91)), (0, dict(focusChain=[70, 69, 68])),
                              (1, dict(netActive=70)), (1, dict(netFocused=True)), (1, dict(netFocused=0)),
                              (1, dict(focusChain=[81, 70, 69, 68])), (1, dict(clientChain=[70, 70])),
                              (1, dict(focusChain=[81, 80, 80])), (1, dict(focusXid=70)),
                              (2, dict(focusChain=[71, 99, 70, 69, 68])), (2, dict(clientChain=[70, 69])),
                              (2, dict(requestNs=100)), (2, dict(netActive=81)), (2, dict(extra="unknown"))):
            data = deepcopy(self.data)
            data["windowManager"]["frames"][index].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                follow.check_wm_result(data, self.config)

    def test_managed_child_refuses_non_private_environment(self):
        with patch.dict(follow.os.environ, {"HOME": "/tmp/not-a-test"}, clear=True), \
                patch.object(follow, "Screen") as screen, patch.object(follow.subprocess, "Popen") as launch:
            with self.assertRaises(ValueError):
                follow.managed_child(None, None, Path("/private/icewm"), self.config)
            screen.assert_not_called()
            launch.assert_not_called()

    def wheel_example(self):
        self.batch.update(page="transfers", targets=[dict(self.target, object=key)
                                                   for key in ("row.t02", "progress.t02")])
        frames, records = self.data["frames"], self.wm["frames"]
        frames.insert(1, deepcopy(frames[0]))
        records.insert(1, deepcopy(records[0]))
        for i, (frame, record) in enumerate(zip(frames, records)):
            frame["requestNs"] = record["requestNs"] = 100+i*100
            frame.update(originPx=[10, 20], held=False, pointerPx=[60, 70])
            state = frame["state"]
            state["window"].update(width=100, height=100, scale=1)
            state.update(page="transfers", seq=i+1, values={"scrollRaw": 40 if i else 0},
                         objects={"list": dict(rect=[0, 0, 100, 100], states=["normal"])})
            key = "t02" if i else "t01"
            state["objects"]["row."+key] = dict(rect=[0, 10, 100, 40], states=["normal"])
            state["objects"]["progress."+key] = dict(rect=[50, 15, 30, 20], states=["normal"])
        frames[1]["input"] = dict(action="scroll", target="list", ticks=1, beforeSeq=1, dispatched=True,
                                  originPx=[10, 20], pointPx=[60, 70], startedNs=110, completedNs=150)
        records[1]["wheel"] = [dict(chain=[70, 69, 68], pointPx=[60, 70], focusXid=71,
                                    button=5, down=down, atNs=120+j) for j, down in enumerate((True, False))]

    def test_wheel_does_not_require_or_invent_backdrop_on_visible_rows(self):
        self.wheel_example()
        follow.check_wm_result(self.data, self.config)
        self.assertEqual(self.data["frames"][2]["state"]["objects"]["progress.t02"]["states"], ["normal"])

    def test_wrong_wheel_target_chain_direction_or_missing_child_fails(self):
        self.wheel_example()
        for change in (dict(chain=[80, 69, 68]), dict(pointPx=[59, 70]), dict(focusXid=80), dict(button=4),
                       dict(down=False), dict(atNs=105)):
            data = deepcopy(self.data)
            data["windowManager"]["frames"][1]["wheel"][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                follow.check_wm_result(data, self.config)
        for change in (dict(ticks=-1), dict(target="row.t01"), dict(dispatched=False), dict(ticks=2)):
            data = deepcopy(self.data)
            data["frames"][1]["input"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                follow.check_wm_result(data, self.config)
        for index in (1, 2, 3):
            data = deepcopy(self.data)
            data["frames"][index]["state"]["objects"].pop("progress.t02")
            with self.assertRaises(ValueError):
                follow.check_wm_result(data, self.config)
        self.data["frames"][1]["state"]["values"]["scrollRaw"] = 0
        with self.assertRaises(ValueError):
            follow.check_wm_result(self.data, self.config)

    def test_wide_or_mixed_batch_keeps_original_non_scroll_path(self):
        self.wheel_example()
        self.assertEqual(follow.wheel_targets(self.batch), ["row.t02", "progress.t02"])
        for other in ("progress.t04", "search"):
            self.batch["targets"][1]["object"] = other
            self.assertEqual(follow.wheel_targets(self.batch), [])
