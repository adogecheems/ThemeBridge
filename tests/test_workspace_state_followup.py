# SPDX-License-Identifier: GPL-3.0-or-later
"""补测输入边界。人工记录只用于测试，不加入真实窗口统计。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tools.visual import state_followup as follow
from tools.visual.workspace.exercise import evidence, plan, report
from tools.visual.workspace.exercise.capture import Unavailable
from tools.visual.workspace.replay.session import write


def sample(*names, xid=23, active=True, page="controls"):
    return dict(window=dict(xid=xid, width=145, height=78, scale=1), active=active, page=page,
                objects={key: dict(rect=[6, 6, 133, 33], states=["normal"]) for key in names})


class FileSelection(unittest.TestCase):
    def setUp(self):
        self.driver = follow.Followup.__new__(follow.Followup)

    def test_file_selection_precedes_independent_press(self):
        with patch.object(follow.Exercise, "act") as actual:
            self.driver.act("click", "file.photos")
            options = actual.call_args.kwargs
            self.assertGreaterEqual(options["minimum"], .8)
            self.assertGreater(options["timeout"], options["minimum"])
            self.driver.act("click", "file.paper", minimum=1.2, timeout=3)
            self.assertEqual(actual.call_args.kwargs, dict(minimum=1.2, timeout=3))

    def test_double_click_and_checkboxes_keep_original_input(self):
        with patch.object(follow.Exercise, "act") as actual:
            for action, name in (("double-click", "file.photos"), ("click", "fileCheck.paper"),
                                 ("hover", "file.notes"), ("click", "action")):
                self.driver.act(action, name)
                actual.assert_called_with(action, name)


class WindowCheck(unittest.TestCase):
    def setUp(self):
        self.owner = sample("menuButton")
        self.menu = sample("menuPopup", xid=38)
        self.driver = follow.Followup.__new__(follow.Followup)
        self.driver.display = SimpleNamespace(held=True)
        self.driver.down = self.owner, "menuButton"

    def test_press_opens_menu(self):
        with patch.object(follow.Exercise, "act", side_effect=[self.menu, self.owner]) as send:
            with self.assertRaises(Unavailable):
                self.driver.check_press(self.menu)
            self.assertEqual([c.args for c in send.call_args_list], [("release", "menuButton"), ("escape", "menuPopup")])

    def test_release_may_close(self):
        with patch.object(follow.Exercise, "act", return_value=self.owner) as send:
            with self.assertRaises(Unavailable):
                self.driver.check_press(self.menu)
            self.assertEqual([c.args for c in send.call_args_list], [("release", "menuButton")])

    def test_popup_may_reuse_window(self):
        self.menu["window"]["xid"] = 23
        self.assertEqual(follow.opened(self.owner, self.menu, "menuButton"), "menuPopup")

    def test_unexpected_change_is_error(self):
        for state in (sample("action", xid=98), sample("menuButton", page="editor"),
                      sample("menuButton", xid=53), sample("menuPopup", xid=16, active=False)):
            with self.subTest(state=state), self.assertRaises(ValueError):
                self.driver.check_press(state)

    def test_wrong_owner_never_counts_as_return(self):
        for state in (sample("menuButton", "menuPopup"), sample("menuButton", page="files"),
                      sample("menuButton", active=False), sample("menuButton", xid=53), sample("action")):
            with self.subTest(state=state), patch.object(follow.Exercise, "act", side_effect=[self.menu, state]):
                with self.assertRaises(ValueError):
                    self.driver.check_press(self.menu)

    def test_nested_popup_can_arrive_after_press_frame(self):
        owner = sample("menuPopup", "submenuTrigger", xid=62)
        self.driver.down = owner, "submenuTrigger"
        self.driver.check_press(owner)
        self.driver.moving = True
        sub = sample("submenu", xid=95)
        with patch.object(follow.Exercise, "current", return_value=sub), \
                patch.object(follow.Exercise, "act", side_effect=[sub, owner]) as send:
            with self.assertRaises(Unavailable):
                self.driver.current()
        self.assertFalse(self.driver.moving)
        self.assertEqual([c.args for c in send.call_args_list], [("release", "submenuTrigger"), ("escape", "submenu")])

    def nested_frames(self):
        self.owner["seq"] = 1
        parent = sample("menuPopup", "submenuTrigger", xid=62)
        sub = sample("submenu", xid=95)
        end = sample("menuButton")
        end["focus"] = "menuButton"
        end["objects"]["menuButton"]["states"] = ["focused"]
        click = dict(action="click", dispatched=True, target="menuButton", reveals="menuPopup", beforeSeq=1)
        self.driver.frames = [dict(state=self.owner), dict(input=click, state=parent),
                              dict(input=dict(action="hover"), state=parent),
                              dict(input=dict(action="press"), state=sub)]
        self.driver.down = parent, "submenuTrigger"
        return parent, sub, end

    def test_escape_may_close_whole_nested_menu_without_recording_outside(self):
        parent, sub, end = self.nested_frames()
        with patch.object(follow.Exercise, "act", side_effect=[sub, end]) as send:
            with self.assertRaisesRegex(Unavailable, "原位释放"):
                self.driver.check_press(sub)
            self.assertEqual([call.args[0] for call in send.call_args_list], ["release", "escape"])

    def test_chain_closure_requires_original_window_and_focused_trigger(self):
        parent, sub, end = self.nested_frames()
        for key in ("focus", "objects", "window", "page", "active"):
            bad = dict(end)
            bad[key] = dict(focus="other", objects=self.owner["objects"], window=parent["window"],
                            page="editor", active=False)[key]
            with self.subTest(key=key), patch.object(follow.Exercise, "act", side_effect=[sub, bad]):
                with self.assertRaises(ValueError):
                    self.driver.check_press(sub)

    def test_unrelated_menu_cannot_supply_earlier_trigger(self):
        for change in (dict(beforeSeq=8), dict(target="other"), dict(dispatched=False), dict(reveals="submenu")):
            parent, sub, end = self.nested_frames()
            self.driver.frames[1]["input"].update(change)
            with self.subTest(change=change), patch.object(follow.Exercise, "act", side_effect=[sub, end]):
                with self.assertRaises(ValueError):
                    self.driver.check_press(sub)

    def test_previous_popup_is_not_a_new_trigger(self):
        original = sample("menuButton", "menuPopup")
        self.assertIsNone(follow.opened(original, self.menu, "menuButton"))
        self.assertIsNone(follow.opened(sample("action"), self.menu, "menuButton"))

    def test_clipped_popup_is_not_a_trigger(self):
        hidden = deepcopy(self.menu)
        hidden["objects"]["menuPopup"]["clip"] = [0, 0, 0, 0]
        self.assertIsNone(follow.opened(self.owner, hidden, "menuButton"))

    def test_action_requires_same_held_target(self):
        with self.assertRaises(ValueError):
            self.driver.act("outside", "infoTrigger")
        self.driver.display.held = False
        with self.assertRaises(ValueError):
            self.driver.act("outside", "menuButton")


class IndependentTargets(unittest.TestCase):
    def setUp(self):
        self.driver = follow.Followup.__new__(follow.Followup)
        self.driver.current = Mock()
        self.driver.act = Mock()

    def test_expand_selects_before_press_and_releases_outside(self):
        ready = sample("expand", page="devices")
        selected = deepcopy(ready)
        selected["objects"]["expand"]["states"] = ["selected"]
        self.driver.current.return_value = ready
        self.driver.act.return_value = selected
        self.driver.display = SimpleNamespace(held=False)

        def send(action, name, **kwargs):
            self.driver.display.held = action in ("press", "outside")
            return selected

        self.driver.act.side_effect = send
        self.driver.pointer("expand", {"selected-hover", "selected-pressed", "release-outside"})
        self.assertEqual([c.args for c in self.driver.act.call_args_list],
                         [(action, "expand") for action in ("click", "hover", "press", "outside", "release")])

    def test_disabled_expand_cannot_be_pressed(self):
        offline = sample("expand", page="devices")
        offline["objects"]["expand"]["states"] = ["disabled"]
        self.driver.current.return_value = offline
        with self.assertRaises(Unavailable):
            self.driver.pointer("expand", {"selected-pressed"})
        self.driver.act.assert_not_called()

    def test_nested_trigger_needs_menu_but_visible_help_does_not(self):
        self.driver.current.return_value = sample("menuButton", "infoTrigger")
        self.driver.reveal("infoTrigger")
        self.driver.act.assert_not_called()
        self.driver.act.return_value = sample("menuPopup", "submenuTrigger", xid=38)
        self.driver.reveal("submenuTrigger")
        self.driver.act.assert_called_once()
        self.assertEqual(self.driver.act.call_args.args, ("click", "menuButton"))
        self.assertEqual(self.driver.act.call_args.kwargs["reveals"], "menuPopup")


class MenuFocus(unittest.TestCase):
    def setUp(self):
        self.driver = follow.Followup.__new__(follow.Followup)
        self.target = dict(object="protocolMenu", states=["focused"])
        self.driver.report = dict(request=dict(batch=dict(targets=[self.target])))
        self.owner = sample("protocol", page="preferences")
        self.menu = sample("protocolMenu", page="preferences", xid=38)
        self.driver.reveal = Mock(return_value=self.owner)
        self.driver.current = Mock(return_value=self.menu)
        self.driver.keyboard = Mock()
        self.driver.act = Mock(side_effect=[self.menu, self.owner])

    def test_focus_only_traverses_after_open_and_before_escape(self):
        events = Mock()
        events.attach_mock(self.driver.keyboard, "keyboard")
        events.attach_mock(self.driver.act, "act")
        self.driver.popup("protocolMenu")
        self.driver.reveal.assert_called_once_with("protocol")
        self.assertEqual([(c[0], c.args) for c in events.mock_calls], [
            ("act", ("click", "protocol")), ("keyboard", ({"protocolMenu": {"focused"}},)),
            ("act", ("escape", "protocolMenu"))])
        self.assertEqual(self.driver.act.call_args_list[0].kwargs["reveals"], "protocolMenu")

    def test_mixed_plan_keeps_click_escape_sequence(self):
        self.target["states"].append("refocus")
        with patch.object(follow.Exercise, "popup") as original:
            self.driver.popup("protocolMenu")
            original.assert_called_once_with("protocolMenu")
        self.driver.keyboard.assert_not_called()

    def test_no_tab_when_menu_never_opens_or_is_inactive(self):
        for result in (self.owner, sample("protocolMenu", active=False)):
            self.driver.act.side_effect = [result]
            with self.assertRaises(Unavailable):
                self.driver.popup("protocolMenu")
        self.driver.keyboard.assert_not_called()

    def test_tab_can_close_menu_without_sending_escape_to_owner(self):
        self.driver.current.return_value = self.owner
        self.driver.popup("protocolMenu")
        self.driver.act.assert_called_once()

    def test_foreign_owner_after_tab_is_error(self):
        self.driver.current.return_value = sample("protocol", page="preferences", xid=999)
        with self.assertRaises(ValueError):
            self.driver.popup("protocolMenu")
        self.driver.act.assert_called_once()

    def test_all_direct_popups_use_registered_trigger_and_tab_in_single_plan(self):
        spec = plan.make(objects=list(follow.POPUPS), states=["focused"], size=1)
        self.assertEqual(len(spec["batches"]), 133)
        self.driver.unsaved = Mock()
        for name, (action, trigger) in follow.POPUPS.items():
            with self.subTest(name=name):
                self.target["object"] = name
                owner = sample(trigger, page="transfers")
                owner["values"] = {"dirty": True}
                opened = sample(name, xid=38, page="preferences" if name == "settingsDialog" else "transfers")
                self.driver.reveal.return_value = owner
                self.driver.current.return_value = opened

                def dispatch(operation, target, **options):
                    if operation == "escape":
                        return owner
                    if name == "drawer":
                        self.assertFalse(options["predicate"](opened))
                    self.assertTrue(options["predicate"](opened))
                    return opened

                self.driver.act.side_effect = dispatch
                with patch.object(follow.time, "monotonic", side_effect=[0., .11, .12]):
                    self.driver.popup(name)
                self.driver.reveal.assert_called_with(trigger)
                self.assertEqual([c.args for c in self.driver.act.call_args_list[-2:]],
                                 [(action, trigger), ("escape", name)])
                self.driver.keyboard.assert_called_with({name: {"focused"}})
        self.driver.unsaved.assert_called_once_with()

    def test_unsaved_needs_confirmed_edit_before_close(self):
        self.target["object"] = "unsaved"
        self.driver.unsaved = Mock()
        self.driver.reveal.return_value = dict(sample("close"), values={"dirty": False})
        with self.assertRaises(Unavailable):
            self.driver.popup("unsaved")
        self.driver.act.assert_not_called()
        self.driver.keyboard.assert_not_called()

    def test_multi_object_and_mixed_dialog_states_use_original_path(self):
        self.target["object"] = "fontDialog"
        targets = self.driver.report["request"]["batch"]["targets"]
        with patch.object(follow.Exercise, "popup") as original:
            targets.append(dict(object="colorDialog", states=["focused"]))
            self.driver.popup("fontDialog")
            targets.pop()
            self.target["states"].append("dismiss")
            self.driver.popup("fontDialog")
            self.assertEqual(original.call_count, 2)
        self.driver.keyboard.assert_not_called()

    def test_same_name_on_another_window_or_page_does_not_receive_escape(self):
        for updated in (sample("protocolMenu", page="preferences", xid=39), sample("protocolMenu", xid=38)):
            self.driver.act.side_effect = [self.menu]
            self.driver.current.return_value = updated
            with self.assertRaises(ValueError):
                self.driver.popup("protocolMenu")
            self.driver.act.assert_called_once()
            self.driver.act.reset_mock()

    def test_child_focus_or_unchanged_dialog_focus_is_not_proof(self):
        for previous, target, status in ((None, "chooserCancel", "unreached"),
                                         ("chooser", "chooser", "no-feedback")):
            opened = dict(sample("chooser", "chooserCancel"), focus=previous)
            after = dict(deepcopy(opened), focus=target)
            after["objects"][target]["states"] = ["focused"]
            frames = [dict(state=opened, xid=23, input=dict(action="click")),
                      dict(state=after, xid=23, input=dict(action="tab", target=target,
                                                           dispatched=True, tabs=[target]))]
            self.assertEqual(evidence.proof(frames, "chooser", "focused"), [])
            self.assertEqual(report.reason(frames, "chooser", "focused"), status)


class DialogTab(unittest.TestCase):
    def setUp(self):
        self.driver = follow.Followup.__new__(follow.Followup)
        self.driver.report = dict(request=dict(batch=dict(targets=[dict(object="fontDialog", states=["focused"])])))
        self.driver.display = Mock()
        self.driver.manifest = dict(layouts={"classic": {}}, pages={"controls": {"objects": {"fontDialog": "popup"}}})
        self.owner = dict(sample("fontButton"), focus="fontButton", seq=1)
        self.owner["objects"]["fontButton"]["states"] = ["focused"]
        self.dialog = dict(sample("fontDialog", xid=38), focus="fontDialog", seq=4, layout="classic",
                           values={"loading": False})
        self.dialog["objects"]["fontDialog"].update(states=["focused"], focusVisible=False)
        self.shown = dict(deepcopy(self.dialog), seq=5)
        self.shown["objects"]["fontDialog"]["focusVisible"] = True
        self.before = dict(state=self.dialog, focusXid=38, xid=38, input=dict(action="click"))
        self.after = dict(state=self.shown, focusXid=38, xid=38, input=dict(action="tab", dispatched=True,
                          beforeSeq=4, target="fontDialog", tabs=["fontDialog"]))

    def traverse(self, result, return_xid=23):
        driver = self.driver
        driver.frames = [self.before]
        driver.reveal = Mock(return_value=self.owner)
        driver.wait = Mock(side_effect=[self.dialog, self.shown])

        def dispatch(action, target, **kwargs):
            if action == "click":
                return self.dialog
            self.assertEqual((action, target, kwargs["timeout"]), ("escape", "fontDialog", 2))
            self.assertFalse(kwargs["predicate"](self.shown))
            self.assertFalse(kwargs["predicate"](dict(self.owner, focus=None)))
            self.assertTrue(kwargs["predicate"](self.owner))
            driver.frames.append(dict(state=result, input=dict(action=action, target=target, dispatched=True),
                                      focusXid=return_xid, xid=result["window"]["xid"]))
            return result

        def capture(event, state):
            driver.frames.append(dict(state=state, input=event, focusXid=38, xid=38))
            return state

        driver.act = Mock(side_effect=dispatch)
        with patch.object(follow.Exercise, "current", side_effect=lambda: driver.frames[-1]["state"]), \
                patch.object(driver, "capture", side_effect=capture):
            driver.popup("fontDialog")

    def test_visible_internal_focus_ends_tabs_without_claiming_proof(self):
        self.traverse(self.owner)
        self.assertIsNone(self.driver.dialog_tab)
        self.assertEqual([c.args for c in self.driver.display.key.call_args_list], [("Tab",), ("Tab",)])
        frames = self.driver.frames
        self.assertEqual([f["input"]["action"] for f in frames], ["click", "tab", "tab", "escape"])
        self.assertEqual(report.reason(frames, "fontDialog", "focused"), "no-feedback")
        for flag in ("focused", "dismiss", "refocus"):
            self.assertEqual(evidence.proof(frames, "fontDialog", flag), [])

    def test_escape_must_close_and_restore_both_focus_signals_and_xid(self):
        for result, xid in ((self.shown, 38), (dict(self.owner, focus=None), 23),
                            (dict(self.owner, objects=sample("fontButton")["objects"]), 23), (self.owner, 38)):
            with self.subTest(xid=xid, focus=result["focus"]), self.assertRaises(ValueError):
                self.traverse(result, xid)
            self.assertIsNone(self.driver.dialog_tab)

    def test_only_real_single_tab_and_visible_focus_change_can_end_traversal(self):
        def detected(before, after):
            return follow.dialog_focus_visible([before, after], "fontDialog", 38, "controls")

        self.assertTrue(detected(self.before, self.after))
        for change in (dict(action="observe"), dict(dispatched=False), dict(beforeSeq=3),
                       dict(tabs=["other", "fontDialog"]), dict(target="other")):
            self.assertFalse(detected(self.before, dict(self.after, input=self.after["input"] | change)))
        self.assertFalse(detected(self.before, dict(self.after, focusXid=23)))
        for change in (dict(seq=4), dict(active=False), dict(page="files"), dict(focus=None),
                       dict(values={"loading": True}), dict(window=sample(xid=90)["window"]),
                       dict(objects=self.shown["objects"] | sample("child")["objects"])):
            self.assertFalse(detected(self.before, dict(self.after, state=self.shown | change)))
        for change in (dict(focusVisible=False), dict(states=["normal"]), dict(rect=[1, 1, 100, 50])):
            updated = deepcopy(self.after)
            updated["state"]["objects"]["fontDialog"].update(change)
            self.assertFalse(detected(self.before, updated))
        self.dialog["objects"]["fontDialog"]["focusVisible"] = True
        self.assertFalse(detected(self.before, self.after))


class Points(unittest.TestCase):
    def test_stay_clear_of_corner_and_action(self):
        for rect in ([6, 6, 133, 33], [6, 39, 133, 33], [0, 0, 145, 60], [0, 0, 101, 78]):
            x, y, w, h = rect
            px, py = follow.exit_point(rect, sample()["window"])
            self.assertTrue(0 <= px < 145 and 0 <= py < 78 and (px == 72 or py == 39))
            self.assertFalse(x <= px < x+w and y <= py < y+h)

    def test_popover_shadow_covers_midpoint_of_top_edge(self):
        # 实测按下菜单项后，旧移出点 (83, 2) 落在弹层的透明投影内。
        window = dict(width=166, height=92)
        self.assertEqual(follow.exit_point([23, 33, 120, 34], window), [83, 30])

    def test_fractional_item_near_window_border(self):
        point = follow.exit_point([0, 0, 166, 60.75], dict(width=166, height=92))
        self.assertEqual(point, [83, 63])

    def test_entire_window_has_no_exit(self):
        with self.assertRaises(Unavailable):
            follow.exit_point([0, 0, 145, 78], sample()["window"])


class Provenance(unittest.TestCase):
    def test_wrong_driver_or_plan_fails_before_launch(self):
        spec = plan.make(framework="qt5", layout="classic", objects=["menuButton"])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root/"plan.json", spec)
            digest = follow.sha256((root/"plan.json").read_bytes()).hexdigest()
            (root/"plan.sha256").write_text(digest)
            for key in ("planSha256", "sha256"):
                write(root/"controller.json", dict(follow.controller(digest), **{key: "0"*64}))
                with self.assertRaises(ValueError):
                    follow.run(root, True, 0)

    def test_cannot_mix_original_batches(self):
        spec = plan.make(framework="qt5", layout="classic", objects=["menuButton"])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root/"plan.json", spec)
            digest = follow.sha256((root/"plan.json").read_bytes()).hexdigest()
            (root/"plan.sha256").write_text(digest)
            (root/"batches").mkdir()
            with self.assertRaises(ValueError):
                follow.run(root, False, 0)
            self.assertFalse((root/"controller.json").exists())


class Rows(unittest.TestCase):
    def test_visible_neighbour_uses_real_hit(self):
        state = sample("row.t10", "row.t11", "row.t12", "row.t13")
        state["objects"]["row.t11"].update(rect=[1, 39, 120, 10], clip=[20, 39, 80, 10], hit=[22, 41])
        state["objects"]["row.t12"].update(rect=[1, 56, 120, 12])
        state["objects"]["row.t13"].update(rect=[1, 36, 120, 3], clip=[0, 0, 0, 0])
        self.assertEqual(follow.adjacent(state, "row.t10"), [22, 41])

    def test_neutral_can_move_to_real_progress_on_the_other_row(self):
        state = sample("row.t10", "row.t11", "progress.t11", "progress.t10")
        state["objects"]["row.t11"].update(rect=[1, 43, 130, 30], clip=[1, 43, 100, 25])
        state["objects"]["progress.t11"].update(rect=[60, 45, 40, 16], hit=[87, 51])
        before = deepcopy(state)
        self.assertEqual(follow.adjacent(state, "row.t10"), [87, 51])
        self.assertEqual(state, before)

    def test_progress_outside_other_row_is_not_a_neutral_target(self):
        for box in ([4, 5, 100, 5], [115, 44, 12, 9], [0, 0, 0, 0]):
            state = sample("row.t10", "row.t11", "progress.t11")
            state["objects"]["row.t11"].update(rect=[1, 43, 130, 30], clip=[1, 43, 100, 25], hit=[35, 50])
            state["objects"]["progress.t11"].update(rect=box)
            with self.subTest(box=box):
                self.assertEqual(follow.adjacent(state, "row.t10"), [35, 50])

    def test_overlapping_target_requires_exit(self):
        state = sample("row.t01", "row.t02")
        self.assertEqual(follow.adjacent(state, "row.t01"), [72, 41])

    def test_target_not_reached_after_tab(self):
        driver = follow.Followup.__new__(follow.Followup)
        with patch.object(follow.Followup, "reveal", return_value=sample("row.t06")) as locate, \
                patch.object(follow.Exercise, "pointer") as send:
            with self.assertRaises(Unavailable):
                driver.pointer("row.t31", {"pressed"})
        locate.assert_called_once_with("row.t31")
        send.assert_not_called()


class ArrowRows(unittest.TestCase):
    def setUp(self):
        self.window = sample("row.t01", "row.t02", "list", page="transfers")
        self.window["focus"] = "list"
        self.window["objects"]["row.t02"]["states"] = ["focused"]

    def test_only_explicit_keyboard_batches_use_arrows(self):
        row = dict(object="row.t02", states=["pointer", "focused"])
        self.assertTrue(follow.arrow_plan([row]))
        for other in (dict(row, object="list"), dict(row, object="row.t02x"),
                      dict(row, states=["hover", "focused"]), dict(row, states=["pointer"])):
            self.assertFalse(follow.arrow_plan([row, other]))
        self.assertFalse(follow.arrow_plan([]))

    def test_container_still_requires_one_real_row(self):
        self.assertTrue(follow.focused_row(self.window, "row.t02"))
        self.assertFalse(follow.focused_row(self.window, "row.t01"))
        self.window["objects"]["row.t01"]["states"] = ["focused"]
        self.assertFalse(follow.focused_row(self.window, "row.t02"))

    def test_focus_alone_does_not_authorize_hidden_or_disabled_row(self):
        self.window["focus"] = "row.t02"
        self.assertTrue(follow.focused_row(self.window, "row.t02"))
        self.window["objects"]["row.t02"]["clip"] = [0, 0, 0, 0]
        self.assertFalse(follow.focused_row(self.window, "row.t02"))
        self.window["objects"]["row.t02"] = dict(rect=[0, 0, 112, 23], states=["focused", "disabled"])
        self.assertFalse(follow.focused_row(self.window, "row.t02"))

    def test_foreign_focus_and_inactive_window(self):
        self.window["focus"] = "search"
        self.assertFalse(follow.focused_row(self.window, "row.t02"))
        self.window.update(focus="row.t02", active=False)
        self.assertFalse(follow.focused_row(self.window, "row.t02"))

    def test_start_inside_list_but_not_over_next_target(self):
        self.window["objects"]["row.t02"]["rect"] = [6, 39, 133, 33]
        px, py = follow.inside_list(self.window, "row.t01")
        self.assertTrue(6 <= px < 139 and 39 <= py < 72)
        self.window["objects"]["row.t02"]["clip"] = [0, 0, 0, 0]
        with self.assertRaises(follow.Unavailable):
            follow.inside_list(self.window, "row.t01")


class Wheel(unittest.TestCase):
    def test_direction_ticks_and_clipped_recycled_rows(self):
        state = sample("row.t05", "row.t06", "row.t48")
        state["objects"]["row.t48"]["clip"] = [0, 0, 0, 0]
        for name, ticks in (("row.t01", -2), ("row.t04", -1), ("progress.t05", 0),
                            ("row.t07", 1), ("progress.t14", 2), ("row.t48", 4)):
            self.assertEqual(follow.wheel_steps(state, name), ticks)

    def test_no_visible_row_no_invented_coordinate(self):
        with self.assertRaises(follow.Unavailable):
            follow.wheel_steps(sample("list"), "row.t01")

    def test_stops_only_after_both_geometry_and_offset_settle(self):
        state = sample("row.t01")
        state.update(values=dict(scrollRaw=3.1, scroll=3))
        with patch.object(follow.time, "monotonic", side_effect=[0, .2, .4, .6, .68, .75]):
            stable = follow.stopped()
            self.assertFalse(stable(state))
            state["values"]["scrollRaw"] = 3.2
            self.assertFalse(stable(state))
            state["objects"]["row.t01"]["rect"][1] += 1
            self.assertFalse(stable(state))
            state["values"]["scrollMoving"] = True
            self.assertFalse(stable(state))
            state["values"]["scrollMoving"] = False
            self.assertFalse(stable(state))
            self.assertTrue(stable(state))


class TransferAction(unittest.TestCase):
    def setUp(self):
        self.driver = follow.Followup.__new__(follow.Followup)
        self.before = sample("row.t01", "pause", "resume", "undo", page="transfers")
        self.before.update(values=dict(selected=[]))
        for name in ("pause", "resume", "undo"):
            self.before["objects"][name]["states"] = ["disabled"]
        self.selected = deepcopy(self.before)
        self.selected["values"]["selected"] = ["t01"]
        self.selected["objects"]["pause"]["states"] = ["normal"]

    def test_transfer_keys_reveals_before_tab_and_leaves_hover(self):
        state = deepcopy(self.selected)
        state["objects"]["pause"]["states"] = ["hover"]
        with patch.object(self.driver, "ready"), patch.object(self.driver, "reveal", return_value=state), \
                patch.object(self.driver, "act") as act, patch.object(self.driver, "keyboard") as tab:
            self.driver.transfer_keys("pause", {"focused", "pointer"})
            self.assertEqual(act.call_args.args, ("neutral", "pause"))
            tab.assert_called_once_with({"pause": {"focused", "pointer"}})

    def test_disabled_transfer_is_never_sent_tab(self):
        self.driver.report = dict(issues={})
        with patch.object(self.driver, "ready"), patch.object(self.driver, "reveal", return_value=self.before), \
                patch.object(self.driver, "keyboard") as tab:
            self.driver.transfer_keys("resume", {"focused"})
            tab.assert_not_called()
            self.assertIn("resume", self.driver.report["issues"])

    def test_focus_plan_does_not_replace_other_buttons_or_mixed_states(self):
        self.driver.report = {}
        self.driver.output = Path("/unused/plan/batches/0000")
        with patch.object(follow, "read_json", return_value={}), patch.object(self.driver, "transfer_keys") as special, \
                patch.object(follow.Exercise, "run_batch") as normal:
            for name in ("pause", "resume", "undo"):
                self.driver.run_batch([dict(object=name, states=["pointer"])])
                special.assert_called_with(name, {"pointer"})
            self.driver.run_batch([dict(object="resume", states=["focused", "hover"])])
            self.driver.run_batch([dict(object="action", states=["focused"])])
            self.driver.run_batch([dict(object=key, states=["pointer"]) for key in ("pause", "resume")])
            self.assertEqual(special.call_count, 3)
            self.assertEqual(normal.call_count, 3)

    def test_disabled_resume_uses_real_prior_actions(self):
        paused = deepcopy(self.selected)
        paused["values"]["transferStatus"] = "paused"
        paused["objects"]["resume"]["states"] = ["normal"]
        with patch.object(self.driver, "current", return_value=self.before), \
                patch.object(self.driver, "act", side_effect=[self.selected, paused]) as send:
            self.assertEqual(self.driver.reveal("resume"), paused)
            self.assertGreaterEqual(send.call_args.kwargs["minimum"], .35)
            self.assertEqual([call.args for call in send.call_args_list], [("click", "row.t01"), ("click", "pause")])

    def test_disabled_undo_requires_real_menu(self):
        moved = deepcopy(self.selected)
        moved["values"]["category"] = "work"
        moved["objects"]["undo"]["states"] = ["normal"]
        with patch.object(self.driver, "reveal", side_effect=[self.selected, sample("moveWork")]), \
                patch.object(self.driver, "act", return_value=moved) as send:
            self.assertEqual(self.driver.transfer_action("undo"), moved)
            self.assertEqual(send.call_args.args, ("click", "moveWork"))

    def test_other_selection_and_failed_pause_stop(self):
        other = deepcopy(self.selected)
        other["values"]["selected"] = ["t02"]
        with patch.object(self.driver, "current", return_value=self.before), \
                patch.object(self.driver, "act", side_effect=[other, self.selected, self.selected]):
            with self.assertRaises(follow.Unavailable):
                self.driver.reveal("pause")
            with self.assertRaises(follow.Unavailable):
                self.driver.reveal("resume")

    def test_button_enabled_without_change_is_insufficient(self):
        wrong = deepcopy(self.selected)
        wrong["objects"]["resume"]["states"] = ["normal"]
        with patch.object(self.driver, "current", return_value=self.selected), \
                patch.object(self.driver, "act", return_value=wrong):
            with self.assertRaises(follow.Unavailable):
                self.driver.reveal("resume")


class FilterReadiness(unittest.TestCase):
    def test_delayed_scroll_cannot_end_at_previous_position(self):
        state = sample("row.t01")
        state["values"] = dict(scroll=0)
        stable = follow.stopped(follow.scroll_position(state))
        with patch.object(follow.time, "monotonic", side_effect=[0, .3, .6, .8]):
            self.assertFalse(stable(state))
            self.assertFalse(stable(state))
            state["values"]["scroll"] = 10
            self.assertFalse(stable(state))
            self.assertTrue(stable(state))

    def test_cleared_filter_without_rows_is_not_ready(self):
        state = sample("list")
        state["values"] = dict(scroll=0, filter="")
        clear = follow.search_ready(lambda s: True, True)
        with patch.object(follow.time, "monotonic", side_effect=[0, .3, .6, .8, 1.1]):
            self.assertFalse(clear(state))
            self.assertFalse(clear(state))
            state["objects"]["row.t01"] = dict(rect=[0, 0, 135, 26], states=[])
            self.assertFalse(clear(state))
            self.assertTrue(clear(state))
            state["values"]["filter"] = "z"
            self.assertFalse(clear(state))

    def test_nonempty_query_keeps_its_own_expected_state(self):
        state = sample("emptyResult")
        state["values"] = dict(scroll=0, filter="zz")
        entered = follow.search_ready(lambda s: s["values"]["filter"] == "zzz", False)
        with patch.object(follow.time, "monotonic", side_effect=[0, .2, .4]):
            self.assertFalse(entered(state))
            self.assertFalse(entered(state))
            state["values"]["filter"] = "zzz"
            self.assertTrue(entered(state))
