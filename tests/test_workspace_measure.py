# SPDX-License-Identifier: GPL-3.0-or-later
"""手工标注的布局、原图和时间序列。无需加载主题或启动窗口。"""
import json
from pathlib import Path
import tempfile
import unittest

import cairo

from tools.visual.workspace.measure import (
    assess_performance, check_colors, check_edges, check_focus, check_geometry,
    check_hits, layout_metrics, summarize_batch,
)


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.row = {"rect": [6, 8, 120, 36], "icon": [20, 18, 16, 16],
                    "text": [44, 18, 40, 16], "baseline": 30, "hit": [29, 25],
                    "clip": [0, 0, 132, 80], "focusRect": [6, 8, 120, 36]}
        self.expected = {"rect.height": 36, "outer.left": 6, "outer.bottom": 36,
                         "padding.left": 14, "padding.top": 10, "padding.right": 42,
                         "icon.left": 20, "gap": 8, "text.left": 44, "baseline": 30,
                         "focusPadding.left": 14, "clip.right": 132, "hit.x": 29}

    def measure(self):
        actual = layout_metrics(self.row, [0, 0, 132, 80])
        return check_geometry(self.expected, actual)

    def test_outer_and_inner_are_independent(self):
        self.assertEqual(self.measure()["status"], "pass")
        self.row["rect"] = [12, 8, 114, 36]
        self.row["icon"][0] = 40
        self.row["text"][0] = 64
        result = self.measure()
        self.assertEqual(result["status"], "difference")
        checks = result["checks"]
        self.assertEqual(checks["outer.left"]["delta"], 6)
        self.assertEqual(checks["padding.left"]["delta"], 14)
        self.assertEqual(checks["gap"]["delta"], 0)

    def test_only_gap_changes(self):
        self.row["text"][0] += 4
        checks = self.measure()["checks"]
        self.assertEqual(checks["gap"]["actual"], 12)
        self.assertEqual(checks["text.left"]["actual"], 48)
        for name in ("icon.left", "rect.height", "outer.left", "focusPadding.left"):
            self.assertEqual(checks[name]["status"], "pass")

    def test_vertical_and_rtl(self):
        self.row.update(icon=[60, 10, 16, 16], text=[44, 29, 40, 12],
                        focusRect=[44, 29, 40, 12])
        layout = layout_metrics(self.row, direction="vertical")
        self.assertEqual(layout["gap"], 3)
        self.assertEqual(layout["focusPadding.top"], -19)
        self.row["icon"] = [92, 29, 16, 16]
        self.assertEqual(layout_metrics(self.row, direction="rtl")["gap"], 8)

    def test_missing_measurement_never_becomes_zero(self):
        del self.row["baseline"]
        self.row["text"] = None
        result = self.measure()
        self.assertEqual(result["status"], "missing")
        for name in ("gap", "padding.left", "baseline"):
            self.assertIsNone(result["checks"][name]["actual"])
            self.assertIsNone(result["checks"][name]["delta"])
        with self.assertRaises(ValueError):
            check_geometry({}, {})

    def test_layout_one_pixel_is_not_a_screenshot_error(self):
        self.row["baseline"] += 1
        self.assertEqual(self.measure()["checks"]["baseline"]["status"], "difference")
        reasons = {"left": "抗锯齿边缘有一个半透明像素"}
        expected = {"left": 20}
        self.assertEqual(check_edges(expected, {"left": 41}, 2)["status"], "difference")
        item = check_edges(expected, {"left": 41}, 2, reasons=reasons)["checks"]["left"]
        self.assertEqual((item["status"], item["physical"], item["actual"], item["delta"]),
                         ("explained", 41, 20.5, 0.5))
        self.assertEqual(check_edges(expected, {"left": 21}, 1, reasons=reasons)["status"], "pass")
        self.assertEqual(check_edges(expected, {"left": 43}, 2, reasons=reasons)["status"], "difference")
        self.assertEqual(check_edges(expected, {}, 2, reasons=reasons)["status"], "missing")

    def test_invalid_coordinates(self):
        for bad in (True, float("nan"), float("inf"), "20"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check_geometry({"x": 20}, {"x": bad})
        with self.assertRaises(ValueError):
            layout_metrics({"rect": [2, 2, 0, 3]})
        with self.assertRaises(ValueError):
            check_edges({"left": 20}, {"left": 40}, 0)

    def test_actual_hit_target_and_coordinate(self):
        plan = {"icon": {"hit": [21, 20], "target": "row"},
                "child": {"hit": [110, 20], "target": "switch"},
                "outside": {"hit": [126, 20], "target": None}}
        self.assertEqual(check_hits(plan, plan.copy())["status"], "pass")
        result = check_hits(plan, {"icon": {"hit": [22, 20], "target": "row"},
                                   "child": {"hit": [110, 20], "target": "row"}})
        self.assertEqual(result["checks"]["icon"]["delta"], [1, 0])
        self.assertEqual(result["checks"]["child"]["status"], "difference")
        self.assertEqual(result["checks"]["outside"]["status"], "missing")


class PixelTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def draw(self, scale, focus="", *, fill=0xc8dcf0, skip="", line=2):
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, 132 * scale, 80 * scale)
        ctx = cairo.Context(image)
        ctx.scale(scale, scale)

        def box(x, y, w, h, rgb):
            ctx.set_source_rgb(*(c / 255 for c in rgb.to_bytes(3, "big")))
            ctx.rectangle(x, y, w, h)
            ctx.fill()

        box(0, 0, 132, 80, 0xc8dcf0)
        box(0, 48, 132, 32, fill)
        box(6, 8, 120, 36, 0xffeeaa)
        box(20, 18, 16, 16, 0x264050)
        box(44, 18, 40, 16, 0x000000)
        if focus == "full":
            if skip != "left":
                box(6, 8, line, 36, 0x1144bb)
            if skip != "right":
                box(126 - line, 8, line, 36, 0x1144bb)
            if skip != "top":
                box(6, 8, 120, line, 0x1144bb)
            if skip != "bottom":
                box(6, 44 - line, 120, line, 0x1144bb)
        elif focus == "text":
            box(42, 16, 44, 20, 0x1144bb)
            box(44, 18, 40, 16, 0)
        elif focus == "fill":
            box(6, 8, 120, 36, 0x1144bb)
        path = self.folder / f"{scale}-{focus}.png"
        image.write_to_png(str(path))
        return path

    def test_sidebar_samples_and_one_channel_threshold(self):
        samples = {"top": {"point": [2, 4], "rgb": [200, 220, 240]},
                   "middle": {"point": [128, 34], "rgb": [200, 220, 240]},
                   "blank": {"point": [12.5, 56], "rgb": [200, 220, 240]}}
        for scale in (1, 2):
            near = check_colors(self.draw(scale, fill=0xc8dbf0), (132, 80), scale, samples)
            self.assertEqual(near["status"], "pass")
            self.assertEqual(near["checks"]["blank"]["physical"], [int(12.5 * scale), 56 * scale])
            for fill in (0xc8daf0, 0xfafafa):
                missed = check_colors(self.draw(scale, fill=fill), (132, 80), scale, samples)
                self.assertEqual(missed["status"], "difference")
                self.assertEqual(missed["checks"]["blank"]["delta"][1], ((fill >> 8) & 255) - 220)
                self.assertEqual(missed["checks"]["top"]["status"], "pass")

    def test_wrong_canvas_scale_and_out_of_bounds(self):
        path = self.draw(1)
        for scale, point in ((2, [1, 1]), (1, [-1, 0]), (1, [132, 0])):
            with self.assertRaises(ValueError):
                check_colors(path, (132, 80), scale, {"bad": {"point": point, "rgb": [0, 0, 0]}})

    def test_focus_has_all_four_sides(self):
        for scale in (1, 2):
            before = self.draw(scale)
            for skip in ("", "left", "right", "top", "bottom"):
                after = self.draw(scale, "full", skip=skip)
                result = check_focus(before, after, (132, 80), scale, [6, 8, 120, 36], 2)
                if skip:
                    self.assertEqual(result["status"], "difference")
                    self.assertIsNone(result["checks"][skip + ".2"]["actual"])
                else:
                    self.assertEqual(result["status"], "pass")
                    self.assertEqual(result["checks"]["right.1"]["physical"], 126 * scale)
                    self.assertEqual(result["checks"]["bottom.2.width"]["actual"], 2)

    def test_text_only_focus_fill_and_thin_ring_fail(self):
        for scale in (1, 2):
            before = self.draw(scale)
            for mode in ("text", "fill", "full", ""):
                after = self.draw(scale, mode, line=1)
                result = check_focus(before, after, (132, 80), scale, [6, 8, 120, 36], 2)
                self.assertEqual(result["status"], "difference", mode)
                if mode == "text":
                    self.assertEqual(result["checks"]["left.2"]["actual"], 42)
                if mode == "full":
                    self.assertEqual(result["checks"]["top.1.width"]["delta"], -1)


def run_sample(tag, version="old", **changes):
    run = {"id": tag, "version": version, "load": 0.5,
           "environment": {"machine": "test", "framework": "gtk3", "layout": "classic",
                           "scenario": "settings", "renderer": "cairo", "refreshHz": 50,
                           "font": "Sans 11", "scale": 2, "data": "v1", "actionCount": 100},
           "coldMs": 100, "warmMs": 20, "feedbackMs": 5, "completeMs": 50,
           "idleBytes": 1000, "peakBytes": 5000}
    for action in ("scroll", "resize", "selection"):
        run[action] = {"intervalsMs": [20] * 100, "repaintsMs": [1] * 18 + [10, 30]}
    run.update(changes)
    return run


def batch(prefix, count=5, **changes):
    return [run_sample(f"{prefix}-{i}", **changes) for i in range(count)]


def interleave(prefix, **changes):
    return [run for pair in zip(batch(prefix + "old"), batch(prefix + "new", version="new", **changes))
            for run in pair]


class PerformanceTests(unittest.TestCase):
    def test_per_run_nearest_rank_then_median(self):
        runs = batch("a")
        runs[-1]["scroll"] = {"intervalsMs": [21] * 1000, "repaintsMs": [40] * 1000}
        result = summarize_batch(runs)
        self.assertEqual(result["runs"], runs)
        metrics = result["metrics"]
        self.assertEqual(metrics["scroll.repaintP95Ms"]["values"], [10, 10, 10, 10, 40])
        self.assertEqual(metrics["scroll.repaintP95Ms"]["median"], 10)
        self.assertEqual(metrics["scroll.slowPercent"]["values"], [0, 0, 0, 0, 100])
        self.assertEqual(metrics["scroll.slowPercent"]["median"], 0)

    def test_limits_inclusive_and_json_serializable(self):
        trial = interleave("f", coldMs=110, warmMs=22, feedbackMs=5.5, completeMs=55,
                           idleBytes=1100, peakBytes=5500,
                           resize={"intervalsMs": [20] * 99 + [21], "repaintsMs": [11] * 20})
        result = assess_performance(batch("a"), batch("b"), trial, precision_ok=True)
        self.assertEqual(result["status"], "pass")
        checks = result["checks"]
        self.assertEqual(checks["resize.slowPercent"]["comparison"]["change"], 1)
        self.assertEqual(checks["resize.repaintP95Ms"]["comparison"]["change"], 10)
        self.assertEqual(checks["idleBytes"]["comparison"]["delta"], 100)
        self.assertEqual(result["batches"]["comparisonOrder"], [r["id"] for r in trial])
        json.dumps(result, allow_nan=False)

    def test_retest_required_and_confirmed_by_metric(self):
        trial = interleave("f", coldMs=111, peakBytes=5600,
                           selection={"intervalsMs": [20, 25], "repaintsMs": [15]})
        result = assess_performance(batch("a"), batch("b"), trial, precision_ok=True)
        self.assertEqual(result["status"], "pending")
        self.assertTrue(result["checks"]["selection.slowPercent"]["comparison"]["over"])
        repeat = interleave("r", coldMs=120, selection={"intervalsMs": [22], "repaintsMs": [12]})
        result = assess_performance(batch("a"), batch("b"), trial, repeat, precision_ok=True)
        self.assertEqual(result["status"], "fail")
        for name in ("coldMs", "selection.slowPercent", "selection.repaintP95Ms"):
            self.assertEqual(result["checks"][name]["status"], "fail")
        self.assertEqual(result["checks"]["peakBytes"]["status"], "pending")
        self.assertEqual(result["checks"]["warmMs"]["status"], "pass")

    def test_missing_values_and_small_batches(self):
        runs = batch("a")
        runs[1]["warmMs"] = None
        runs[0]["scroll"]["intervalsMs"].clear()
        summary = summarize_batch(runs)["metrics"]
        self.assertIsNone(summary["warmMs"]["values"][1])
        self.assertIsNone(summary["scroll.slowPercent"]["values"][0])
        self.assertFalse(summary["warmMs"]["ready"])
        for baseline in (runs, batch("a", count=4)):
            result = assess_performance(baseline, batch("b"), interleave("f"), precision_ok=True)
            self.assertEqual(result["status"], "pending")

    def test_no_verdict_if_precision_or_calibration_is_poor(self):
        for calibration, precision in ((batch("b", warmMs=17), True), (batch("b"), False)):
            result = assess_performance(batch("a"), calibration,
                                        interleave("f", warmMs=30), interleave("r", warmMs=30),
                                        precision_ok=precision)
            self.assertEqual(result["checks"]["warmMs"]["status"], "pending")

    def test_cannot_mix_versions_environments_or_reuse_runs(self):
        trial = interleave("f")
        with self.assertRaisesRegex(ValueError, "交替"):
            assess_performance(batch("a"), batch("b"), trial[::2] + trial[1::2], precision_ok=True)
        with self.assertRaisesRegex(ValueError, "重复"):
            assess_performance(batch("a"), batch("b"), trial, trial, precision_ok=True)
        with self.assertRaisesRegex(ValueError, "同一旧版"):
            assess_performance(batch("a"), batch("b", version="new"), trial, precision_ok=True)
        trial[-1]["environment"]["layout"] = "modern"
        with self.assertRaisesRegex(ValueError, "不同环境"):
            assess_performance(batch("a"), batch("b"), trial, precision_ok=True)
