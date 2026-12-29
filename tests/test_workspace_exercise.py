# SPDX-License-Identifier: GPL-3.0-or-later
"""测试记录只用于核对判断边界，不计入实窗采集。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.visual.workspace.exercise import evidence, plan, report
from tools.visual.workspace.exercise.capture import outside, Unavailable
from tools.visual.workspace.replay.session import write


def frame(action="ready", states=("normal",), *, target="action", held=False, point=(40, 40), focus=None,
          active=True, xid=3, **extra):
    state = dict(page="controls", active=active, focus=focus, window=dict(width=100, height=100, scale=1),
                 objects=dict(action=dict(rect=[20, 20, 40, 40], states=list(states))), values=dict(activations=0))
    return dict(input=dict(action=action, target=target, pointPx=list(point), **extra), state=state, held=held,
                originPx=[0, 0], xid=xid, focusXid=xid if active else 19)


class Plan(unittest.TestCase):
    def test_seven_implementations_both_layouts_and_six_pages(self):
        full = plan.make()
        catalog = plan.check(full)
        manifest = plan.load_manifest()
        count = sum(len(data["objects"]) for data in manifest["pages"].values())
        self.assertEqual(len(catalog), len(manifest["frameworks"]) * sum(
            count + len(objects) for objects in manifest["layouts"].values()))
        self.assertEqual(len({(b["framework"], b["layout"], b["page"]) for b in full["batches"]}), 84)
        self.assertTrue(all(0 < len(b["targets"]) <= 8 for b in full["batches"]))

    def test_missing_from_matrix_does_not_transfer_evidence(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            row = dict(framework="gtk3", layout="classic", page="controls", object="action",
                       evidence={"normal": "old.png"}, missing=["hover", "pressed"], check="按钮")
            write(root/"missing.json", [row])
            spec = plan.make(missing=root/"missing.json", objects=["act*"], states=["pressed"])
            summary = report.summarize(root, spec, None)
            self.assertEqual(summary["counts"], {"not-run": 1})
            result, = plan.read_json(root/"coverage.json")
            self.assertEqual(result["evidence"], {})
            self.assertEqual(result["missing"], ["pressed"])
            for bad in ([row, row], [dict(row, missing=["selection"])], [dict(row, object="unregistered")]):
                write(root/"bad.json", bad)
                with self.assertRaises(ValueError):
                    plan.make(missing=root/"bad.json")

    def test_no_duplicate_or_inapplicable_target(self):
        spec = plan.make(framework="qt5", layout="modern", page="transfers", objects=["row.t0?"])
        self.assertEqual(len(spec["batches"]), 2)
        spec["batches"].append(spec["batches"][0])
        with self.assertRaises(ValueError):
            plan.check(spec)
        with self.assertRaises(ValueError):
            plan.make(objects=["disabled"], states=["pressed"])


class Sequences(unittest.TestCase):
    def test_selected_hover_and_press_require_live_overlay(self):
        frames = [frame(states=["selected"]), frame("hover", ["hover", "selected"]),
                  frame("press", ["selected", "pressed"], held=True)]
        self.assertTrue(evidence.proof(frames, "action", "selected-hover"))
        self.assertTrue(evidence.proof(frames, "action", "selected-pressed"))
        frames[2]["held"] = False
        self.assertFalse(evidence.proof(frames, "action", "selected-pressed"))
        frames[1]["input"]["pointPx"] = [85, 95]
        self.assertFalse(evidence.proof(frames, "action", "hover"))
        self.assertFalse(evidence.proof(frames[:1], "action", "hover"))

    def test_release_outside_requires_held_motion_without_activation(self):
        frames = [frame(), frame("press", ["pressed"], held=True),
                  frame("outside", held=True, point=(90, 95)), frame("release", point=(90, 95))]
        self.assertEqual(evidence.proof(frames, "action", "release-outside"), [0, 1, 2, 3])
        for change in ("inside", "lost", "activated", "other"):
            case = deepcopy(frames)
            if change == "inside":
                case[2]["input"]["pointPx"] = case[3]["input"]["pointPx"] = [42, 42]
            elif change == "lost":
                case[2]["held"] = False
            elif change == "activated":
                case[3]["state"]["values"]["activations"] = 1
            else:
                case[1]["input"]["target"] = "other"
            self.assertFalse(evidence.proof(case, "action", "release-outside"))

    def test_plain_hover_does_not_count_as_an_attempt_after_selection_or_focus(self):
        frames = [frame(), frame("hover", ["hover"])]
        for flag in ("pointer", "selected-hover"):
            self.assertEqual(report.reason(frames, "action", flag), "not-run")
        frames[0] = frame("tab", ["selected", "focused"], focus="action")
        for flag in ("pointer", "selected-hover"):
            self.assertEqual(report.reason(frames, "action", flag), "no-feedback")

    def test_keyboard_and_pointer_cannot_use_click_focus(self):
        frames = [frame(), frame("tab", ["focused"], focus="action", tabs=["action"]),
                  frame("hover", ["hover", "focused"], focus="action")]
        for flag in ("focused", "pointer"):
            self.assertTrue(evidence.proof(frames, "action", flag))
            case = deepcopy(frames)
            case[1]["input"]["action"] = "click"
            self.assertFalse(evidence.proof(case, "action", flag))

    def test_popup_requires_return_to_opening_window(self):
        frames = [frame(), frame("click", reveals="menuPopup", xid=5), frame("escape", target="menuPopup", focus="action")]
        frames[1]["state"]["objects"]["menuPopup"] = dict(rect=[0, 0, 80, 80], states=["normal"])
        for flag in ("dismiss", "refocus"):
            self.assertTrue(evidence.proof(frames, "menuPopup", flag))
        frames[2]["state"]["focus"] = None
        self.assertFalse(evidence.proof(frames, "menuPopup", "refocus"))
        frames[2]["xid"] = 4
        self.assertFalse(evidence.proof(frames, "menuPopup", "dismiss"))

    def test_inactive_requires_window_and_control_response(self):
        frames = [frame(), frame("deactivate", ["inactive"], active=False)]
        self.assertTrue(evidence.proof(frames, "action", "inactive"))
        frames[-1]["focusXid"] = 3
        self.assertFalse(evidence.proof(frames, "action", "inactive"))
        frames[-1] = frame("deactivate", active=False)
        self.assertFalse(evidence.proof(frames, "action", "inactive"))

    def test_clipped_and_missing_are_different_from_no_feedback(self):
        frames = [frame(), frame("hover")]
        self.assertEqual(report.reason(frames, "action", "hover"), "no-feedback")
        self.assertEqual(report.reason(frames, "action", "pressed"), "not-run")
        self.assertEqual(report.reason(frames, "absent", "hover"), "invisible")
        for item in frames:
            item["state"]["objects"]["action"]["clip"] = [90, 90, 5, 5]
        self.assertEqual(report.reason(frames, "action", "hover"), "clipped")
        with self.assertRaises(Unavailable):
            outside([0, 0, 100, 100], frames[0]["state"]["window"])


class Audit(unittest.TestCase):
    """构造最小记录，只验证离线拒绝条件，不运行七端或写真实基线。"""

    def setUp(self):
        from hashlib import sha256
        import cairo
        from themebridge import core
        from themebridge.engines import REGISTRY
        from tools.visual.workspace.replay.session import ROOT, WORKSPACE

        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.folder = self.root/"batches/0000"
        self.folder.mkdir(parents=True)
        self.spec = plan.make(framework="qt6", layout="modern", page="controls", objects=["action"],
                              states=["hover"])
        self.stamp = dict(builds=dict(qt6=dict(bundle="sample")), commit="sample", core="sample", workspace="sample")
        self.request = report.batch_request(self.spec["batches"][0], self.spec, self.stamp)
        write(self.folder/"request.json", self.request)
        (self.folder/"data.json").write_bytes((WORKSPACE/"spec/data.json").read_bytes())
        theme = core.theme_name("blue", False, "soft")
        mapped = {file.resolve() for file in REGISTRY["qt6"].paths(ROOT/"build/bundle", theme) if file.suffix == ".so"}
        opts = self.request["options"]
        frames = [frame(), frame("hover", ["hover"])]
        for i, item in enumerate(frames):
            state = item["state"]
            state.update(version=1, status="ready", layout="modern", framework="qt6", seq=i+1, pid=9,
                         load=dict(style="themebridgeqt", styleId="soft", requestedTheme="soft",
                                   fallbackReason="", drawingFallbackReason=""))
            state["window"].update(xid=3, title="校验专用")
            item["input"].update(startedNs=10*i, completedNs=10*i+1, dispatched=True, beforeSeq=i, originPx=[0, 0])
            item.update(load=evidence.verify_load(opts, theme, state, mapped), sizePx=[100, 100], requestNs=10*i+2,
                        pointerPx=[40, 40])
            png = cairo.ImageSurface(cairo.FORMAT_RGB24, 100, 100)
            ctx = cairo.Context(png)
            ctx.set_source_rgb(.1, .3, .6)
            ctx.rectangle(20, 20, 25+i, 25)
            ctx.fill()
            tmp = self.folder/"sample.png"
            png.write_to_png(str(tmp))
            digest = sha256(tmp.read_bytes()).hexdigest()
            item.update(screenshot=digest+".png", sha256=digest)
            tmp.rename(self.folder/item["screenshot"])
        self.result = dict(run="sample", request=self.request, build=self.request["build"], pid=9, topLevelMoves=[],
                           options=opts, environment=dict(theme=theme), complete=True, frames=frames, issues={})

    def audit(self, result):
        write(self.folder/"result.json", result)
        return evidence.audit(self.folder, self.request, self.request["build"])

    def test_retry_reaudits_original_files_and_preserves_the_old_summary(self):
        from hashlib import sha256
        from tools.visual.workspace.exercise.__main__ import retry_plan

        write(self.root/"plan.json", self.spec)
        (self.root/"plan.sha256").write_text(sha256((self.root/"plan.json").read_bytes()).hexdigest())
        write(self.root/"build.json", self.stamp)
        write(self.root/"summary.json", {"unchanged": True})
        write(self.root/"coverage.json", [])
        self.audit(self.result)
        with self.assertRaisesRegex(ValueError, "没有符合条件"):
            retry_plan(self.root)
        (self.folder/self.result["frames"][0]["screenshot"]).unlink()
        retry = retry_plan(self.root, errors_only=True, size=1)
        plan.check(retry)
        self.assertEqual(retry["retryOf"]["audited"], 0)
        self.assertEqual(retry["batches"][0]["targets"][0]["states"], ["hover"])
        self.assertEqual(plan.read_json(self.root/"summary.json"), {"unchanged": True})
        self.assertEqual(plan.read_json(self.root/"coverage.json"), [])
        (self.root/"plan.sha256").write_text("altered")
        with self.assertRaisesRegex(ValueError, "计划已变更"):
            retry_plan(self.root)

    def test_double_click_requires_button_readback_and_order(self):
        item = self.result["frames"][1]
        event = item["input"]
        event.update(action="double-click", completedNs=15,
                     buttons=[dict(atNs=11+i, held=not i%2, pointerPx=[40, 40]) for i in range(4)])
        item["requestNs"] = 16
        self.audit(self.result)
        for field, value in (("held", False), ("atNs", 7), ("pointerPx", [50, 50])):
            wrong = deepcopy(self.result)
            wrong["frames"][1]["input"]["buttons"][2][field] = value
            with self.assertRaisesRegex(ValueError, "双击"):
                self.audit(wrong)

    def test_missing_changed_and_unreadable_images(self):
        self.audit(self.result)
        first = self.result["frames"][0]
        file = self.folder/first["screenshot"]
        file.write_bytes(b"invalid")
        with self.assertRaisesRegex(ValueError, "被替换"):
            self.audit(self.result)
        file.unlink()
        with self.assertRaises(FileNotFoundError):
            self.audit(self.result)
        summary = report.summarize(self.root, self.spec, self.stamp)
        self.assertEqual(summary["counts"], {"error": 1})
        self.assertEqual(summary["audited"], 0)

    def test_reject_input_origin_sequence_loading_and_build_mismatch(self):
        self.audit(self.result)
        for field in ("originPx", "pointPx", "dispatched", "beforeSeq", "xid", "styleId", "commit", "held"):
            with self.subTest(field=field):
                result = deepcopy(self.result)
                f = result["frames"][1]
                if field in ("originPx", "pointPx"):
                    f["input"][field][0] += 4
                elif field in ("dispatched", "beforeSeq"):
                    f["input"][field] = 0
                elif field == "commit":
                    result["request"]["identity"][field] = "alternate"
                elif field == "styleId":
                    f["state"]["load"][field] = "standard"
                else:
                    f[field] = 7
                with self.assertRaises(ValueError):
                    self.audit(result)

    def test_missing_action_and_foreign_run_are_not_observations(self):
        result = deepcopy(self.result)
        result["frames"][1]["input"].update(action="observe", dispatched=False)
        self.audit(result)
        summary = report.summarize(self.root, self.spec, self.stamp)
        self.assertEqual(summary["counts"], {"not-run": 1})
        summary = report.summarize(self.root, self.spec, dict(self.stamp, workspace="changed"))
        self.assertEqual(summary["counts"], {"error": 1})


class Dynamic(unittest.TestCase):
    def test_intentional_error_requires_trigger_and_business_value(self):
        frames = [frame(), frame("click", target="load"), frame("wait")]
        frames[2]["state"]["objects"]["failure"] = dict(rect=[0, 0, 60, 40], states=["normal"])
        self.assertFalse(evidence.proof(frames, "failure", "normal"))
        frames[2]["state"]["values"]["error"] = "failed"
        self.assertEqual(evidence.proof(frames, "failure", "normal"), [0, 1, 2])
        frames[1]["input"]["target"] = "action"
        self.assertFalse(evidence.proof(frames, "failure", "normal"))

    def test_scroll_uses_observed_rows_and_stops_when_offset_stops(self):
        from unittest.mock import Mock
        from tools.visual.workspace.exercise.actions import Exercise

        runner = Exercise.__new__(Exercise)
        state = frame()["state"]
        state["values"]["scroll"] = 0
        obj = state["objects"].pop("action")
        state["objects"].update({"list": obj, "row.t01": obj})
        runner.current = Mock(return_value=state)
        runner.act = Mock(return_value=state)
        self.assertFalse(evidence.visible(runner.reveal("row.t48"), "row.t48"))
        runner.act.assert_called_once()
        self.assertGreater(runner.act.call_args.kwargs["ticks"], 0)
        state["objects"]["row.t48"] = state["objects"].pop("row.t01")
        self.assertFalse(evidence.visible(runner.reveal("row.t01"), "row.t01"))
        self.assertLess(runner.act.call_args.kwargs["ticks"], 0)

    def test_stopping_on_tab_cycle_keeps_final_focus(self):
        from unittest.mock import Mock
        from tools.visual.workspace.exercise.capture import Recorder

        runner = Recorder.__new__(Recorder)
        runner.manifest = plan.load_manifest()
        initial = dict(layout="modern", page="controls", active=True, window=dict(xid=8), focus=None, seq=1)
        runner.frames = [dict(state=initial)]
        runner.current = Mock(return_value=initial)
        runner.display = Mock()
        visits = ["linkedLeft", "action"] * 3
        runner.wait = Mock(side_effect=[dict(initial, focus=k, seq=i) for i, k in enumerate(visits, 2)])
        runner.capture = Mock()
        runner.keyboard({"readonly": {"focused"}})
        event, state = runner.capture.call_args.args
        self.assertEqual(event["tabs"], visits)
        self.assertEqual(event["target"], state["focus"])
        self.assertEqual(state["focus"], visits[-1])
        self.assertEqual(state["seq"], 7)


class Routes(unittest.TestCase):
    def test_breadcrumb_waits_for_home_and_fresh_target(self):
        from unittest.mock import Mock
        from tools.visual.workspace.exercise.actions import Exercise

        runner = Exercise.__new__(Exercise)
        old = dict(frame()["state"], framework="quick", values=dict(folder="photos"))
        empty = dict(old, values=dict(folder="home"))
        home = dict(empty, objects={"file.private": old["objects"]["action"]})
        runner.act = Mock(side_effect=[home, dict(home, values=dict(folder="home", error="denied"))])
        runner.reveal_file("denied", old)
        first, second = runner.act.call_args_list
        self.assertEqual(first.args, ("click", "breadcrumb"))
        self.assertFalse(first.kwargs["predicate"](old))
        self.assertFalse(first.kwargs["predicate"](empty))
        self.assertTrue(first.kwargs["predicate"](home))
        self.assertEqual(second.args, ("double-click", "file.private"))

    def test_directory_change_needs_real_double_click_and_right_folder(self):
        frames = [frame(), frame("double-click", target="file.photos"), frame("neutral", target="file.lake")]
        for i, item in enumerate(frames):
            s = item["state"]
            s["page"] = "files"
            s["values"] = dict(directory="photos" if i else "home")
            s["objects"]["file.lake" if i else "file.photos"] = s["objects"].pop("action")
        frames[1]["state"]["objects"]["file.lake"]["states"] = ["hover"]
        self.assertEqual(evidence.proof(frames, "file.lake", "normal"), [0, 1, 2])
        frames[1]["input"]["action"] = "click"
        self.assertFalse(evidence.proof(frames, "file.lake", "normal"))
        frames[1]["input"]["action"] = "double-click"
        frames[2]["state"]["values"]["directory"] = "home"
        self.assertFalse(evidence.proof(frames, "file.lake", "normal"))

    def test_return_only_retries_same_focused_row_after_failed_double_click(self):
        frames = [frame(), frame("double-click", target="file.photos", focus="file.photos"),
                  frame("key", target="file.photos", key="Return")]
        for i, item in enumerate(frames):
            s = item["state"]
            s["page"] = "files"
            s["values"] = dict(folder="photos" if i == 2 else "home")
            s["objects"]["file.lake" if i == 2 else "file.photos"] = s["objects"].pop("action")
        self.assertEqual(evidence.proof(frames, "file.lake", "normal"), [0, 1, 2])
        frames[1]["state"]["focus"] = "file.notes"
        self.assertFalse(evidence.proof(frames, "file.lake", "normal"))
        frames[1]["state"]["focus"] = "file.photos"
        frames[1]["input"]["action"] = "click"
        self.assertFalse(evidence.proof(frames, "file.lake", "normal"))

    def test_denied_needs_permission_error_without_entering_locked_folder(self):
        frames = [frame(), frame("double-click", target="file.private")]
        for i, item in enumerate(frames):
            s = item["state"]
            s["page"] = "files"
            s["values"] = dict(folder="home", error="denied" if i else "")
            s["objects"]["denied" if i else "file.private"] = s["objects"].pop("action")
        self.assertEqual(evidence.proof(frames, "denied", "normal"), [0, 1])
        for key, value in (("action", "click"), ("target", "file.photos")):
            bad = deepcopy(frames)
            bad[1]["input"][key] = value
            self.assertFalse(evidence.proof(bad, "denied", "normal"))
        for key, value in (("folder", "private"), ("error", "")):
            bad = deepcopy(frames)
            bad[1]["state"]["values"][key] = value
            self.assertFalse(evidence.proof(bad, "denied", "normal"))

    def test_tip_needs_correct_source_and_return_to_owner(self):
        for framework in ("gtk3", "gtk4", "libadwaita", "qt5", "qt6", "quick", "kirigami"):
            source = {"gtk3": "menuButton", "gtk4": "infoTrigger", "libadwaita": "infoTrigger"}.get(framework, "action")
            frames = [frame(), frame("hover", target=source, reveals="tooltip", xid=4),
                      frame("leave-tooltip", owner=3, target="readonly")]
            for i, item in enumerate(frames):
                s = item["state"]
                s["framework"] = framework
                widget = s["objects"].pop("action")
                s["objects"] = {"tooltip": widget} if i == 1 else {source: widget, "readonly": widget}
            self.assertEqual(evidence.proof(frames, "tooltip", "normal"), [0, 1, 2])
            self.assertFalse(evidence.proof(frames[:-1], "tooltip", "normal"))
            same = deepcopy(frames)
            same[1]["xid"] = same[0]["xid"]
            self.assertEqual(bool(evidence.proof(same, "tooltip", "normal")), framework in ("quick", "kirigami"))
            for i, key, value in ((1, "target", "disabled"), (2, "owner", 4), (2, "action", "click")):
                bad = deepcopy(frames)
                bad[i]["input"][key] = value
                self.assertFalse(evidence.proof(bad, "tooltip", "normal"))
            frames[2]["state"]["values"]["activations"] += 1
            self.assertFalse(evidence.proof(frames, "tooltip", "normal"))

    def test_unconfirmed_source_absent_target_and_real_attempt_differ(self):
        frames = [frame()]
        frames[0]["state"]["framework"] = "gtk4"
        self.assertEqual(report.reason(frames, "tooltip", "normal"), "unconfirmed")
        frames[0]["state"]["objects"]["infoTrigger"] = frames[0]["state"]["objects"]["action"]
        self.assertEqual(report.reason(frames, "tooltip", "normal"), "invisible")
        frames.append(frame("hover", target="infoTrigger", dispatched=True, reveals="tooltip"))
        self.assertEqual(report.reason(frames, "tooltip", "normal"), "no-feedback")


class StateRecovery(unittest.TestCase):
    """限定被动帧、按键路径和搜索后的恢复条件。"""

    def drag(self):
        items = [frame(), frame("press", held=True), frame("observe", held=True),
                 frame("drag", held=True, point=(48, 40)), frame("observe", held=True, point=(48, 40)),
                 frame("release", point=(48, 40))]
        for index, item in enumerate(items):
            item["pointerPx"] = item["input"]["pointPx"]
            item["input"].update(target="volume", dispatched=item["input"]["action"] != "observe")
            item["state"]["objects"]["volume"] = item["state"]["objects"].pop("action")
            item["state"]["values"]["draftVolume"] = [60, 49, 49, 56, 56, 56][index]
        return items

    def test_drag_accepts_passive_frames_and_requires_release(self):
        frames = self.drag()
        self.assertEqual(evidence.proof(frames, "volume", "drag"), list(range(6)))
        self.assertFalse(evidence.proof(frames[:-1], "volume", "drag"))
        self.assertEqual(evidence.proof([frames[i] for i in (0, 1, 3, 5)], "volume", "drag"), list(range(4)))

    def test_drag_rejects_intervening_input_motion_and_wrong_release(self):
        for change in ("window", "page", "target", "release", "unheld", "moved", "other-input", "dispatched",
                       "no-change", "click-only", "invisible", "inactive"):
            with self.subTest(change=change):
                frames = self.drag()
                if change == "window":
                    frames[2]["xid"] += 1
                elif change == "page":
                    frames[2]["state"]["page"] = "files"
                elif change == "target":
                    frames[1]["input"]["target"] = "connections"
                elif change == "release":
                    frames[5]["input"]["target"] = "connections"
                elif change == "unheld":
                    frames[2]["held"] = False
                elif change == "moved":
                    frames[2]["pointerPx"] = [12, 25]
                elif change == "other-input":
                    frames[4]["input"]["action"] = "wait"
                elif change == "dispatched":
                    frames[2]["input"]["dispatched"] = True
                elif change == "no-change":
                    frames[2]["state"]["values"]["draftVolume"] = 56
                elif change == "click-only":
                    frames[3]["state"]["values"]["draftVolume"] = 49
                elif change == "invisible":
                    frames[2]["state"]["objects"].clear()
                else:
                    frames[2]["state"]["active"] = False
                self.assertFalse(evidence.proof(frames, "volume", "drag"))

    def test_tab_paths_are_not_focused_frames(self):
        for tabs, expected in ((["other"], "unreached"), (["action", "other"], "transit"),
                               (["action"], "no-feedback")):
            frames = [frame(), frame("tab", focus=tabs[-1], target=tabs[-1], tabs=tabs, dispatched=True)]
            self.assertFalse(evidence.proof(frames, "action", "focused"))
            self.assertEqual(report.reason(frames, "action", "focused"), expected)
            self.assertEqual(report.tab_review(frames, "action")["tabFrames"], [1])
        self.assertEqual(report.reason([frame()], "action", "focused"), "not-run")

    def test_keyboard_traverses_same_sidebar_more_than_four_times(self):
        from unittest.mock import Mock
        from tools.visual.workspace.exercise.capture import Recorder

        recorder = Recorder.__new__(Recorder)
        recorder.manifest = plan.load_manifest()
        state = dict(layout="classic", page="files", active=True, window=dict(xid=9), focus="collapse", seq=1)
        recorder.frames = [dict(state=state)]
        recorder.current = Mock(return_value=state)
        recorder.display = Mock()
        visits = ["sidebar"] * 6 + ["choose"]
        recorder.wait = Mock(side_effect=[dict(state, focus=k, seq=i) for i, k in enumerate(visits, 2)])
        recorder.capture = Mock(side_effect=lambda event, current: current)
        recorder.keyboard({"choose": {"focused"}})
        event, result = recorder.capture.call_args.args
        self.assertEqual(event["tabs"], visits)
        self.assertEqual(result["focus"], "choose")

    def test_restore_search_requires_cleared_query_and_returned_list(self):
        from unittest.mock import Mock
        from tools.visual.workspace.exercise.actions import Exercise

        runner = Exercise.__new__(Exercise)
        state = frame(focus="search")["state"]
        state["values"]["filter"] = "s"
        clear = dict(state, values=dict(filter=""))
        restored = dict(clear, objects={"list": state["objects"]["action"]})
        runner.current = Mock(return_value=state)
        runner.act = Mock(side_effect=[state, restored])
        runner.clear_filter()
        first, second = runner.act.call_args_list
        self.assertEqual(first.args, ("select-all", "search"))
        self.assertEqual(second.kwargs["key"], "BackSpace")
        self.assertFalse(second.kwargs["predicate"](clear))
        self.assertTrue(second.kwargs["predicate"](restored))
        runner.act = Mock(return_value=state)
        with self.assertRaisesRegex(RuntimeError, "任务列表"):
            runner.clear_filter()

    def test_chooser_child_waits_for_actual_dialog(self):
        from unittest.mock import Mock
        from tools.visual.workspace.exercise.actions import Exercise

        runner = Exercise.__new__(Exercise)
        state = frame()["state"]
        child = dict(state, objects={"chooserCancel": state["objects"]["action"]})
        runner.current = Mock(return_value=state)
        runner.act = Mock(return_value=child)
        runner.reveal("chooserCancel")
        predicate = runner.act.call_args.kwargs["predicate"]
        self.assertFalse(predicate(state))
        self.assertFalse(predicate(child))
        child["objects"]["chooser"] = state["objects"]["action"]
        self.assertTrue(predicate(child))
