# SPDX-License-Identifier: GPL-3.0-or-later
"""独立量取原图，错位的四边、输入方向和单项覆盖不能漏报。"""
from hashlib import sha256
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cairo

from themebridge.navigation_runtime import settings_for_font
from tools.visual import navigation_check as check


class NavigationChecks(unittest.TestCase):
    def test_form_minimum_uses_logical_font_and_preserves_row_padding(self):
        base = dict(controlHeight=34, actionHeight=54, buttonPaddingY=4, actionPadding=14)
        for pixels in (None, 0, -1, float("nan"), float("inf"), 1e300, 11 * 96 / 72):
            self.assertEqual(settings_for_font(base, pixels), base)
        large = settings_for_font(base, 16 * 96 / 72)
        self.assertEqual((large["controlHeight"], large["actionHeight"]), (40, 60))
        self.assertEqual(large, settings_for_font(large, 16 * 96 / 72))
        self.assertEqual(base["controlHeight"], 34)
        self.assertEqual(settings_for_font(dict(base, buttonPaddingY=6), 21)["controlHeight"], 44)
        legacy = dict(controlHeight=32, actionHeight=48)
        self.assertEqual(settings_for_font(legacy, 24), legacy)
        heights = check.form_heights(large)
        self.assertEqual(heights.pop("notify"), 60)
        self.assertEqual(heights.pop("footer"), 68)
        self.assertEqual(set(heights), set(check.FORM) - {"group", "notify", "footer"})
        self.assertEqual(set(heights.values()), {40})

    def test_rounds_and_cases(self):
        cases = check.plan(1, False, False, False, False)
        self.assertEqual(len(cases), 28)
        folders = {check.case_folder(Path(), key, case) for key, case in cases.items()}
        self.assertEqual(len(folders), 28)
        self.assertIn(Path("wide/cases/gtk4/classic/settings/soft-blue-default-1x/run-1"), folders)

    def test_personal_plans_use_the_catalog_for_every_backend(self):
        for form in ("sparse", "expanded", "renamed"):
            cases = check.plan(1, False, False, False, False, personal=form)
            self.assertEqual(len(cases), 28)
            for key, options in cases.items():
                self.assertNotIn("navigation", options)
                variant = key.split("/")[0]
                source = options["catalogSource"]
                self.assertEqual(source["variant"], variant)
                family = "settings-copy" if form == "renamed" else "settings"
                self.assertEqual(options["style"], f"user-{family}-{variant}")
                self.assertEqual("metrics" in source["theme"]["variants"][variant], form == "expanded")

    def test_heading_and_list_are_two_observed_widgets(self):
        body = dict(type="GtkListBox", rect=[94, 200, 1026, 360])
        title = [94, 164, 1026, 36]
        frame = dict(type="GtkFrame", rect=[94, 164, 1026, 396])
        self.assertEqual(check.group_bounds(dict(body, headingRect=title), 36),
                         check.group_bounds(frame, 36))
        self.assertEqual(body["rect"], [94, 200, 1026, 360])
        with self.assertRaises(ValueError):
            check.group_bounds(frame, 36, separate=True)
        for fields in ({}, dict(headingRect=title, headingClip=[94, 165, 1026, 35]),
                       dict(headingRect=[94, 163, 1026, 36]), dict(headingRect=[94, 165, 1026, 36]),
                       dict(headingRect=[94, 165, 1026, 35]), dict(headingRect=[94, 164, 1025, 36])):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                check.group_bounds(dict(body, **fields), 36)

    def test_form_edges_and_primary_button_are_real_pixels(self):
        layout = dict(groupTitleHeight=10, paint=dict(window="#ffffff", card="#ffffff",
                                                      border="#000000", button="#ffffff",
                                                      accent="#0000ff", stroke=1))
        boxes = dict(group=[20, 10, 60, 50], footer=[0, 70, 90, 30], apply=[66, 75, 20, 20])
        boxes.update({name: [30, 32, 18, 14] for name in ("cancel", "browse", "path", "connections", "protocol")})
        for scale in (1, 2):
            image = cairo.ImageSurface(cairo.FORMAT_RGB24, 90 * scale, 100 * scale)
            ctx = cairo.Context(image)
            ctx.scale(scale, scale)
            ctx.set_source_rgb(1, 1, 1)
            ctx.paint()
            ctx.set_source_rgb(0, 0, 0)
            ctx.rectangle(20, 20, 60, 40)
            ctx.rectangle(0, 70, 90, 1)
            ctx.fill()
            ctx.set_source_rgb(1, 1, 1)
            ctx.rectangle(21, 21, 58, 38)
            ctx.fill()
            ctx.set_source_rgb(0, 0, 1)
            ctx.rectangle(*boxes["apply"])
            ctx.fill()

            def mismatches():
                readings = check.surface_probes(image, boxes, [0, 0, 18, 6], layout, scale, False)
                return {k for k, v in readings.items() if not check.matches(v["actual"], v["expected"])}

            self.assertFalse(mismatches())
            ctx.set_source_rgb(1, 1, 1)
            ctx.rectangle(*boxes["apply"])
            ctx.rectangle(20, 20, 60, 1 / scale)
            ctx.fill()
            self.assertEqual(mismatches(), {"apply", "card.top.0"})

    def test_selected_colors_are_independent_of_primary_button(self):
        layout = dict(indicatorSize=20, actionPadding=14, paint=dict(accent="#000000"))
        for rtl in (False, True):
            for scale in (1, 2):
                image = cairo.ImageSurface(cairo.FORMAT_RGB24, 160 * scale, 120 * scale)
                ctx = cairo.Context(image)
                ctx.scale(scale, scale)
                if rtl:
                    ctx.translate(160, 0)
                    ctx.scale(-1, 1)
                boxes = dict(notify=[0, 0, 160, 40], auto=[80 if rtl else 0, 40, 80, 40],
                             volume=[0, 80, 160, 40])
                ctx.set_source_rgb(0, 0, 1)
                ctx.rectangle(14, 10, 20, 20)
                ctx.rectangle(0, 50, 20, 20)
                ctx.rectangle(12, 98, 78, 4)
                ctx.fill()
                actual = check.selection_probes(image, boxes, layout, scale, rtl, "#0000ff")
                self.assertEqual(len(actual), 6)
                self.assertTrue(all(v["actual"] == v["expected"] for v in actual.values()))
                ctx.set_source_rgb(0, 0, 0)
                ctx.rectangle(0, 50, 20, 20)
                ctx.fill()
                changed = check.selection_probes(image, boxes, layout, scale, rtl, "#0000ff")
                self.assertEqual({k for k, v in changed.items() if v["actual"] != v["expected"]},
                                 {"auto.selected.0", "auto.selected.1"})

    def test_footer_detects_offset_with_unchanged_button_height(self):
        boxes = dict(footer=[0, 692, 1120, 68], apply=[1042, 706, 64, 40], cancel=[972, 706, 64, 40])
        self.assertEqual(check.footer_margins(boxes), dict(apply=[14, 14], cancel=[14, 14]))
        boxes["apply"][1] += 3
        boxes["cancel"][1] += 0.5
        self.assertEqual(check.footer_margins(boxes), dict(apply=[17, 11], cancel=[14.5, 13.5]))

    def test_stepper_lines_are_mirrored_and_include_both_neighbors(self):
        for rtl in (False, True):
            for scale, stroke in ((1, 1), (1, 2), (2, 2)):
                paint = dict(stroke=stroke, border="#000000", button="#ffffff")
                layout = dict(spinStepWidth=33, paint=paint)
                image = cairo.ImageSurface(cairo.FORMAT_RGB24, 144 * scale, 48 * scale)
                ctx = cairo.Context(image)
                ctx.set_source_rgb(1, 1, 1)
                ctx.paint()
                ctx.scale(scale, scale)
                ctx.translate(4, 4)
                if rtl:
                    ctx.translate(136, 0)
                    ctx.scale(-1, 1)
                ctx.set_source_rgb(0, 0, 0)
                for left in (70, 103):
                    ctx.rectangle(left, 0, stroke, 40)
                ctx.fill()

                def differences():
                    readings = check.stepper_probes(image, [4, 4, 136, 40], layout, scale, rtl)
                    self.assertEqual(len(readings), 4 * (stroke * scale + 2))
                    return {k for k, r in readings.items() if r["actual"] != r["expected"]}

                self.assertFalse(differences())
                ctx.rectangle(70 - 1 / scale, 0, 1 / scale, 40)
                ctx.fill()
                self.assertEqual(differences(), {"connections.down.top.-1", "connections.down.bottom.-1"})
                ctx.set_source_rgb(1, 1, 1)
                ctx.rectangle(103, 0, 1 / scale, 20)
                ctx.fill()
                self.assertIn("connections.up.top.0", differences())

    def test_contrast_edges_include_the_native_border_and_adjacent_fills(self):
        for scale in (1, 2):
            image = cairo.ImageSurface(cairo.FORMAT_RGB24, 80 * scale, 48 * scale)
            ctx = cairo.Context(image)
            ctx.scale(scale, scale)
            paint = dict(stroke=2, border="#000000", card="#ff0000", button="#ffffff")
            ctx.set_source_rgb(1, 0, 0)
            ctx.paint()
            ctx.set_source_rgb(0, 0, 0)
            ctx.rectangle(4, 4, 72, 40)
            ctx.fill()
            ctx.set_source_rgb(1, 1, 1)
            ctx.rectangle(6, 6, 68, 36)
            ctx.fill()

            def differences():
                samples = check.control_edge_probes(image, "path", [4, 4, 72, 40], paint, scale)
                self.assertEqual(len(samples), 4 * (2 * scale + 2))
                return {k for k, r in samples.items() if r["actual"] != r["expected"]}

            self.assertFalse(differences())
            ctx.set_source_rgb(.5, .5, .5)
            ctx.rectangle(4, 4, 1 / scale, 40)
            ctx.fill()
            ctx.set_source_rgb(0, 0, 0)
            ctx.rectangle(6, 6, 1 / scale, 36)
            ctx.rectangle(4, 44, 72, 1 / scale)
            ctx.fill()
            self.assertEqual(differences(), {"path.edge.left.0", f"path.edge.left.{2 * scale}",
                                             "path.edge.bottom.-1"})

    def test_check_mark_has_round_caps_and_keeps_its_direction(self):
        for scale in (1, 2):
            for rtl in (False, True):
                image = cairo.ImageSurface(cairo.FORMAT_RGB24, 128 * scale, 48 * scale)
                ctx = cairo.Context(image)
                ctx.scale(scale, scale)
                ctx.translate(94 if rtl else 14, 14)
                form = dict(indicatorSize=20, actionPadding=14, paint=dict(onAccent="#ffffff"))

                def read():
                    return check.check_mark(image, [0, 0, 128, 48], form, scale, rtl, "#000000")

                self.assertTrue(read()["missing"])
                ctx.set_source_rgb(1, 1, 1)
                ctx.set_line_cap(cairo.LINE_CAP_ROUND)
                ctx.set_line_join(cairo.LINE_JOIN_ROUND)
                ctx.set_line_width(2.5)
                ctx.move_to(4.5, 10)
                ctx.line_to(8.5, 14)
                ctx.line_to(15.5, 6.5)
                ctx.stroke()
                correct = read()
                self.assertFalse(correct["extra"] or correct["missing"])
                self.assertGreater(correct["coverage"], 0)
                ctx.arc(15.5, 6.5, 2.5, 0, 2 * math.pi)
                ctx.fill()
                self.assertTrue(read()["extra"])

    def test_contrast_handle_is_separate_from_the_track(self):
        for rtl in (False, True):
            for scale in (1, 2):
                image = cairo.ImageSurface(cairo.FORMAT_RGB24, 224 * scale, 40 * scale)
                ctx = cairo.Context(image)
                ctx.scale(scale, scale)
                form = dict(indicatorSize=20, paint=dict(onAccent="#ffffff"))

                def mismatches():
                    samples = check.handle_probes(image, [0, 0, 224, 40], form, scale, rtl)
                    return sum(p["actual"] != p["expected"] for p in samples.values())

                self.assertEqual(mismatches(), 5)
                ctx.set_source_rgb(1, 1, 1)
                ctx.arc(92 if rtl else 132, 20, 10, 0, 2 * math.pi)
                ctx.fill()
                self.assertEqual(mismatches(), 0)

    def test_track_width_position_and_colors(self):
        paint = dict(card="#ffffff", border="#00ff00")
        for rtl in (False, True):
            for scale in (1, 2):
                image = cairo.ImageSurface(cairo.FORMAT_RGB24, 160 * scale, 40 * scale)
                ctx = cairo.Context(image)
                ctx.scale(scale, scale)
                if rtl:
                    ctx.translate(160, 0)
                    ctx.scale(-1, 1)
                ctx.set_source_rgb(1, 1, 1)
                ctx.paint()
                ctx.set_source_rgb(0, 0, 1)
                ctx.rectangle(12, 18, 78, 4)
                ctx.fill()
                ctx.set_source_rgb(0, 1, 0)
                ctx.rectangle(90, 18, 58, 4)
                ctx.fill()

                def wrong():
                    probes = check.track_probes(image, [0, 0, 160, 40], scale, rtl, "#0000ff", paint)
                    return {k for k, v in probes.items() if not check.matches(v["actual"], v["expected"])}

                self.assertFalse(wrong())
                # 缺一个物理像素、另一段越界一个物理像素都应检出。
                ctx.set_source_rgb(1, 1, 1)
                ctx.rectangle(15, 18, 60, 1 / scale)
                ctx.fill()
                ctx.set_source_rgb(0, 1, 0)
                ctx.rectangle(100, 22, 40, 1 / scale)
                ctx.fill()
                self.assertEqual(wrong(), {"volume.filled.0", f"volume.trough.{4 * scale}"})
                ctx.set_source_rgb(1, 0, 0)
                ctx.rectangle(100, 18, 40, 4)
                ctx.fill()
                self.assertIn(f"volume.trough.{2 * scale}", wrong())

    def test_header_is_measured_in_window_coordinates(self):
        layout = dict(barHeight=46, paint=dict(text="#000000", window="#ffffff"))
        for scale in (1, 2):
            image = cairo.ImageSurface(cairo.FORMAT_RGB24, 240 * scale, 50 * scale)
            ctx = cairo.Context(image)
            ctx.scale(scale, scale)
            ctx.set_source_rgb(1, 1, 1)
            ctx.paint()
            ctx.set_source_rgb(0, 0, 0)
            ctx.rectangle(3, 12, 42, 14)
            ctx.fill()
            self.assertIsNone(check.heading_ink(image, layout, scale)["boundsPx"])
            ctx.rectangle(103, 12, 40, 14)
            ctx.fill()
            self.assertEqual(check.heading_ink(image, layout, scale)["offset"], 3)
            ctx.rectangle(97, 12, 6, 14)
            ctx.fill()
            self.assertEqual(check.heading_ink(image, layout, scale)["offset"], 0)

    def test_horizontal_and_vertical(self):
        first = dict(rect=[6, 6, 82, 36], icon=[20, 16, 16, 16], text=[44, 13, 30, 22], baseline=30)
        other = dict(rect=[6, 44, 82, 36])
        result = check.geometry(first, other, False, False)
        self.assertEqual((result["gap"], result["rowGap"], result["relativeBaseline"]), (8, 2, 24))
        rtl = dict(first, icon=[58, 16, 16, 16], text=[20, 13, 30, 22])
        self.assertEqual(check.geometry(rtl, other, False, True)["gap"], 8)
        stacked = dict(rect=[74, 30, 42, 58], icon=[87, 36, 16, 16], text=[80, 60, 30, 22])
        result = check.geometry(stacked, dict(rect=[30, 30, 42, 58]), True, True)
        self.assertEqual((result["gap"], result["rowGap"]), (8, 2))
        self.assertIsNone(result["relativeBaseline"])

    def test_focus_and_missing_right(self):
        for scale in (1, 2):
            image = cairo.ImageSurface(cairo.FORMAT_RGB24, 40 * scale, 32 * scale)
            ctx = cairo.Context(image)
            ctx.scale(scale, scale)
            ctx.set_source_rgb(0, 1, 0)
            ctx.paint()
            ctx.set_source_rgb(0, 0, 1)
            ctx.rectangle(2, 2, 36, 28)
            ctx.fill()
            rect = [0, 0, 40, 32]
            samples = check.edges(image, rect, scale, 2)
            self.assertEqual(samples, [["#00ff00"] * 4] * (2 * scale) + [["#0000ff"] * 4])
            ctx.rectangle(38, 0, 2, 32)
            ctx.fill()
            self.assertEqual(check.edges(image, rect, scale, 2)[0].count("#00ff00"), 3)
            with self.assertRaises(ValueError):
                check.edges(image, [-1, 0, 40, 32], scale, 2)

    def test_ink_requires_requested_foreground(self):
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, 20, 24)
        ctx = cairo.Context(image)
        ctx.set_source_rgb(1, 1, 1)
        ctx.paint()
        paint = dict(text="#0000ff", fill="#ffffff")
        rect = [1, 2, 8, 9]
        self.assertIsNone(check.ink(image, rect, 2, paint)["boundsPx"])
        for blue, expected in [(0, 0), (1, 12)]:
            ctx.set_source_rgb(0, 0, blue)
            ctx.rectangle(5, 6, 4, 3)
            ctx.fill()
            self.assertEqual(check.ink(image, rect, 2, paint),
                             dict(boundsPx=[3, 2, 4, 3], foregroundPixels=expected))
        with self.assertRaises(ValueError):
            check.ink(image, [1, 2, 12, 12], 2, paint)

    def test_form_ink_excludes_arrow_and_tracks_same_bounds_with_heavier_strokes(self):
        paint = dict(text="#000000", window="#ffffff", button="#ffffff", stroke=2,
                     accent="#000000", onAccent="#ffffff")
        layout = dict(paint=paint, groupTitleHeight=24, comboWidth=100,
                      buttonPadding=15, buttonSpacing=6)
        boxes = dict(group=[0, 0, 200, 120], protocol=[50, 24, 100, 40],
                     apply=[0, 70, 60, 40], cancel=[70, 70, 60, 40], browse=[140, 70, 60, 40])
        for scale in (1, 2):
            for rtl in (False, True):
                with self.subTest(scale=scale, rtl=rtl):
                    image = cairo.ImageSurface(cairo.FORMAT_RGB24, 200 * scale, 120 * scale)
                    ctx = cairo.Context(image)
                    ctx.scale(scale, scale)
                    ctx.set_source_rgb(1, 1, 1)
                    ctx.paint()
                    ctx.set_source_rgb(0, 0, 0)
                    ctx.rectangle(0, 70, 60, 40)
                    ctx.rectangle(60 if rtl else 130, 42, 8, 4)
                    ctx.rectangle(24, 6, 16, 8)
                    ctx.fill()
                    ctx.set_source_rgb(1, 1, 1)
                    ctx.rectangle(24, 82, 12, 8)
                    ctx.fill()
                    before = check.form_text_ink(image, boxes, layout, scale, rtl)
                    self.assertEqual(before["apply"]["coverage"], 96)
                    self.assertIsNone(before["protocol"]["boundsPx"])
                    self.assertIsNone(before["browse"]["boundsPx"])
                    ctx.set_source_rgb(0, 0, 0)
                    ctx.rectangle(94, 38, 12, 12)
                    ctx.set_line_width(2)
                    ctx.stroke()
                    thin = check.form_text_ink(image, boxes, layout, scale, rtl)["protocol"]
                    ctx.rectangle(94, 38, 12, 12)
                    ctx.fill()
                    thick = check.form_text_ink(image, boxes, layout, scale, rtl)["protocol"]
                    self.assertEqual(thin["boundsPx"], thick["boundsPx"])
                    self.assertLess(thin["coverage"], thick["coverage"])

    def test_channel_tolerance(self):
        self.assertTrue(check.matches("#fe0200", "#ff0100"))
        self.assertFalse(check.matches("#fd0200", "#ff0100"))

    def test_equal_bounds_do_not_hide_a_different_font_weight(self):
        cases = check.plan(1, False, True, False, False)
        builds = dict(bundle="bundle", spec="spec")
        readings = []
        for opt in cases.values():
            ink = dict(boundsPx=[1, 4, 28, 15], foregroundPixels=108)
            item = dict(rect=[0, 0, 82, 36], relativeBaseline=24, text=[40, 7, 30, 22],
                        icon=[16, 10, 16, 16], iconInk=ink, textInk=ink)
            network = dict(textInk=dict(ink, foregroundPixels=35 if opt["framework"] == "gtk3" else 108))
            data = dict(horizontal=item, vertical=item, network=network, form=dict(allBoxes={}))
            readings.append(dict(measurements=data, differences=[], frames=6, hitEvents=0))
        reports = [dict(options=opt, build=builds) for opt in cases.values()]
        with patch.object(check, "audit", side_effect=reports), patch.object(check, "measure", side_effect=readings), \
                patch.object(check, "compare", return_value=[]):
            review = check.review(Path("."), cases)
        self.assertEqual(review["crossDifferences"]["navigation"], 4)
        for delta in review["crossFramework"].values():
            self.assertEqual(list(delta), ["network.textPixels"])
            self.assertEqual(delta["network.textPixels"]["gtk3"], 35)

    def test_no_substitution_when_missing(self):
        with TemporaryDirectory() as tmp:
            report = check.review(Path(tmp), check.plan(1, False, False, False, False))
            self.assertEqual(report["counts"]["failed"], 28)
            self.assertEqual(report["counts"]["pairErrors"], 14)
            self.assertEqual(report["counts"]["crossFramework"], 4)

    def test_hover_each_edge(self):
        from tools.visual.workspace.replay.navigation import TARGETS, points, verify
        rect = [2, 4, 80, 36]
        events = []
        for key in TARGETS:
            for edge, hover, pos in points(rect, 2):
                events.append(dict(key=key, edge=edge, hover=hover, pointPx=[v * 2 for v in pos],
                                   seq=len(events) + 2))
        self.assertEqual(events[2]["pointPx"][0], 163)
        self.assertEqual(events[3]["pointPx"][0], 164)
        self.assertEqual(events[7]["pointPx"][1], 80)
        report = dict(options=dict(scale=2), navigationHits=events, steps=[
            dict(step="network", state=dict(seq=1, objects={k: dict(rect=rect) for k in TARGETS}),
                 originPx=[0, 0]),
            dict(step="modify", input=dict(beforeSeq=17))])
        verify(report)
        events[3]["hover"] = True
        with self.assertRaisesRegex(ValueError, "right"):
            verify(report)
        events[3]["hover"] = False
        events.pop()
        with self.assertRaisesRegex(ValueError, "bottom"):
            verify(report)

    def test_pointer_color_and_snapshot_must_both_match(self):
        from tools.visual.workspace.replay.navigation import _background
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, 164, 72)
        ctx = cairo.Context(image)
        ctx.set_source_rgb(0, 0, 1)
        ctx.paint()
        colors = _background(image, 2)
        self.assertEqual(colors, ["#0000ff"] * 2)
        profile = dict(horizontal=dict(states=dict(hover=dict(fill="#0000ff"), normal=dict(fill="#ffffff"))))
        inside = dict(key="nav.general", edge="left", before=12, seq=13, hover=True, colors=colors)
        outside = dict(inside, before=13, seq=14, hover=False, colors=["#ffffff"] * 2)
        self.assertEqual(check.hit_differences([inside, outside], profile), [])
        outside.update(hover=True, seq=13)
        self.assertIn("快照", check.hit_differences([inside, outside], profile)[0])
        outside.update(hover=False, seq=14, colors=colors)
        self.assertIn("实窗颜色", check.hit_differences([inside, outside], profile)[0])
        delayed = dict(inside, targetMs=120, captureNs=137_000_000)
        self.assertIn("迟于", check.hit_differences([delayed], profile)[0])

    def test_trace_frames_are_not_interchangeable(self):
        from tools.visual.workspace.replay.navigation import TARGETS, TRACE_MS, points, verify
        cases = check.plan(2, False, False, False, False, trace=True)
        self.assertTrue(all(o["navigationTrace"] and o["navigationProbe"] == "pixels" for o in cases.values()))
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, 80, 50)
        rect = [10, 5, 40, 25]
        events = []
        report = dict(options=next(iter(cases.values())), navigationHits=events, steps=[
            dict(step="network", state=dict(seq=1, objects={k: dict(rect=rect) for k in TARGETS}),
                 originPx=[0, 0]),
            dict(step="modify", input=dict(beforeSeq=17))])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for key in TARGETS:
                for edge, hover, pos in points(rect, 2):
                    trace = []
                    for delay in TRACE_MS:
                        suffix = "" if delay == 120 else f"-{delay}"
                        path = root / f"hit-{len(events):02}{suffix}.png"
                        image.write_to_png(str(path))
                        trace.append(dict(screenshot=path.name, sha256=sha256(path.read_bytes()).hexdigest(),
                                          targetMs=delay, stateNs=delay*1_000_000, captureNs=delay*1_000_000+1,
                                          seq=len(events)+2, hover=hover, colors=["#000000"] * 2))
                    events.append(dict(trace[2], trace=trace, key=key, edge=edge, before=len(events)+1,
                                       pointPx=[v*2 for v in pos]))
            verify(report, root)
            first = events[0]
            first["trace"][2]["hover"] = False
            with self.assertRaisesRegex(ValueError, "主取样"):
                verify(report, root)
            first["hover"] = False
            verify(report, root)
            states = dict(normal=dict(fill="#000000"), hover=dict(fill="#000000"))
            profile = dict(horizontal=dict(states=states), vertical=dict(states=states))
            self.assertEqual(len(check.hit_differences(events, profile)), 1)
            early = first["trace"][1]
            for key, bad, error in (("targetMs", 63, "时点"), ("stateNs", 10, "时点"),
                                    ("captureNs", 0, "时点"), ("seq", 1, "回退"),
                                    ("colors", ["#ffffff"], "取色"), ("sha256", "", "更改")):
                with self.subTest(key=key):
                    value, early[key] = early[key], bad
                    with self.assertRaisesRegex(ValueError, error):
                        verify(report, root)
                    early[key] = value
            first["trace"].pop()
            with self.assertRaisesRegex(ValueError, "数量"):
                verify(report, root)

    def test_capture_region_cannot_escape_window(self):
        from types import SimpleNamespace
        from tools.visual.workspace.replay.display import Display
        display = SimpleNamespace(size=[80, 60])
        for region in ([-1, 0, 10, 10], [40, 50, 40, 11], [1, 0, 80, 25], [1, 1, 0, 2]):
            with self.assertRaisesRegex(ValueError, "区域"):
                Display.capture_frame(display, region_px=region)
