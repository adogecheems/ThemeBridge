# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.visual.workspace.filecheck.audit import audit, verify_gesture
from tools.visual.workspace.filecheck.plan import LAST, arrived, expected, sample, scenario
from tools.visual.workspace.filemodel import FileListing
from tools.visual.workspace.replay.session import write
from tools.visual.workspace.spec import validate


class FileTreeTests(unittest.TestCase):
    def setUp(self):
        self.tree = FileListing()
        self.tree.files = {r["id"]: r for r in sample()["files"]}
        self.wanted = expected()

    def test_toggle_branch_and_propagate(self):
        for action, key in (("ready", None), ("all", "home"), ("branch", "photos"),
                            ("child", "lake"), ("check", "notes")):
            if key:
                self.tree.toggle_branch(key)
            self.assertEqual(self.tree.check_states(), self.wanted[action]["fileChecks"])
        self.tree.files["notes"]["parent"] = "photos"
        self.assertEqual(self.tree.check_states(), self.wanted["move"]["fileChecks"])
        self.tree.toggle_branch("notes")
        self.assertEqual(self.tree.check_states(), self.wanted["propagate"]["fileChecks"])
        self.tree.toggle_branch("home")
        self.assertEqual(set(self.tree.check_states().values()), {0})

    def test_unchanged_source_and_independent_expected_maps(self):
        original = validate.read_json(validate.ROOT / "data.json")["files"]
        extra = sample()["files"]
        self.assertEqual(extra[:len(original)], original)
        self.assertEqual(extra[-1]["id"], LAST)
        self.assertNotIn(LAST, [r["id"] for r in original])
        self.assertNotEqual(self.wanted["rename"]["fileNames"]["notes"], "draft")
        self.assertEqual(self.wanted["commit"]["fileNames"]["notes"], "draft")
        self.assertEqual(self.wanted["commit"]["fileParents"]["notes"], "home")
        self.assertEqual(self.wanted["move"]["fileParents"]["notes"], "photos")

    def test_wrong_parent_or_stale_mark_rejected(self):
        state = dict(values=deepcopy(self.wanted["move"]), objects={
            "tree": {"states": ["partial"]}, "fileCheck.photos": {"states": ["partial"]}})
        self.assertTrue(arrived("move", state, self.wanted))
        for field, value in (("fileParents", "home"), ("fileNames", "notes"), ("fileChecks", 2)):
            with self.subTest(field=field):
                wrong = deepcopy(state)
                wrong["values"][field]["notes"] = value
                self.assertFalse(arrived("move", wrong, self.wanted))
        state["objects"]["tree"]["states"] = ["partial", "selected"]
        self.assertFalse(arrived("move", state, self.wanted))

    def test_directory_activation_requires_the_selected_folder(self):
        steps = scenario()["steps"]
        for target, activation in (("folder", "open"), ("destination", "inspect")):
            selected = next(s for s in steps if s["id"] == target)
            opened = steps[steps.index(selected) + 1]
            self.assertEqual((opened["id"], opened["key"]), (activation, "Return"))
            self.assertEqual(selected["expect"]["focus"], "file.photos")
            state = dict(values=deepcopy(self.wanted[target]), objects={"file.photos": {"states": ["selected"]}})
            self.assertTrue(arrived(target, state, self.wanted))
            state["values"]["fileSelection"] = "notes"
            self.assertFalse(arrived(target, state, self.wanted))
            self.assertEqual(self.wanted[activation]["folder"], "photos")

    def test_bottom_and_selection_required(self):
        state = dict(values=deepcopy(self.wanted["last"]), objects={"file." + LAST: {"states": ["selected"]}})
        self.assertFalse(arrived("last", state, self.wanted))
        state["values"]["fileScroll"] = 1
        self.assertTrue(arrived("last", state, self.wanted))
        state["values"]["fileSelection"] = "probe31"
        self.assertFalse(arrived("last", state, self.wanted))

    def test_selection_persists_when_switching_views(self):
        for step in ("select", "grid", "list"):
            state = dict(values=deepcopy(self.wanted[step]), objects={"file.notes": {"states": ["selected"]}})
            self.assertTrue(arrived(step, state, self.wanted))
            state["values"]["fileSelection"] = ""
            self.assertFalse(arrived(step, state, self.wanted))


class FileGestureTests(unittest.TestCase):
    def setUp(self):
        self.step = next(s for s in scenario()["steps"] if s["id"] == "move")
        self.previous = dict(state=dict(seq=5))
        before = dict(seq=6, window=dict(width=80, height=80, scale=1), objects={
            "file.notes": {"rect": [10, 40, 40, 20]}, "file.photos": {"rect": [10, 8, 40, 20]}})
        self.event = dict(target="file.notes", action="drag", dest="file.photos", dispatched=True,
                          beforeSeq=6, before=before, originPx=[10, 10], pointPx=[40, 60], dropPx=[40, 28],
                          trace=[[40 + 8*i, 60, True] for i in range(5)] +
                          [[round(72 - 32*i/12), round(60 - 32*i/12), True] for i in range(1, 13)] +
                          [[40, 28, False]])
        self.item = dict(input=self.event, state=dict(seq=7))

    def test_press_motion_and_release(self):
        verify_gesture(self.step, self.item, self.previous)
        for field, value in (("pointPx", [40, 28]), ("dropPx", [40, 60]), ("dest", "file.paper"),
                             ("trace", []), ("beforeSeq", 4), ("dispatched", False)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_gesture(self.step, dict(self.item, input=dict(self.event, **{field: value})), self.previous)
        self.event["trace"][5][2] = False
        with self.assertRaises(ValueError):
            verify_gesture(self.step, self.item, self.previous)

    def test_layout_path_or_passive_wait_cannot_substitute_for_file_drag(self):
        self.event["pathPx"] = [[40 + i, 60] for i in range(9)]
        with self.assertRaises(ValueError):
            verify_gesture(self.step, dict(self.item, input=dict(self.event, trace=[])), self.previous)
        with self.assertRaisesRegex(ValueError, "不能替代真实输入"):
            verify_gesture(self.step, dict(self.item, input=dict(self.event, alreadyReached=True)), self.previous)

    def test_drag_begin_native_signal(self):
        self.event["before"].update(framework="gtk3", pid=55)
        with self.assertRaises(ValueError):
            verify_gesture(self.step, self.item, self.previous)
        self.item["state"]["seq"] = 8
        self.event["dragBegin"] = dict(pid=55, seq=7, values={"fileDragging": "notes"},
                                       window=self.event["before"]["window"], page="files")
        verify_gesture(self.step, self.item, self.previous)
        self.event["before"]["framework"] = "quick"
        verify_gesture(self.step, self.item, self.previous)
        self.event["dragBegin"]["values"]["fileDragging"] = "paper"
        with self.assertRaises(ValueError):
            verify_gesture(self.step, self.item, self.previous)

    def test_incomplete_case(self):
        with TemporaryDirectory() as temp:
            output = Path(temp)
            write(output / "result.json", dict(complete=False))
            with self.assertRaises(ValueError):
                audit(output, {})
