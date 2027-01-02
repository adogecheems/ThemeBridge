# SPDX-License-Identifier: GPL-3.0-or-later
"""窗口变窄和导航入口可操作并非同一事件。"""
from copy import deepcopy
import unittest
from unittest.mock import Mock, patch

from tools.visual import state_followup as follow


def view(*names, framework="gtk3", narrow=True):
    return dict(active=True, framework=framework, layout="modern", page="transfers",
                window=dict(xid=7, width=540 if narrow else 1100, height=720, scale=1),
                values=dict(narrow=narrow, selected=["t01"] if "details" in names else []),
                objects={k: dict(rect=[9, 7, 46, 36], states=["normal"]) for k in names})


class NarrowControls(unittest.TestCase):
    def setUp(self):
        self.d = follow.Followup.__new__(follow.Followup)
        self.d.current = Mock(return_value=view("sidebar", narrow=False))
        self.detail = view("back", "details")

    def test_waits_for_real_drawer_button(self):
        ready = view("drawerButton", "row.t01")
        self.d.act = Mock(return_value=ready)
        self.assertEqual(self.d.reveal("drawerButton"), ready)
        reached = self.d.act.call_args.kwargs["predicate"]
        self.assertFalse(reached(view("row.t01")))
        self.assertFalse(reached(view("drawerButton", narrow=False)))
        self.assertTrue(reached(ready))

    def test_activate_only_the_visible_first_row(self):
        for fw in ("gtk3", "gtk4", "libadwaita", "qt5", "qt6", "quick", "kirigami"):
            with self.subTest(framework=fw):
                self.d.act = Mock(side_effect=[view("row.t01", framework=fw), view("back", "details", framework=fw)])
                self.d.reveal("back")
                self.assertEqual(self.d.act.call_args.args,
                                 ("click" if fw in ("gtk3", "quick", "kirigami") else "double-click", "row.t01"))

    def test_existing_detail_does_not_receive_an_extra_click(self):
        self.d.act = Mock(return_value=self.detail)
        self.assertEqual(self.d.reveal("back"), self.detail)
        self.d.act.assert_called_once()
        self.d.act = Mock(return_value=view("back"))
        with self.assertRaises(follow.Unavailable):
            self.d.reveal("back")

    def test_hidden_row_receives_no_input(self):
        self.d.act = Mock(return_value=view("list"))
        with self.assertRaises(follow.Unavailable):
            self.d.reveal("back")
        self.d.act.assert_called_once()

    def test_different_window_selection_or_pane_cannot_satisfy_activation(self):
        for reason in ("wrong-window", "selection", "list", "details"):
            with self.subTest(reason=reason):
                result = deepcopy(self.detail)
                if reason == "wrong-window":
                    result["window"]["xid"] += 1
                elif reason == "selection":
                    result["values"]["selected"] = ["t02"]
                elif reason == "list":
                    result["objects"]["list"] = result["objects"]["back"]
                else:
                    del result["objects"]["details"]
                self.d.act = Mock(side_effect=[view("row.t01"), result])
                with self.assertRaises(follow.Unavailable):
                    self.d.reveal("back")

class DrawerOpening(unittest.TestCase):
    def test_dismissal_plan_waits_for_drawer_before_escape(self):
        driver = follow.Followup.__new__(follow.Followup)
        driver.report = {"request": {"batch": {"targets": [
            {"object": "drawer", "states": ["normal", "focused", "dismiss", "refocus"]}]}}}
        driver.reveal = Mock(return_value=view("drawerButton"))
        state = view("drawer")
        events = []

        def dispatch(action, target, **options):
            events.append((action, target))
            if action == "escape":
                self.assertTrue(options["predicate"](view("drawerButton")))
                return view("drawerButton")
            self.assertEqual(options["timeout"], 3)
            self.assertGreaterEqual(options["minimum"], .45)
            ready = options["predicate"]
            self.assertFalse(ready(view("other")))
            self.assertFalse(ready(state))
            self.assertTrue(ready(state))
            return state

        with patch.object(follow.Exercise, "act", side_effect=dispatch), \
                patch.object(follow.time, "monotonic", side_effect=[0., .12, .13]):
            driver.popup("drawer")
        self.assertEqual(events, [("click", "drawerButton"), ("escape", "drawer")])

    def test_last_frame_cannot_replace_motion_or_wrong_target(self):
        driver = follow.Followup.__new__(follow.Followup)
        state = view("drawer")

        def dispatch(action, target, **options):
            for x in (1, 2, 3):
                state["objects"]["drawer"]["rect"] = [x, 7, 46, 36]
                self.assertFalse(options["predicate"](state))
            return state

        with patch.object(follow.Exercise, "act", side_effect=dispatch), \
                patch.object(follow.time, "monotonic", side_effect=[0., .2, .4]):
            with self.assertRaises(follow.Unavailable):
                driver.act("click", "drawerButton", reveals="drawer", timeout=3)
        with patch.object(follow.Exercise, "act", return_value=state) as dispatch:
            driver.act("hover", "drawerButton", timeout=.1)
            dispatch.assert_called_once_with("hover", "drawerButton", timeout=.1)

    def test_moving_clipped_or_new_window_restarts_interval(self):
        ready = follow.drawer_ready()
        first = view("drawer")
        moving = deepcopy(first)
        moving["objects"]["drawer"]["clip"] = [9, 7, 24, 36]
        other = deepcopy(moving)
        other["window"]["xid"] += 1
        with patch.object(follow.time, "monotonic", side_effect=[0., .08, .2, .27, .4, .51]):
            self.assertFalse(ready(first))
            self.assertFalse(ready(first))
            self.assertFalse(ready(moving))
            self.assertFalse(ready(moving))
            self.assertFalse(ready(other))
            self.assertTrue(ready(other))

    def test_missing_or_inactive_drawer_does_not_use_old_observation(self):
        ready = follow.drawer_ready()
        state = view("drawer")
        with patch.object(follow.time, "monotonic", side_effect=[0., 1., 2., 3.]):
            self.assertFalse(ready(state))
            self.assertFalse(ready(view("drawerButton")))
            self.assertFalse(ready(state))
            self.assertFalse(ready(dict(state, active=False)))
            self.assertFalse(ready(state))
            self.assertTrue(ready(state))
