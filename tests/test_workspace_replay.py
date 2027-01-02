# SPDX-License-Identifier: GPL-3.0-or-later
"""独立测试窗口只验证回放器的事件与取帧，不计入七端覆盖。"""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cairo

from themebridge.engines import REGISTRY
from tools.visual.workspace.replay.audit import audit, verify_input
from tools.visual.workspace.replay.display import FRAME_NS, Display, hit_point
from tools.visual.workspace.replay.launch import verify_load
from tools.visual.workspace.replay.session import ROOT, private_desktop, write
from tools.visual.workspace.replay.worker import Driver, check_identity, reached
from tools.visual.workspace.spec import validate


def options(key="qt6"):
    return dict(framework=key, layout="modern", style="soft", native=False, scale=1,
                high_contrast=False, page="transfers", scenario="page")


def libraries(key):
    return {p.resolve() for p in REGISTRY[key].paths(ROOT / "build/bundle", "Example") if p.suffix == ".so"}


def sample():
    data = validate.read_json(validate.ROOT / "ready.json")
    data.update(framework="qt6", pid=3141,
                load=dict(style="themebridgeqt", styleId="soft", requestedTheme="soft",
                          fallbackReason="", drawingFallbackReason=""))
    return data


class ReplayTests(unittest.TestCase):
    def test_clipped_hit_requires_visible_point(self):
        obj = dict(rect=[-40, 20, 80, 100], clip=[-10, 10, 30, 60])
        window = dict(width=80, height=50)
        self.assertEqual(hit_point(obj, window), (10, 35))
        with self.assertRaises(ValueError):
            hit_point(dict(obj, hit=[20, 40]), window)
        with self.assertRaises(ValueError):
            hit_point(dict(obj, clip=[80, 0, 5, 5]), window)

    def test_only_fully_offscreen_toplevel_is_moved(self):
        display = Display.__new__(Display)
        display.screen = SimpleNamespace(width=2880, height=2048)
        display.x, display.display, display.moves = Mock(), None, []
        display.attributes = Mock(return_value=SimpleNamespace(x=0, y=0, width=2240, height=1520))
        display.property = Mock(return_value=[])
        attrs = SimpleNamespace(x=-2240, y=0, width=2240, height=1520, redirect=1)
        self.assertFalse(display.place(40, attrs))
        attrs.redirect, attrs.x = 0, -2239
        self.assertFalse(display.place(40, attrs))
        attrs.x = -2240
        self.assertTrue(display.place(40, attrs))
        display.x.XMoveWindow.assert_called_once_with(None, 40, 0, 0)
        self.assertEqual(display.moves[0]["fromPx"], [-2240, 0])

    def test_transient_window_needs_ordinary_type_and_same_process(self):
        display = Display.__new__(Display)
        display.display, display.process = None, SimpleNamespace(pid=42)
        display.x = Mock()
        display.x.XInternAtom.side_effect = lambda d, name, only: 2 if name.endswith(b"DIALOG") else 1
        props = {(40, b"_NET_WM_WINDOW_TYPE"): [2], (40, b"WM_TRANSIENT_FOR"): [39],
                 (39, b"_NET_WM_PID"): [42]}
        display.property = lambda xid, prop: props.get((xid, prop), [])
        self.assertTrue(display.managed_toplevel(40))
        props[39, b"_NET_WM_PID"] = [43]
        self.assertFalse(display.managed_toplevel(40))
        props[39, b"_NET_WM_PID"] = [42]
        for kinds in ([], [3], [3, 1]):
            props[40, b"_NET_WM_WINDOW_TYPE"] = kinds
            self.assertFalse(display.managed_toplevel(40))

    def test_offscreen_target_does_not_move_popup_or_bypass_cover(self):
        display = Display.__new__(Display)
        display.screen = SimpleNamespace(width=2880, height=2048)
        display.x, display.display, display.moves = Mock(), None, []
        display.input, display.root = Mock(), 1
        display.origin, display.size, display.scale, display.xid = [-1119, 0], [1120, 760], 1, 40
        window = dict(width=1120, height=760)
        obj = dict(rect=[505, 53, 451, 34])
        attrs = SimpleNamespace(x=-1119, y=0, width=1120, height=760, redirect=1)
        display.windows, display.property = Mock(return_value={40: attrs}), Mock(return_value=[])
        with self.assertRaisesRegex(RuntimeError, "顶层"):
            display.move_to(obj, window)
        attrs.redirect = 0
        display.property.return_value = [39]
        with self.assertRaisesRegex(RuntimeError, "顶层"):
            display.move_to(obj, window)
        display.property.return_value = []
        display.origin = [-1, 0]
        with self.assertRaisesRegex(RuntimeError, "遮挡"):
            display.move_to(obj, window)
        with self.assertRaisesRegex(ValueError, "可命中"):
            display.move_to(dict(obj, hit=[-2, 4]), window)
        display.x.XMoveWindow.assert_not_called()
        self.assertFalse(display.moves)

    def test_timed_frame_cannot_use_a_later_image(self):
        display = Display.__new__(Display)
        display.x, display.size = Mock(), [20, 20]
        target = 1_000_000_000
        for offset in (-1, FRAME_NS + 1):
            with patch("time.monotonic_ns", return_value=target+offset), self.assertRaises(TimeoutError):
                display.capture_frame(target_ns=target)
        display.x.XGetImage.assert_not_called()

    def test_raw_timing_catches_late_frame_hidden_by_rounding(self):
        step = dict(id="press", action="press", target="action", atMs=80)
        event = dict(action="press", target="action", dispatched=True, beforeSeq=3, completedNs=1_000_000_000)
        item = dict(input=event, state=dict(seq=4), requestNs=1_080_000_000+FRAME_NS, responseMs=96.667)
        previous = dict(seq=3)
        verify_input(step, item, previous, True)
        for change in (dict(requestNs=item["requestNs"]+1), dict(requestNs=1_079_999_999, responseMs=80),
                       dict(responseMs=80), dict(requestNs=None), dict(input=dict(event, target="other")),
                       dict(input=dict(event, alreadyReached=True))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_input(step, dict(item, **change), previous, True)

    def test_timed_click_waits_for_exact_button_and_times_actual_release(self):
        display = Mock(scale=1, origin=[0, 0])
        display.move_to.return_value = [400, 35]
        before = sample()
        pressed = copy.deepcopy(before)
        pressed["seq"] += 1
        pressed["objects"]["search"]["states"] = ["pressed"]
        step = dict(id="load", action="click", target="search", atMs=100)
        event = dict(action="click", target="search", beforeSeq=before["seq"], dispatched=True)
        driver = Driver(Mock(), display, Path("."), {"options": options(), "pendingInput": event}, None, {})
        driver.read = Mock(side_effect=[before, pressed])
        times = [1_000_000_000+i*1_000_000 for i in (0, 1, 2, 101, 102, 103)]
        with patch("time.sleep"), patch("time.monotonic_ns", side_effect=times):
            driver.send(step, before)
        self.assertEqual(event["pressObservedNs"]-event["pressSentNs"], 102_000_000)
        self.assertEqual([c.args for c in display.mouse.call_args_list], [(1, True), (1, False)])
        event["completedNs"] = 1_104_000_000
        item = dict(input=event, state=dict(seq=pressed["seq"]+1), requestNs=1_204_000_000, responseMs=100)
        verify_input(step, item, before, True)
        for change in (dict(pressObservedNs=None), dict(pressSeq=before["seq"]), dict(releaseSentNs=1_050_000_000)):
            with self.assertRaises(ValueError):
                verify_input(step, dict(item, input=dict(event, **change)), before, True)
        pressed["objects"]["search"]["rect"][0] = 480
        driver.read = Mock(return_value=pressed)
        with patch("time.sleep"), self.assertRaisesRegex(ValueError, "可命中"):
            driver.send(step, before)
        display.mouse.assert_called_with(1, False)

    def test_quick_popup_must_prove_its_layer_and_cover_the_target(self):
        driver = Driver(Mock(), Mock(), Path("."), dict(options=options("quick"), steps=[]),
                        validate.load_manifest(), {})
        driver.next_click = "infoTrigger"
        state = dict(sample(), framework="quick", page="controls", objects={
            "menuPopup": dict(rect=[272, 136, 190, 68], states=["focused"]),
            "infoTrigger": dict(rect=[272, 170, 190, 34], states=["normal"], popupOwner="menuPopup"),
            "fontButton": dict(rect=[301, 163, 104, 40], states=["normal"], popupOwner=None),
        })
        self.assertTrue(driver.click_ready(state, state))
        for role, change in (("fontButton", dict(popupOwner="menuPopup")),
                             ("fontButton", dict(popupOwner="submenu")),
                             ("infoTrigger", dict(popupOwner="fontButton")),
                             ("infoTrigger", dict(popupOwner="submenu")),
                             ("menuPopup", dict(clip=[272, 136, 190, 34]))):
            changed = copy.deepcopy(state)
            changed["objects"][role].update(change)
            self.assertFalse(driver.click_ready(changed, changed), (role, change))
            self.assertFalse(driver.click_ready(state, changed), (role, change))
        driver.next_click = "fontButton"
        self.assertFalse(driver.click_ready(state, state))
        driver.next_click = "infoTrigger"
        del state["objects"]["fontButton"]["popupOwner"]
        self.assertFalse(driver.click_ready(state, state))

    def test_click_rejects_overlapping_buttons_and_relayout_before_press(self):
        display = Mock(xid=17)
        display.pointer = Display.pointer.__get__(display)
        report = dict(options=options(), steps=[])
        driver = Driver(Mock(), display, Path("."), report, validate.load_manifest(), {})
        driver.next_click = "keep"
        state = dict(sample(), page="editor", objects={
            "discard": dict(rect=[415, 443.5, 221, 40], states=["focused"]),
            "keep": dict(rect=[434.5, 443.5, 221, 40], states=["normal"]),
        })
        self.assertFalse(driver.click_ready(state, state))
        stable = copy.deepcopy(state)
        stable["objects"]["keep"]["rect"][0] = 648
        self.assertFalse(driver.click_ready(state, stable))
        hover = copy.deepcopy(stable)
        hover["objects"]["keep"]["states"] = ["hover"]
        self.assertTrue(driver.click_ready(stable, hover))
        report["steps"].append(dict(state=stable, xid=17))
        step = dict(action="click", target="keep")
        for changed in (state, dict(stable, active=False), dict(stable, objects={})):
            driver.read = Mock(return_value=changed)
            with patch("time.sleep"), self.assertRaisesRegex(RuntimeError, "按下前"):
                driver.send(step, stable)
        display.mouse.assert_not_called()
        driver.read = Mock(return_value=hover)
        with patch("time.sleep"):
            driver.send(step, stable)
        self.assertEqual([c.args for c in display.mouse.call_args_list], [(1, True), (1, False)])

    def test_relayout_after_capture_requests_a_new_frame(self):
        with TemporaryDirectory() as directory:
            report = dict(options=options(), environment={"theme": "Example"}, run="r", build="b", steps=[])
            driver = Driver(Mock(), Mock(), Path(directory), report, validate.load_manifest(), {})
            driver.next_click = "preferences"
            driver.display.capture_frame.return_value = cairo.ImageSurface(cairo.FORMAT_RGB24, 1120, 760)
            state = sample()
            shifted = copy.deepcopy(state)
            shifted["objects"]["preferences"]["rect"][0] -= 40
            driver.read = Mock(return_value=shifted)
            with patch("tools.visual.workspace.replay.worker.mapped_files", return_value=libraries("qt6")):
                self.assertFalse(driver.record(dict(id="ready"), {}, state, driver.start, None))
            driver.display.capture_frame.assert_called_once()
            self.assertFalse(driver.history)
            self.assertFalse(driver.pending_frames)

    def test_relayout_during_encoding_discards_image_and_snapshot(self):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            report = dict(options=options(), environment={"theme": "Example"}, run="r", build="b", steps=[])
            display = Mock(origin=[0, 0], size=[1120, 760], xid=17)
            driver = Driver(Mock(), display, output, report, validate.load_manifest(), {})
            driver.next_click = "preferences"
            state = sample()
            shifted = copy.deepcopy(state)
            shifted["objects"]["preferences"]["rect"][0] -= 40
            driver.read = Mock(return_value=state)

            def write_frame(path):
                Path(path).write_bytes(b"old")
                driver.read.return_value = shifted

            driver.display.capture_frame.return_value.write_to_png.side_effect = write_frame
            step = dict(id="ready")
            with patch("tools.visual.workspace.replay.worker.mapped_files", return_value=libraries("qt6")):
                self.assertFalse(driver.record(step, {}, state, driver.start, None))
                self.assertFalse(list(output.iterdir()))
                self.assertFalse(driver.history)
                self.assertFalse(driver.pending_frames)
                driver.display.capture_frame.return_value = cairo.ImageSurface(cairo.FORMAT_RGB24, 1120, 760)
                self.assertTrue(driver.record(step, {}, shifted, driver.start, None))
            self.assertEqual(driver.display.capture_frame.call_count, 2)
            self.assertEqual(report["steps"][0]["state"], shifted)

    def test_quick_release_waits_for_layout_frame_before_stability(self):
        driver = Driver(Mock(), Mock(), Path("."), dict(options=options("kirigami")), None, {})
        step = dict(id="expand", action="click", target="expand", sample=["share"],
                    expect=dict(page="devices", values=dict(expanded=True)))
        pending = dict(sample(), framework="kirigami", page="devices", layoutPending=True,
                       values=dict(expanded=True), seq=8, objects={
                           "share": dict(rect=[389, 117, 40, 32], states=["normal"])})
        presented = dict(pending, seq=9, objects={
            "share": dict(rect=[973, 256, 40, 32], states=["normal"])})
        del presented["layoutPending"]
        # 同一旧位置已持续超过稳定时间，交换后才开始计算新位置稳定时间。
        driver.read = Mock(side_effect=[pending, pending, presented, presented])
        driver.record = Mock(return_value=True)
        with patch("time.sleep"), patch("time.monotonic", side_effect=[0, 0, .12, .12, .2, .2, .32, .32]):
            driver.collect(step, {}, 0)
        driver.record.assert_called_once_with(step, {}, presented, 0, None)
        self.assertFalse(reached(step, pending, {}, {}))
        self.assertTrue(reached(dict(step, atMs=80), pending, {}, {}))
        for action in ("press", "drag", "hover", "wait", "key"):
            self.assertTrue(reached(dict(step, action=action), pending, {}, {}), action)

    def test_changed_snapshot_requires_fresh_checks_before_capture(self):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            report = dict(options=options(), environment={"theme": "Example"}, run="r", build="b", steps=[])
            display = Mock()
            driver = Driver(Mock(), display, output, report, validate.load_manifest(), {})
            driver.state_path.touch()
            driver.last_file = (-1, -1)
            with patch("tools.visual.workspace.replay.worker.mapped_files", return_value=libraries("qt6")):
                self.assertFalse(driver.record(dict(id="press", atMs=80), dict(completedNs=1),
                                               sample(), driver.start, 1))
            display.capture_frame.assert_not_called()
            self.assertFalse(driver.history)

    def test_millisecond_only_legacy_record_stays_within_frame(self):
        event = dict(action="press", target="action", dispatched=True, beforeSeq=3)
        step = dict(id="press", action="press", target="action", atMs=80)
        item = dict(input=event, state=dict(seq=4), responseMs=96.667)
        verify_input(step, item, dict(seq=3), False)
        with self.assertRaises(ValueError):
            verify_input(step, item, dict(seq=3), True)
        for value in (79.999, 96.668):
            with self.assertRaises(ValueError):
                verify_input(step, dict(item, responseMs=value), dict(seq=3), False)

    def test_wait_only_accepts_exact_natural_successor(self):
        manifest = validate.load_manifest()
        before, after = manifest["scenarios"]["button-states"]["steps"][-2:]
        driver = Driver(Mock(), Mock(), Path("."), {"options": options()}, manifest, {})
        obj = dict(rect=[1, 2, 10, 10], states=["normal"])
        loading = dict(sample(), seq=8, page="controls", values=dict(loading=True), objects=dict(spinner=obj))
        driver.history["loading"] = loading
        done = dict(loading, seq=9, values=dict(loading=False, error="failed"), objects=dict(failure=obj))
        self.assertNotIn("alreadyReached", driver.begin(before, after, loading))
        event = driver.begin(before, after, done)
        self.assertTrue(event["alreadyReached"])
        self.assertEqual(driver.send(after, done), {})
        driver.display.pointer.assert_not_called()
        driver.display.key.assert_not_called()
        verify_input(after, dict(input=dict(event, dispatched=True), state=done), loading, True)
        for change in (dict(seq=8), dict(page="files"), dict(active=False), dict(objects={}),
                       dict(window=dict(done["window"], xid=903)), dict(values=dict(loading=False, error=""))):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                driver.begin(before, after, dict(done, **change))
        for step in (dict(after, action="click", target="failure"), dict(after, target="failure")):
            with self.assertRaises(RuntimeError):
                driver.begin(before, step, done)

    def test_deferred_frame_is_encoded_once_even_on_failure(self):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            report = dict(options=options(), environment={"theme": "Example"}, run="r", build="b", steps=[])
            display = Mock(xid=1, origin=[0, 0], size=[1120, 760])
            display.capture_frame.return_value = cairo.ImageSurface(cairo.FORMAT_RGB24, 1120, 760)
            driver = Driver(Mock(), display, output, report, validate.load_manifest(), None)
            driver.defer = True
            with patch("tools.visual.workspace.replay.worker.mapped_files", return_value=libraries("qt6")):
                driver.record({"id": "press"}, {}, sample(), driver.start, None)
            self.assertFalse((output / "00-press.png").exists())
            self.assertIn("press", driver.history)
            driver.flush()
            driver.flush()
            self.assertFalse(driver.pending_frames)
            self.assertTrue((output / "00-press.png").is_file())
            self.assertEqual(len(report["steps"]), 1)
            self.assertGreaterEqual(report["steps"][0]["encodeMs"], 0)
            display.capture_frame.assert_called_once()

    def test_hover_press_release_defer_writes_until_release_or_failure(self):
        manifest = validate.load_manifest()
        scenario = manifest["scenarios"]["button-states"]
        scenario = dict(scenario, steps=scenario["steps"][:3])
        obj = dict(rect=[1, 2, 10, 10], states=["normal"])
        ready = dict(sample(), page="controls", values=dict(activations=0),
                     objects=dict(action=obj, disabled=obj, readonly=obj))
        hover = dict(ready, seq=2, objects=dict(ready["objects"], action=dict(obj, states=["hover"])))
        press = dict(ready, seq=3, objects=dict(ready["objects"], action=dict(obj, states=["pressed"])))
        tooltip = dict(ready, seq=4, objects=dict(tooltip=obj))
        for failure, states in ((None, [ready, hover, press]), ("press", [ready, tooltip]),
                                ("release", [ready, hover, tooltip])):
            with self.subTest(failure=failure), TemporaryDirectory() as directory:
                output = Path(directory)
                report = dict(options=options(), environment={"theme": "Example"}, run="r", build="b", steps=[])
                display = Mock(xid=1, origin=[0, 0], size=[1120, 760], held=False)
                display.capture_frame.return_value = cairo.ImageSurface(cairo.FORMAT_RGB24, 8, 8)
                driver = Driver(Mock(), display, output, report, manifest, {})
                driver.read = Mock(side_effect=states)
                driver.send = Mock(return_value={})
                driver.state_path.touch()
                info = driver.state_path.stat()
                driver.last_file = info.st_ino, info.st_mtime_ns

                def collect(step, event, started):
                    state = {"ready": ready, "hover": hover, "press": press, "release": ready}[step["id"]]
                    timed = "atMs" in step
                    if timed:
                        display.request_ns = event["completedNs"] + step["atMs"] * 1_000_000
                    with patch("tools.visual.workspace.replay.worker.time.monotonic_ns",
                               return_value=display.request_ns if timed else 0):
                        self.assertTrue(driver.record(step, event, state, started, started if timed else None))
                    if step["id"] in ("hover", "press"):
                        self.assertEqual(list(output.glob("*.png")), [output / "00-ready.png"])
                        self.assertEqual(len(validate.read_json(output / "result.json")["steps"]), 1)

                driver.collect = collect
                with patch("tools.visual.workspace.replay.worker.mapped_files", return_value=libraries("qt6")):
                    if failure:
                        with self.assertRaisesRegex(RuntimeError, failure + " 输入前状态已改变"):
                            driver.run(scenario)
                    else:
                        driver.run(scenario)
                driver.flush()
                driver.flush()
                saved = validate.read_json(output / "result.json")["steps"]
                expected = ["ready", "hover", "press", "release"]
                if failure:
                    expected = expected[:expected.index(failure)]
                self.assertEqual([item["step"] for item in saved], expected)
                self.assertEqual(display.capture_frame.call_count, len(expected))
                self.assertTrue(all((output / item["screenshot"]).is_file() for item in saved))
                if "press" in expected:
                    self.assertEqual(saved[2]["responseMs"], 80)

    def test_wrong_identity_stale_and_error(self):
        state = sample()
        process = SimpleNamespace(pid=3141)
        check_identity(state, copy.deepcopy(state), process, options())
        for changed in (dict(seq=0), dict(focus=None), dict(seq=2, pid=7), dict(seq=2, framework="qt5"),
                        dict(seq=2, layout="classic"), dict(status="error", code="test", message="退出")):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                check_identity(dict(state, **changed), state, process, options())

    def test_wrong_plugin_fallback_and_unloaded(self):
        state = sample()
        for mapped, change in ((libraries("qt5"), {}), (libraries("qt6"), {"style": "Fusion"}),
                               (libraries("qt6"), {"styleId": "standard"}),
                               (libraries("qt6"), {"fallbackReason": "missing"}),
                               (libraries("qt6"), {"drawingFallbackReason": "unknown"}),
                               (libraries("qt6"), {"requestedTheme": "old"})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_load(options(), "Example", dict(load=state["load"] | change), mapped)

    def test_high_contrast_requires_exact_reason(self):
        data = sample()
        opts = dict(options(), high_contrast=True)
        with self.assertRaises(ValueError):
            verify_load(opts, "Example", data, libraries("qt6"))
        data["load"].update(styleId="standard", fallbackReason="high-contrast")
        verify_load(opts, "Example", data, libraries("qt6"))
        with self.assertRaises(ValueError):
            verify_load(options(), "Example", data, libraries("qt6"))

    def test_kirigami_is_not_regular_quick(self):
        state = sample()
        state["load"].update(quickLoaded=True)
        with self.assertRaisesRegex(ValueError, "平台"):
            verify_load(options("kirigami"), "Example", state, libraries("kirigami"))
        state["load"]["kirigamiLoaded"] = True
        self.assertTrue(verify_load(options("kirigami"), "Example", state, libraries("kirigami"))["managed"])

    def test_native_cannot_replace_managed(self):
        state = dict(load=dict(gtkVersion="4.22", adwVersion="1.9", marker=False))
        mapped = {Path("/usr/lib/libadwaita-1.so.0")}
        opts = options("libadwaita")
        with self.assertRaises(ValueError):
            verify_load(opts, "Example", state, mapped)
        with self.assertRaises(ValueError):
            verify_load(options("gtk4"), "Example", state, mapped)
        self.assertFalse(verify_load(dict(opts, native=True), "Default", state, mapped)["managed"])

    def test_wrong_row_page_and_hidden_sample(self):
        step = validate.load_manifest()["scenarios"]["handoff"]["steps"][3]
        multi = validate.read_json(validate.ROOT / "multi.json")
        self.assertTrue(reached(step, multi, {}, {}))
        self.assertFalse(reached(step, dict(multi, page="files"), {}, {}))
        multi["values"]["selected"] = ["t01", "t04"]
        self.assertFalse(reached(step, multi, {}, {}))
        multi["values"]["selected"] = ["t01", "t03"]
        multi["objects"]["row.t03"]["rect"] = [3000, 0, 80, 20]
        with self.assertRaises(ValueError):
            reached(step, multi, {}, {})

    def test_timeout_and_absent_or_disabled_target(self):
        driver = Driver(Mock(), Mock(), Path("."), {"options": options()}, None, {})
        with self.assertRaises(TimeoutError):
            driver.collect({"id": "late", "atMs": 80, "expect": {}, "sample": []}, {}, -100)
        for action, name in (("type", "row.t01"), ("click", "row.t10")):
            with self.assertRaises(ValueError):
                driver.send(dict(action=action, target=name), sample())
        state = sample()
        state["objects"]["search"]["states"] = ["disabled"]
        with self.assertRaises(ValueError):
            driver.send(dict(action="click", target="search"), state)

    def test_tab_cannot_skip_action(self):
        display = Mock()
        driver = Driver(Mock(), display, Path("."), {"options": options()}, None, {})
        driver.read = Mock(side_effect=[dict(sample(), focus=None), sample()])
        with patch("time.sleep"):
            self.assertEqual(driver.tab_to("search"), ["search"])
            display.key.assert_called_once_with("Tab")
            driver.read = Mock(side_effect=[dict(sample(), focus=None), sample(),
                                            sample(), dict(sample(), focus=None)] * 3)
            with self.assertRaises(RuntimeError):
                driver.tab_to("row.t03")

    def test_slow_focus_notification_does_not_queue_two_tabs(self):
        display = Mock()
        driver = Driver(Mock(), display, Path("."), {"options": options()}, None, {})
        old = dict(sample(), focus=None)
        driver.read = Mock(side_effect=[old, old, old, dict(sample(), seq=2)])
        with patch("time.sleep"), patch("time.monotonic", side_effect=[1.0, 1.30, 1.44]):
            self.assertEqual(driver.tab_to("search"), ["search"])
        display.key.assert_called_once_with("Tab")

    def test_known_focus_is_not_skipped_after_900ms(self):
        display = Mock()
        driver = Driver(Mock(), display, Path("."), {"options": options()}, validate.load_manifest(), {})
        start = dict(sample(), page="preferences", focus="nav.general")
        driver.read = Mock(side_effect=[start, start, dict(start, focus="nav.network", seq=2)])
        with patch("time.sleep"), patch("time.monotonic", side_effect=[1.0, 1.95]):
            self.assertEqual(driver.tab_to("nav.network"), ["nav.network"])
        display.key.assert_called_once_with("Tab")
        display.key.reset_mock()
        driver.read = Mock(return_value=start)
        with patch("time.sleep"), patch("time.monotonic", side_effect=[1.0, 7.1]), self.assertRaises(RuntimeError):
            driver.tab_to("nav.network")
        display.key.assert_called_once_with("Tab")

    def test_container_can_have_multiple_internal_tab_stops(self):
        display = Mock()
        driver = Driver(Mock(), display, Path("."), {"options": options()}, validate.load_manifest(), {})
        start = dict(sample(), focus="sidebar")
        driver.read = Mock(side_effect=[start, start, start, dict(sample(), seq=2)])
        with patch("time.sleep"), patch("time.monotonic", side_effect=[1.0, 1.95, 2.0]):
            self.assertEqual(driver.tab_to("search"), ["sidebar", "search"])
        self.assertEqual(display.key.call_count, 2)

    def test_import_matches_requested_variant_without_navigation_injection(self):
        from themebridge.gtk_state import name
        from themebridge.packages import read_theme
        from tools.visual.navigation_profile import runtime, runtime_layout
        from tools.visual.workspace.replay.catalog import manifest

        definition = read_theme(ROOT / "tests/fixtures/settings.tbtheme")
        source = dict(theme=definition, variant="wide")
        opts = dict(options(), style="user-settings-wide", catalogSource=source, accent="blue", scheme="default")
        expected = manifest(opts)
        explicit = {k: v for k, v in opts.items() if k != "catalogSource"}
        explicit["navigation"] = source
        self.assertEqual(runtime(opts), runtime(explicit))
        self.assertEqual(runtime_layout(opts), runtime_layout(explicit))
        for change in (dict(style="user-settings-standard"), dict(style="soft"), dict(native=True),
                       dict(navigation=source), dict(catalogSource=dict(source, variant="wrong"))):
            with self.subTest(change=list(change)), self.assertRaises(ValueError):
                manifest(dict(opts, **change))
        with TemporaryDirectory() as folder:
            output = Path(folder)
            write(output / "request.json", opts)
            shutil.copyfile(validate.ROOT / "data.json", output / "data.json")
            theme = name(opts["style"], "blue", False)
            report = dict(options=opts, environment={"theme": theme}, run="r", build=expected, pid=3141, steps=[])
            state = sample()
            state["load"].update(styleId=opts["style"], requestedTheme=opts["style"])
            display = Mock(xid=1, origin=[0, 0], size=[1120, 760])
            display.capture_frame.return_value = cairo.ImageSurface(cairo.FORMAT_RGB24, 1120, 760)
            driver = Driver(Mock(), display, output, report, validate.load_manifest(), None)
            with patch("tools.visual.workspace.replay.worker.mapped_files", return_value=libraries("qt6")):
                driver.record({"id": "ready"}, {}, state, driver.start, None)
            audit(output, report)
            for key in (*expected, "navigationLoader", "settingsLayout", "navigation"):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    audit(output, dict(report, build=dict(expected, **{key: "wrong"})))
            with self.assertRaisesRegex(ValueError, "实际环境"):
                audit(output, dict(report, environment=dict(theme="Default")))

    def test_public_profile_matches_full_and_renamed_definitions(self):
        from themebridge.catalog import load_catalog
        from themebridge.definition import resolve_theme
        from themebridge.packages import read_theme
        from tools.visual.navigation_profile import runtime, runtime_layout
        from tools.visual.workspace.replay.catalog import manifest

        sparse = read_theme(ROOT / "tests/fixtures/settings.tbtheme")
        full = dict(sparse, variants=resolve_theme(sparse, load_catalog(ROOT).tokens, explicit_controls=True))
        renamed = dict(sparse, id="settings-clone", name="改名后的设置页")
        for variant in ("standard", "wide"):
            signatures, readings = [], []
            for data in (sparse, full, renamed):
                opts = dict(options(), style=f'user-{data["id"]}-{variant}', accent="blue", scheme="default",
                            catalogSource=dict(theme=data, variant=variant))
                signatures.append(manifest(opts))
                readings.append((runtime(opts), runtime_layout(opts)))
            self.assertEqual(readings[0], readings[1])
            self.assertEqual(readings[0], readings[2])
            self.assertEqual(signatures[0]["catalogSelection"], signatures[1]["catalogSelection"])
            self.assertEqual(len({entry["catalogSource"] for entry in signatures}), 3)
            self.assertNotEqual(signatures[0]["catalogSelection"], signatures[2]["catalogSelection"])

    def test_missing_image_and_wrong_build(self):
        with TemporaryDirectory() as folder:
            output = Path(folder)
            write(output / "request.json", options())
            shutil.copyfile(validate.ROOT / "data.json", output / "data.json")
            report = dict(options=options(), environment={"theme": "Example"}, run="r", build="b", pid=3141, steps=[])
            display = Mock(xid=1, origin=[0, 0], size=[1120, 760])
            display.capture_frame.return_value = cairo.ImageSurface(cairo.FORMAT_RGB24, 1120, 760)
            driver = Driver(Mock(), display, output, report, validate.load_manifest(), None)
            with patch("tools.visual.workspace.replay.worker.mapped_files", return_value=libraries("qt6")):
                driver.record({"id": "ready"}, {}, sample(), driver.start, None)
            audit(output, report)
            with self.assertRaises(ValueError):
                audit(output, dict(report, steps=[]))
            with self.assertRaises(ValueError):
                audit(output, dict(report, build="another"))
            (output / "00-ready.png").unlink()
            with self.assertRaisesRegex(ValueError, "图像"):
                audit(output, report)

    @unittest.skipUnless(shutil.which("xvfb-run") and shutil.which("xrandr") and shutil.which("dbus-run-session"),
                         "需要私有 Xvfb、xrandr 和会话总线")
    def test_real_popup_focus_input_and_capture(self):
        with private_desktop() as (env, prefix):
            # 不向运行测试的桌面进程注入输入。连接后还会独立核对 X 服务器身份。
            result = subprocess.run([*prefix, sys.executable, "-c", _WINDOW_TEST], env=env, cwd=ROOT,
                                    capture_output=True, text=True, timeout=25)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(json.loads(result.stdout), ["open", "typed", "closed"])


_FIXTURE = """
import json
import gi
gi.require_version('Gtk','3.0')
from gi.repository import Gtk,GLib
w=Gtk.Window()
w.set_title('同名窗口')
button=Gtk.Button(label='打开')
w.add(button)
def report(name,win):
    print(json.dumps([name,win.get_window().get_xid(),*win.get_size()]),flush=True)
    return False
def open_dialog(*a):
    d=Gtk.Dialog(title='同名窗口',transient_for=w,modal=True)
    e=Gtk.Entry()
    d.get_content_area().add(e)
    e.connect('changed',lambda e: report('typed',d) if e.get_text()=='hi' else None)
    def close(*a):
        d.destroy()
        button.grab_focus()
        GLib.timeout_add(80,report,'closed',w)
    d.connect('response',close)
    d.add_button('取消',Gtk.ResponseType.CANCEL)
    d.show_all()
    e.grab_focus()
    GLib.timeout_add(80,report,'open',d)
button.connect('clicked',open_dialog)
w.show_all()
GLib.timeout_add(80,report,'ready',w)
Gtk.main()
"""
_WINDOW_TEST = """
import subprocess, sys, json, time, select
from tools.visual.workspace.replay.display import Display, prepare_display
prepare_display()
p=subprocess.Popen([sys.executable,'-c',%r],stdout=subprocess.PIPE,text=True)
screen=Display(p,1)
def observe(expected):
    end=time.monotonic()+4
    while time.monotonic()<end:
        screen.sync()
        if select.select([p.stdout],[],[],.02)[0]:
            name,xid,w,h=json.loads(p.stdout.readline())
            assert name==expected, name
            window=dict(width=w,height=h,xid=xid,scale=1)
            assert screen.sync(window)
            time.sleep(.08)
            assert screen.capture_frame().get_width()==w
            return window
    raise TimeoutError(expected)
try:
    root=observe('ready')
    screen.x.XMoveWindow(screen.display,root['xid'],1-root['width'],0)
    screen.x.XSync(screen.display,False)
    assert screen.sync(root)
    assert screen.origin==[1-root['width'],0]
    state=dict(window=root,objects={'button':{'rect':[0,0,root['width'],root['height']]}})
    screen.pointer(dict(action='click',target='button'),state)
    assert screen.moves[-1]['reason']=='target-offscreen'
    assert screen.moves[-1]['fromPx']==[1-root['width'],0]
    assert screen.moves[-1]['toPx']==[0,0]
    dialog=observe('open')
    assert root['xid']!=dialog['xid']
    screen.key('h')
    screen.key('i')
    assert observe('typed')['xid']==dialog['xid']
    screen.key('Escape')
    assert observe('closed')['xid']==root['xid']
    print(json.dumps(['open','typed','closed']))
finally:
    screen.close()
    p.terminate()
    p.wait()
""" % _FIXTURE
