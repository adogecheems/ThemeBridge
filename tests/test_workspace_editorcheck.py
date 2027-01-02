# SPDX-License-Identifier: GPL-3.0-or-later
"""人工构造的边界只检查判据，不作为实测结果。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import cairo

from tools.visual.workspace.editorcheck.__main__ import check_plan, plan, summarize
from tools.visual.workspace.editorcheck.audit import ime_check, input_check
from tools.visual.workspace.editorcheck.ime import InputMethod, session
from tools.visual.workspace.editorcheck.pixels import blocks, paper, selection, verify_zoom
from tools.visual.workspace.editorcheck.steps import scenario
from tools.visual.workspace.editorcheck.worker import Editor
from tools.visual.workspace.replay.session import WORKSPACE
from tools.visual.workspace.spec.validate import read_json


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.data = read_json(WORKSPACE/"spec/data.json")

    def test_combined_plan_uses_both_layouts(self):
        self.assertEqual(len(plan()), 14)
        for option in plan():
            steps = {step["id"]: step for step in scenario(self.data, option)["steps"]}
            self.assertEqual(len(steps), 30)
            for key in ("small", "wide", "back", "text"):
                self.assertEqual(steps[key]["expect"]["values"]["selection"], [0, 5])
            self.assertEqual(steps["reopen"]["expect"]["values"]["text"], self.data["editor"]["text"])
            self.assertEqual(steps["match"]["expect"]["values"]["selection"], [21, 24])
            self.assertEqual(steps["compose"]["action"], "compose")
            self.assertEqual(steps["commit"]["key"], "space")

    def test_preview_and_unsaved_dialog_follow_the_actual_input_file(self):
        for item in self.data["files"]:
            if item["id"] == "lake":
                item["name"] = "春雨.png"
            if item["id"] == "notes":
                item["name"] = "新草稿.txt"
        self.data["files"].reverse()
        for option in plan():
            checks = {s["id"]: s["expect"].get("values", {}) for s in scenario(self.data, option)["steps"]}
            self.assertEqual(checks["image"]["previewCaption"], "春雨.png  100%")
            self.assertEqual(checks["larger"]["previewCaption"], "春雨.png  125%")
            self.assertEqual(checks["restore"]["previewCaption"], "春雨.png  100%")
            self.assertEqual(checks["prompt"]["promptFile"], "新草稿.txt")
            self.assertEqual(checks["prompt-again"]["promptFile"], "新草稿.txt")

    def test_renamed_file_requires_commit_and_both_dialogs(self):
        for option in plan(check="rename"):
            steps = {s["id"]: s for s in scenario(self.data, option)["steps"]}
            self.assertEqual(steps["edit-name"]["key"], "F2")
            self.assertEqual(steps["commit-name"]["expect"]["absent"], ["rename"])
            for name in ("prompt", "prompt-again"):
                self.assertEqual(steps[name]["expect"]["values"]["promptFile"], steps["write-name"]["text"])
            self.assertNotIn("compose", steps)

    def test_audit_rejects_truncated_or_changed_plan(self):
        filters = dict(framework=None, layout=None, check="both", scale=1)
        check_plan(plan(), filters)
        for wrong in (plan()[1:], plan()+plan()[:1], plan(check="edit"), plan(scale=2)):
            with self.assertRaises(ValueError):
                check_plan(wrong, filters)

    def test_direct_edit_does_not_count_as_ime(self):
        edit = scenario(self.data, plan(check="edit")[0])
        ime = scenario(self.data, plan(check="ime")[0])
        self.assertNotIn("compose", {step["action"] for step in edit["steps"]})
        self.assertNotIn("type", {step["action"] for step in ime["steps"]})
        self.assertEqual(ime["steps"][-2]["expect"]["values"]["text"], self.data["editor"]["text"])

    def test_no_session_or_foreign_ibus(self):
        with self.assertRaises(ValueError):
            session(dict(HOME="/home/user", DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/1000/bus"))
        method = InputMethod({"IBUS_ADDRESS": "unix:path=/tmp/guest"}, Mock(pid=9), "/tmp/guest", {})
        method.process.poll.return_value = None
        with patch("tools.visual.workspace.editorcheck.ime.owner", return_value=13), patch("subprocess.run") as run:
            with self.assertRaises(ValueError):
                method.command("engine", "libpinyin")
            run.assert_not_called()

    def test_real_composition_and_commit_required(self):
        info = dict(provider="IBus", busPid=11, pid=17, preedit="ni hao",
                    switches=[dict(actual="xkb:us::eng"), dict(actual="libpinyin")])
        pre = dict(composing=True, preedit="ni hao", dirty=False, selection=[0, 0], text="原件")
        committed = dict(composing=False, preedit="", dirty=True, text="你好原件", selection=[2, 2])
        ime_check(info, pre, committed)
        with self.assertRaises(ValueError):
            ime_check(dict(info, preedit="年"), dict(pre, preedit="年"), committed)
        for wrong in [dict(pre, dirty=True), dict(pre, preedit=""), dict(pre, composing=False)]:
            with self.assertRaises(ValueError):
                ime_check(info, wrong, committed)
        for wrong in [dict(committed, text="nihao原件"), dict(committed, composing=True),
                      dict(committed, text="你好你好原件"), dict(committed, selection=[0, 0])]:
            with self.assertRaises(ValueError):
                ime_check(info, pre, wrong)

    def test_wait_for_complete_preedit_then_check_again_before_commit(self):
        editor = Editor(None, Mock(), Path("."), dict(options={}, ime={}), {}, {})
        state = dict(seq=4, focus="body", objects=dict(body=dict(rect=[0, 0, 5, 5])),
                     window=dict(width=10, height=10), values=dict(selection=[0, 0], preedit="年"))
        step = dict(id="compose", target="body")
        with patch("tools.visual.workspace.replay.worker.Driver.record", return_value=True) as record:
            self.assertFalse(editor.record(step, {}, state, 0, None))
            record.assert_not_called()
            state["seq"] = 5
            state["values"]["preedit"] = "你好"
            self.assertTrue(editor.record(step, {}, state, 0, None))
            record.assert_called_once()
        self.assertEqual([v["preedit"] for v in editor.report["ime"]["observed"]], ["年", "你好"])
        state["values"]["preedit"] = "你"
        with self.assertRaisesRegex(ValueError, "提交前"):
            editor.send(dict(action="commit", target="body", key="space"), state)
        editor.display.key.assert_not_called()

    def test_wrong_link_or_point_cannot_navigate(self):
        bounds = [10, 15, 40, 30]
        before = dict(originPx=[4, 6], state=dict(seq=1, window=dict(width=100, height=100, scale=2),
                      objects=dict(sidebar=dict(rect=[0, 0, 60, 90])), values=dict(pageLinks=dict(controls=bounds))))
        step = dict(action="navigate", target="controls", id="away")
        item = dict(input=dict(action="navigate", target="controls", pointPx=[64, 66], beforeSeq=1,
                               dispatched=True, linkRect=bounds), state=dict(seq=2))
        input_check(step, item, before)
        for key, value in (("dispatched", False), ("target", "editor"), ("pointPx", [65, 66]),
                           ("linkRect", [0, 0, 40, 30])):
            bad = deepcopy(item)
            bad["input"][key] = value
            with self.assertRaises(ValueError):
                input_check(step, bad, before)

    def test_unexecuted_and_missing_result_are_distinct(self):
        cases = plan(framework="gtk3")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root/"gtk3/modern").mkdir(parents=True)
            with patch("builtins.print"):
                self.assertEqual(summarize(root, cases, dict(builds={"gtk3": {}})), 1)
            result = read_json(root/"summary.json")
            self.assertEqual([result[k] for k in ("observed", "failed", "notRun")], [0, 1, 1])

    def test_selection_needs_a_visible_fill_inside_the_actual_clip(self):
        region = dict(rect=[0, 0, 60, 48], clip=[8, 4, 42, 36])
        for scale in (1, 2):
            def frame(x, width):
                image = cairo.ImageSurface(cairo.FORMAT_RGB24, 60 * scale, 48 * scale)
                ctx = cairo.Context(image)
                ctx.scale(scale, scale)
                ctx.set_source_rgb(1, 1, 1)
                ctx.paint()
                ctx.set_source_rgb(0.2, 0.4, 0.6)
                ctx.rectangle(x, 6, width, 24)
                ctx.fill()
                return image

            original = frame(0, 0)
            for invalid in (original, frame(10, 1), frame(50, 8)):
                with self.assertRaises(ValueError):
                    selection(original, invalid, region, scale)
            marked = selection(original, frame(15, 19), region, scale)
            self.assertEqual(marked, dict(base="#ffffff", fill="#336699",
                                          pixels=19 * 24 * scale ** 2, longestRunPx=19 * scale))

    def test_zoom_needs_image_pixels_not_just_label(self):
        colors = self.data["editor"]["image"]

        def image(size):
            surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 120, 120)
            painter = cairo.Context(surface)
            for y, row in enumerate(colors):
                for x, color in enumerate(row):
                    painter.set_source_rgb(*(n/255 for n in bytes.fromhex(color[1:])))
                    painter.rectangle(size*x, size*y, size, size)
                    painter.fill()
            return surface

        obj = dict(rect=[0, 0, 120, 120])
        base = blocks(image(40), obj, 1, colors)
        zoom = blocks(image(50), obj, 1, colors)
        verify_zoom(dict(image=base, larger=zoom, restore=base))
        for invalid in [dict(image=base, larger=base, restore=base), dict(image=base, larger=zoom, restore=zoom)]:
            with self.assertRaises(ValueError):
                verify_zoom(invalid)
        with self.assertRaises(ValueError):
            blocks(image(40), dict(obj, clip=[0, 0, 40, 40]), 1, colors)
        with self.assertRaises(ValueError):
            paper(image(40), obj, 1)
