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
        self.assertEqual(len(catalog), 2884)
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
