# SPDX-License-Identifier: GPL-3.0-or-later
"""在临时 TB-42 报告中注入变化，不加载桌面设置或主题。"""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.visual import compare, impact

LIGHT = "teal/light/1x/enhanced"
DARK = "teal/dark/2x/enhanced"
NATIVE = "teal/light/1x/native"


def sample(cases=(LIGHT,), frameworks=("gtk4",)):
    probes, rows = {}, []
    for case in cases:
        dark = "/dark/" in case
        scale = int(case.split("/")[2][0])
        theme = "ThemeBridge-teal" + ("-dark" if dark else "")
        for framework in frameworks:
            folder = f"{case}/{framework}"
            probe = dict(highContrast=False, dark=dark)
            if framework in ("adw", "libadwaita"):
                probe.update(accent="rgb(33,144,164)")
                if framework == "libadwaita":
                    probe.update(overlay=theme, overlayRules=185)
            elif framework in ("gtk3", "gtk4"):
                probe.update(css="ok")
                if framework == "gtk3":
                    probe.update(theme=theme)
            else:
                probe = dict(highContrast=False, fallbackReason="", styleId="enhanced", requestedTheme="enhanced")
            if framework == "kirigami":
                probe["kirigami"] = dict(loaded=True, cardWidth=224, padding=12, radius=12)
            probes[folder] = probe
            for control, state in impact.expected_frames(framework):
                path = f"{folder}/{control}-{state}.png"
                rows.append(dict(case=case, framework=framework, control=control, state=state, kind="baseline",
                                 actual=path, reference=f"baseline/{path}", pixels=256 * 72 * scale ** 2,
                                 changed=0, maxDelta=1, failed=False))
            if framework != "adw":
                change(rows, f"{folder}/button-normal")
    return dict(commit="abcd123", baselineCommit="abcd123", tolerance=1,
                errors=[], probes=probes, comparisons=rows)


def change(rows, name, pixels=20):
    row = next(row for row in rows if row["actual"] == f"{name}.png")
    row.update(changed=pixels, maxDelta=42 if pixels else 1, failed=bool(pixels))
    return row


class VisualImpactTests(unittest.TestCase):
    def run_cli(self, report, *args):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "results.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                try:
                    status = impact.main([str(path), "--case", LIGHT, *args])
                except SystemExit as exc:
                    status = exc.code
            return status, out.getvalue(), err.getvalue()

    def test_only_history_counts_with_one_required_change_per_group(self):
        report = sample((LIGHT, DARK), impact.FRAMEWORKS)
        change(report["comparisons"], f"{LIGHT}/qt5/button-hover")
        for kind in ("native", "official", "variant", "equivalent", "distinct", "preview"):
            report["comparisons"].append(dict(report["comparisons"][0], kind=kind, failed=False))
        status, out, err = self.run_cli(report, DARK)
        self.assertEqual((status, err), (0, ""))
        self.assertIn("目标变化 15 帧", out)
        self.assertIn(f"{LIGHT}/qt5/button-hover", out)
        self.assertIn(f"{DARK}/libadwaita/button-normal", out)

    def test_optional_framework_skip_requires_explicit_collection_record(self):
        report = sample(frameworks=tuple(key for key in impact.FRAMEWORKS if key != "kirigami"))
        self.assertEqual(self.run_cli(report)[0], 2)
        report["uninstalledFrameworks"] = ["kirigami"]
        self.assertEqual(self.run_cli(report)[0], 0)
        self.assertEqual(self.run_cli(report, "--framework", "kirigami")[0], 2)
        report["uninstalledFrameworks"] = ["qt6"]
        self.assertEqual(self.run_cli(report)[0], 2)

    def test_missing_effect_and_leak_are_reported_together(self):
        report = sample((LIGHT, DARK), ("gtk4", "quick"))
        change(report["comparisons"], f"{DARK}/quick/button-normal", 0)
        change(report["comparisons"], f"{DARK}/quick/button-hover")
        change(report["comparisons"], f"{LIGHT}/gtk4/suggested-pressed", 1)
        status, out, err = self.run_cli(report, DARK, "--framework", "quick", "gtk4")
        self.assertEqual(status, 1)
        self.assertIn("失败 2 项", out)
        self.assertIn(f"目标未生效 {DARK}/quick/button-normal", err)
        self.assertIn(f"无关变化 {LIGHT}/gtk4/suggested-pressed，1 像素", err)

    def test_single_state_protects_other_states_of_same_control(self):
        report = sample()
        change(report["comparisons"], f"{LIGHT}/gtk4/button-pressed")
        args = ("--framework", "gtk4", "--state", "pressed")
        status, _, err = self.run_cli(report, *args)
        self.assertEqual(status, 1)
        self.assertIn("无关变化", err)
        self.assertIn("button-normal", err)
        change(report["comparisons"], f"{LIGHT}/gtk4/button-normal", 0)
        self.assertEqual(self.run_cli(report, *args)[0], 0)

    def test_native_reference_cannot_replace_loaded_libadwaita(self):
        report = sample((NATIVE,), ("adw",))
        change(report["comparisons"], f"{NATIVE}/adw/button-normal")
        with self.assertRaisesRegex(ValueError, "libadwaita"):
            impact.check_impact(report, [LIGHT], ["libadwaita"])
        with self.assertRaisesRegex(ValueError, "adw"):
            impact.check_impact(report, [NATIVE], ["adw"])
        loaded = sample(frameworks=("libadwaita",))
        report["probes"].update(loaded["probes"])
        report["comparisons"].extend(loaded["comparisons"])
        changes, failures = impact.check_impact(report, [LIGHT], ["libadwaita"])
        self.assertEqual(len(changes), 1)
        self.assertEqual(failures, [f"无关变化 {NATIVE}/adw/button-normal，20 像素"])

    def test_preview_and_applied_are_separate_cases(self):
        applied = "teal/dark/2x/applied-enhanced"
        report = sample((DARK, applied), ("libadwaita",))
        report["probes"][f"{applied}/libadwaita"]["overlay"] = "ThemeBridge-blue"
        change(report["comparisons"], f"{applied}/libadwaita/button-normal", 0)
        changes, failures = impact.check_impact(report, [DARK, applied], ["libadwaita"])
        self.assertEqual(changes, [f"目标变化 {DARK}/libadwaita/button-normal，20 像素"])
        self.assertEqual(failures, [f"目标未生效 {applied}/libadwaita/button-normal"])

    def test_require_probe_evidence(self):
        invalid = (("libadwaita", "overlay", None), ("libadwaita", "overlay", "ThemeBridge-pink"),
                   ("libadwaita", "overlay", "ThemeBridge-soft-teal"), ("libadwaita", "accent", ""),
                   ("libadwaita", "overlayRules", None),
                   ("gtk4", "dark", True), ("gtk4", "css", "invalid"), ("gtk3", "theme", ""),
                   ("kirigami", "kirigami", None), ("kirigami", "kirigami", {"loaded": False}),
                   ("quick", "fallbackReason", "missing"), ("qt5", "styleId", None),
                   ("qt6", "requestedTheme", ""), ("qt6", "highContrast", True))
        for framework, key, value in invalid:
            report = sample(frameworks=(framework,))
            probe = report["probes"][f"{LIGHT}/{framework}"]
            if value is None:
                del probe[key]
            else:
                probe[key] = value
            with self.subTest(framework=framework, key=key), self.assertRaisesRegex(ValueError, framework):
                impact.check_impact(report, [LIGHT], [framework])

    def test_reject_missing_group_or_frame_duplicate_and_bad_input(self):
        report = sample()
        rows = report["comparisons"]
        invalid = [None, {}, report | {"errors": ["采集失败"]}, report | {"probes": {}},
                   report | {"tolerance": True}, report | {"tolerance": 255},
                   report | {"baselineCommit": None}, report | {"normalOnly": True}]
        for bad in ([], rows[1:], rows[:-1], rows * 2, rows + [None],
                    rows + [dict(rows[0], kind="official")],
                    [dict(row, kind="native", failed=False) for row in rows]):
            invalid.append(report | {"comparisons": bad})
        for index, bad in enumerate(invalid):
            with self.subTest(index=index), self.assertRaises(ValueError):
                impact.check_impact(bad, [LIGHT], ["gtk4"])
        for args in ((DARK, "--framework", "gtk4"), ("--framework", "gtk4", "qt5"),
                     ("--framework", "gtk4", "--state", "off"), ("--framework", "adw")):
            self.assertEqual(self.run_cli(report, *args)[0], 2)

    def test_reject_inconsistent_metrics_and_cross_case_paths(self):
        report = sample()
        row = change(report["comparisons"], f"{LIGHT}/gtk4/button-normal")
        for key, value in (("actual", "../other.png"), ("reference", f"baseline/{DARK}/gtk4/button-normal.png"),
                           ("failed", False), ("changed", True), ("changed", -1), ("changed", 256 * 72 + 1),
                           ("pixels", 0), ("maxDelta", 1), ("maxDelta", 256), ("tolerance", 42)):
            with self.subTest(key=key, value=value), patch.dict(row, {key: value}), self.assertRaises(ValueError):
                impact.check_impact(report, [LIGHT], ["gtk4"])

    def test_extended_frames_are_checked_and_required_by_framework(self):
        def frames(framework, drawing):
            self.assertFalse(drawing)
            return compare.FRAMES + ([("entry", "normal"), ("selected", "hover")] if framework == "gtk4" else [])

        with patch.object(compare, "frames", frames, create=True):
            report = sample(frameworks=("gtk4", "quick"))
            row = change(report["comparisons"], f"{LIGHT}/gtk4/selected-hover")
            _, failures = impact.check_impact(report, [LIGHT], ["gtk4", "quick"])
            self.assertEqual(failures, [f"无关变化 {LIGHT}/gtk4/selected-hover，20 像素"])
            report["comparisons"].remove(row)
            with self.assertRaisesRegex(ValueError, "selected-hover"):
                impact.check_impact(report, [LIGHT], ["gtk4", "quick"])

    def test_unknown_frame_cannot_be_ignored(self):
        report = sample()
        row = dict(report["comparisons"][0], control="other")
        row.update(actual=f"{LIGHT}/gtk4/other-normal.png", reference=f"baseline/{LIGHT}/gtk4/other-normal.png")
        report["comparisons"].append(row)
        with self.assertRaisesRegex(ValueError, "other-normal"):
            impact.check_impact(report, [LIGHT], ["gtk4"])
