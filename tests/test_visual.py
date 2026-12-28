# SPDX-License-Identifier: GPL-3.0-or-later
"""用小型画布和临时部署验证视觉检查本身，不连接任何桌面。"""
from argparse import Namespace
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import cairo

from themebridge.engines import KIRIGAMI_PLUGIN, available_frameworks
from tools.visual.cases import HARBOR, Case, check_kirigami, drawing_theme, inject, scenarios
from tools.visual.check import baseline_commit, compare_frame, compile_probes, prepare
from tools.visual.compare import FRAMES, difference, frames, read_image, search_inset


class VisualTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def draw(self, path, color):
        path.parent.mkdir(parents=True, exist_ok=True)
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, 256, 72)
        image.get_data().cast("I")[5] = color
        image.mark_dirty()
        image.write_to_png(str(path))
        return read_image(path, 1)

    def test_rgb_threshold_and_heat_location(self):
        original = self.draw(self.root / "base.png", 0x204080)
        for rgb in (0x224080, 0x203e80, 0x204082):
            with self.subTest(rgb=rgb):
                sample = self.draw(self.root / "test.png", rgb)
                path = self.root / "diff.png"
                result = difference(sample, original, path, 1)
                self.assertEqual(result, {"maxDelta": 2, "changed": 1, "pixels": 256 * 72})
                pixels = read_image(path, 1).get_data().cast("I")
                self.assertTrue(pixels[5] & 0xffffff)
                self.assertEqual(pixels[6] & 0xffffff, 0)
                self.assertEqual(difference(sample, original, path, 2)["changed"], 0)

    def test_reject_missing_blank_transparent_or_wrong_scale(self):
        path = self.root / "sample.png"
        with self.assertRaises((OSError, cairo.Error)):
            read_image(path, 1)
        for fmt in (cairo.FORMAT_RGB24, cairo.FORMAT_ARGB32):
            cairo.ImageSurface(fmt, 256, 72).write_to_png(str(path))
            with self.assertRaises(ValueError):
                read_image(path, 1)
        self.draw(path, 1)
        with self.assertRaises(ValueError):
            read_image(path, 2)

    def test_native_is_informational_but_history_fails_at_named_frame(self):
        args = Namespace(output=self.root, baseline=self.root / "previous", tolerance=1, native_limit=None)
        case = Path("teal/light/1x/enhanced")
        path = case / "quick/slider-focus.png"
        native = case / "adw/slider-focus.png"
        self.draw(self.root / path, 0xff0000)
        self.draw(self.root / native, 0x00ff00)
        self.draw(args.baseline / path, 0x0000ff)
        data = {"comparisons": []}
        with redirect_stderr(io.StringIO()) as message:
            compare_frame(args, data, path, case, "quick", "slider", "focus", 1, {"native": native})
        self.assertIn(str(path), message.getvalue())
        a, b = data["comparisons"]
        self.assertFalse(a["failed"])
        self.assertTrue(b["failed"])
        self.assertEqual(b["actual"], str(path))
        self.assertEqual((b["framework"], b["control"], b["state"]), ("quick", "slider", "focus"))
        self.assertTrue((self.root / b["diff"]).is_file())
        self.assertEqual((self.root / b["reference"]).read_bytes(), (args.baseline / path).read_bytes())

    def test_official_and_applied_comparisons_ignore_relaxed_tolerance(self):
        case = Path("teal/light/1x/standard")
        path, ref = case / "libadwaita/button-normal.png", case / "adw/button-normal.png"
        self.draw(self.root / path, 0x204080)
        self.draw(self.root / ref, 0x204081)
        args = Namespace(output=self.root, baseline=None, tolerance=2, native_limit=100)
        data = {"comparisons": []}
        with redirect_stderr(io.StringIO()):
            compare_frame(args, data, path, case, "libadwaita", "button", "normal", 1,
                          {"official": ref, "canvas": ref, "preview": ref, "native": ref})
        self.assertEqual([row["failed"] for row in data["comparisons"]], [True, True, True, False])

    def test_variants_and_loading_failures_use_distinct_references(self):
        standard, soft, tinted = scenarios(["standard", "soft", "enhanced"])
        self.assertEqual(standard.libadwaita_reference("button"), "official")
        self.assertEqual(soft.libadwaita_reference("button"), "distinct")
        self.assertEqual(tinted.libadwaita_reference("button"), "canvas")
        self.assertEqual(soft.libadwaita_reference("slider"), "canvas")
        self.assertEqual(soft.libadwaita_reference("sidebar"), "distinct")
        self.assertEqual(soft.libadwaita_reference("tabs"), "distinct")
        self.assertEqual(tinted.libadwaita_reference("sidebar"), "distinct")
        self.assertEqual([case.window_tint() for case in (standard, soft, tinted)], [0, 2, 6])
        self.assertEqual(Case("copy-soft", "user-copy-soft", equivalent="soft").window_tint(), 2)
        self.assertEqual(tinted.libadwaita_reference("selected"), "distinct")
        contrast = list(scenarios(["contrast"]))
        self.assertEqual([c.style for c in contrast], ["standard", "soft", "enhanced"])
        for case in contrast:
            self.assertEqual(case.window_tint(), 0)
            self.assertEqual(case.libadwaita_reference("selected"), "official")
            self.assertEqual(case.expected("qt6", "test", False)["styleId"], "standard")
        missing = Case("missing", HARBOR, fault="missing")
        self.assertEqual(missing.reference("quick"), "standard")
        self.assertEqual(missing.expected("quick", "test", False)["styleId"], "standard")

    def test_kirigami_needs_both_platform_and_card_evidence(self):
        missing = Case("missing", HARBOR, fault="missing")
        self.assertEqual(missing.reference("kirigami"), "standard")
        self.assertEqual(missing.expected("kirigami", "", False, fields=True)["validationField"], "selection")
        accepted = dict(loaded=True, radius=14, padding=15, cardWidth=224)
        check_kirigami(dict(styleId="soft", kirigami=accepted))
        for invalid in (None, {}, {"loaded": True}, accepted | {"loaded": False},
                        accepted | {"padding": 12}, accepted | {"radius": 12}, accepted | {"cardWidth": 24}):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "Kirigami"):
                check_kirigami(dict(styleId="soft", kirigami=invalid))
        check_kirigami(dict(styleId="soft", kirigami=accepted | {"cardWidth": 0}), with_card=False)

    def test_kirigami_explicit_or_broken_cannot_be_skipped(self):
        with patch("tools.visual.check.core.BUNDLE", self.root):
            self.assertNotIn("kirigami", available_frameworks(self.root))
            with self.assertRaisesRegex(RuntimeError, "Kirigami"):
                prepare(self.root, self.root, ["kirigami"])
            plugin = self.root / KIRIGAMI_PLUGIN
            plugin.parent.mkdir(parents=True)
            plugin.touch()
            self.assertIn("kirigami", available_frameworks(self.root))
            with self.assertRaisesRegex(RuntimeError, "Kirigami"):
                prepare(self.root, self.root, available_frameworks(self.root))

    def test_only_qt6_probe_needed_for_kirigami(self):
        with patch("tools.visual.check.subprocess.check_output", return_value=""), \
                patch("tools.visual.check.subprocess.run") as compiler, patch.dict("os.environ", CXX="c++"):
            compile_probes(self.root, ["kirigami", "libadwaita", "quick"])
        compiler.assert_called_once()
        self.assertIn(self.root / "qt6", compiler.call_args.args[0])

    def test_loaded_and_native_have_the_same_frames(self):
        native = frames("adw", "")
        self.assertEqual(native, frames("libadwaita", ""))
        self.assertEqual(len(set(native)), len(native))
        for framework in ("gtk3", "gtk4", "qt5", "qt6", "quick", "kirigami"):
            targets = frames(framework, "")
            self.assertEqual(frames(framework, "", normal_only=True),
                             [pair for pair in targets if pair[1] == "normal"])
            self.assertTrue(set(targets) <= set(native))
            for key in ("entry", "selected", "toggle"):
                self.assertIn((key, "hover"), targets)
                self.assertIn((key, "pressed"), targets)
        self.assertIn(("close", "pressed"), native)
        self.assertIn(("columns", "normal"), native)
        self.assertEqual(frames("libadwaita", "future"), [("search", "normal")])

    def test_reject_failed_or_incomplete_baseline(self):
        path = self.root / "results.json"
        good = {"commit": "abc123", "errors": [], "comparisons": [{"failed": False}]}
        path.write_text(json.dumps(good))
        self.assertEqual(baseline_commit(self.root), "abc123")
        for changes in ({"errors": ["采集失败"]}, {"comparisons": []},
                        {"comparisons": [{"failed": True}]}, {"comparisons": [{}]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                path.write_text(json.dumps(good | changes))
                baseline_commit(self.root)

    def test_matrix_has_references_before_use(self):
        self.assertEqual(len(set(FRAMES)), 21)
        cases = list(scenarios(["copies", "fallback", "profiles", "contrast"]))
        names = set()
        for case in cases:
            self.assertNotIn(case.name, names)
            for framework in ("gtk4", "qt6", "quick", "kirigami"):
                if reference := case.reference(framework):
                    self.assertIn(reference, names)
            names.add(case.name)
        self.assertEqual(cases[-1].name, "recovered")
        covered = next(c for c in cases if c.name == "covered")
        self.assertEqual(covered.expected("quick", "theme", False)["fallbackReason"], "high-contrast")
        self.assertEqual(covered.expected("gtk3", "theme", False), {"highContrast": True, "dark": False})

    def test_layer_matrix_keeps_native_references_separate(self):
        cases = list(scenarios(["layers", "layers-contrast"]))
        self.assertEqual(len({c.name for c in cases}), 12)
        self.assertEqual({(c.layer_width, c.contrast) for c in cases},
                         {(w, hc) for w in (760, 620) for hc in (False, True)})
        self.assertEqual([c.style for c in cases], ["standard", "soft", "enhanced"] * 4)
        self.assertFalse(any(c.window_tint() for c in cases))

    def test_drawings_use_identical_parameters_and_preserve_variant_on_fallback(self):
        source = Path(__file__).resolve().parents[1] / "builtins/adwaita.tbtheme"
        theme = drawing_theme(json.loads(source.read_text()))
        cases = list(scenarios(["drawings"]))
        self.assertEqual([case.drawing for case in cases], ["standard", "enhanced", "soft", "future"])
        for case in cases:
            variant = theme["variants"][case.style.removeprefix("user-drawings-")]
            self.assertEqual(variant["drawingStyle"], case.drawing)
            for key in ("metrics", "mix"):
                self.assertEqual(variant[key], theme["variants"]["v0"][key])
        standard, enhanced, soft, future = cases
        self.assertIsNone(standard.drawing_reference("adw"))
        self.assertEqual(enhanced.drawing_reference("quick"), ("distinct", standard.name))
        self.assertEqual(soft.drawing_reference("gtk3"), ("distinct", enhanced.name))
        self.assertEqual(soft.drawing_reference("quick"), ("equivalent", enhanced.name))
        self.assertEqual(future.drawing_reference("adw"), ("equivalent", enhanced.name))
        expected = future.expected("qt6", "theme", False)
        self.assertEqual(expected["styleId"], future.style)
        self.assertEqual(expected["fallbackReason"], "")
        self.assertEqual(expected["drawingStyle"], "enhanced")
        self.assertEqual(expected["drawingFallbackReason"], "unknown-drawing-style")

    def test_search_icon_inset_measures_logical_pixels(self):
        for scale in (1, 2):
            width = 256 * scale
            image = cairo.ImageSurface(cairo.FORMAT_RGB24, width, 72 * scale)
            self.assertIsNone(search_inset(image, scale))
            for inset in (13, 9):
                image.get_data().cast("I")[(36 * width + 16 + inset) * scale] = 0xffffff
                self.assertEqual(search_inset(image, scale), inset)

    def test_identical_search_frames_fail_when_a_difference_is_expected(self):
        args = Namespace(output=self.root, baseline=None, tolerance=1, native_limit=None)
        actual, ref = Path("actual.png"), Path("ref.png")
        self.draw(self.root / ref, 0xff0000)
        data = {"comparisons": []}
        for color in (0xff0000, 0x00ff00):
            self.draw(self.root / actual, color)
            with redirect_stderr(io.StringIO()):
                compare_frame(args, data, actual, "test", "gtk4", "search", "normal", 1, {"distinct": ref})
        self.assertEqual([row["failed"] for row in data["comparisons"]], [True, False])

    def test_temporary_faults_restored_even_on_failure(self):
        folder = self.root / "themes/harbor"
        from themebridge.integration import MARKER
        profile = self.root / "themebridge" / MARKER
        values = {"style": HARBOR, "version": 2, "palette": {"dark": {"ink": "#123456"}}}
        files = {profile: json.dumps({"version": 1, "selection": {"profile": values}}).encode(),
                 folder / "gtk-3.0/gtk.css": b"GTK 3", folder / "gtk-4.0/gtk.css": b"GTK 4"}
        for path, content in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        for case in scenarios(["fallback", "profiles"]):
            if not case.fault:
                continue
            with self.subTest(case=case.name), self.assertRaisesRegex(RuntimeError, "中断"):
                with inject(case, folder, self.root):
                    def snapshot():
                        return json.loads(profile.read_text())["selection"]["profile"]
                    if case.fault == "missing":
                        self.assertNotIn("selection", json.loads(profile.read_text()))
                        self.assertFalse((folder / "gtk-3.0/gtk.css").exists())
                        self.assertEqual(case.expected("gtk4", "", False)["css"], "invalid")
                    elif case.fault == "invalid":
                        self.assertEqual(profile.read_text(), "{")
                    elif case.fault == "invalid-field":
                        self.assertEqual(snapshot()["palette"]["dark"]["ink"], "red")
                        expected = case.expected("qt5", "test", False, fields=True)
                        self.assertEqual(expected["validationField"], "palette.dark.ink")
                        self.assertEqual(expected["fallbackReason"], "invalid")
                    elif case.fault == "unsupported-version":
                        self.assertEqual(snapshot()["version"], 1)
                    else:
                        self.assertNotEqual(snapshot()["style"], HARBOR)
                    raise RuntimeError("中断")
            self.assertEqual({path: path.read_bytes() for path in files}, files)
        with self.assertRaises(ValueError), inject(Case("bad", "enhanced", fault="missing"), folder, self.root):
            self.fail("禁止修改内置主题")
