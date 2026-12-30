# SPDX-License-Identifier: GPL-3.0-or-later
"""替换按钮仅在真实查找命中后进入可用状态。"""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools.visual import state_followup as follow


class ReplaceAction(unittest.TestCase):
    def setUp(self):
        self.d = follow.Followup.__new__(follow.Followup)
        self.d.ready = Mock()
        self.d.display = SimpleNamespace(held=False)
        self.d.output = Path("/unused/plan/batches/0000")
        self.d.report = dict(issues={})
        self.d.pointer = Mock()
        self.d.keyboard = Mock()
        self.before = dict(active=True, page="editor", focus=None, window=dict(xid=23, width=190, height=85),
                           values=dict(text="Notes for June", findText=""),
                           objects=dict(find=dict(rect=[3, 5, 100, 28], states=["normal"]),
                                        replace=dict(rect=[108, 5, 60, 28], states=["disabled"])))
        self.d.current = Mock(return_value=self.before)
        self.clicked = dict(deepcopy(self.before), focus="find")
        self.matched = deepcopy(self.clicked)
        self.matched["values"]["findText"] = "f"
        self.matched["objects"]["replace"]["states"] = ["normal"]
        self.d.act = Mock(side_effect=[self.clicked, self.matched])

    def test_real_input_then_traversal_and_pointer(self):
        wanted = {"hover", "focused", "pointer", "pressed", "release-outside"}
        self.d.replace_button(wanted)
        self.assertEqual(self.d.report["issues"], {})
        first, second = self.d.act.call_args_list
        self.assertEqual(first.args, ("click", "find"))
        self.assertEqual(second.args, ("key", "find"))
        self.assertEqual(second.kwargs["key"], "f")
        self.assertFalse(second.kwargs["predicate"](self.clicked))
        self.assertTrue(second.kwargs["predicate"](self.matched))
        self.d.keyboard.assert_called_once_with({"replace": wanted})
        self.d.pointer.assert_called_once_with("replace", wanted)

    def test_wrong_focus_cannot_type(self):
        self.clicked["focus"] = "body"
        self.d.replace_button({"hover"})
        self.assertEqual(self.d.act.call_count, 1)
        self.d.pointer.assert_not_called()
        self.assertIn("replace", self.d.report["issues"])

    def test_existing_query_or_no_matching_character(self):
        for query, text in [("x", "for"), ("", "abc")]:
            self.before["values"].update(findText=query, text=text)
            self.d.replace_button({"focused"})
            self.d.act.assert_not_called()
            self.d.keyboard.assert_not_called()

    def test_incorrect_result_cannot_claim_enabled(self):
        for failure in ("disabled", "window", "text", "query"):
            with self.subTest(failure=failure):
                state = deepcopy(self.matched)
                if failure == "disabled":
                    state["objects"]["replace"]["states"] = ["disabled"]
                elif failure == "window":
                    state["window"]["xid"] += 1
                elif failure == "text":
                    state["values"]["text"] += "f"
                else:
                    state["values"]["findText"] = "x"
                self.d.act.side_effect = [self.clicked, state]
                self.d.replace_button({"focused", "pressed"})
                self.d.keyboard.assert_not_called()
                self.d.pointer.assert_not_called()

    def test_other_states_stay_on_the_original_path(self):
        with patch.object(follow, "read_json", return_value={}), patch.object(self.d, "replace_button") as single, \
                patch.object(follow.Exercise, "run_batch") as normal:
            self.d.run_batch([dict(object="replace", states=["normal", "focused"])])
            single.assert_called_once_with({"normal", "focused"})
            self.d.run_batch([dict(object="replace", states=["inactive"])])
            self.d.run_batch([dict(object=k, states=["focused"]) for k in ("replace", "find")])
            self.assertEqual(normal.call_count, 2)
