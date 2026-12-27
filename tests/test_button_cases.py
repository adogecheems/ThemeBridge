# SPDX-License-Identifier: GPL-3.0-or-later
"""核对湖畔三阶段主题输入，并注入改色失效和无关字段变化。"""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from themebridge.rules import parse_json
from tools.theme_definition import resolve_theme
from tools.visual import button_cases

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "tests/fixtures/lakeside.tbtheme"


class ButtonCasesTests(unittest.TestCase):
    def setUp(self):
        self.source = parse_json(SAMPLE.read_text(encoding="utf-8"))
        self.tokens = parse_json((ROOT / "tokens.json").read_text(encoding="utf-8"))
        build = ROOT / "build"
        build.mkdir(exist_ok=True)
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory(dir=build)))

    def test_files_keep_identity_and_change_only_one_field_per_mode(self):
        output = self.temp / "cases"
        button_cases.generate(output)
        self.assertEqual(len(list(output.rglob("*.tbtheme"))), 6)
        for mode, inherited, color in (("light", "#e6ebef", "#b9def5"), ("dark", "#314b60", "#604474")):
            with self.subTest(mode=mode):
                paths = [output / mode / stage / "lakeside.tbtheme" for stage in ("before", "after", "restored")]
                self.assertEqual(paths[0].read_bytes(), paths[2].read_bytes())
                before, after, restored = [parse_json(path.read_text(encoding="utf-8")) for path in paths]
                expected = deepcopy(self.source)
                target = expected["variants"]["water"]["controls"]["button"]["background"]
                if mode == "light":
                    del target["light"]
                self.assertEqual(before, expected)
                target[mode] = color
                self.assertEqual(after, expected)

                values = resolve_theme(before, self.tokens)
                self.assertEqual(resolve_theme(restored, self.tokens), values)
                button = values["water"]["controls"]["button"]["background"]
                self.assertEqual(button[mode], inherited)
                button[mode] = color
                self.assertEqual(resolve_theme(after, self.tokens), values)
        self.assertEqual(parse_json(SAMPLE.read_text(encoding="utf-8")), self.source)

    def test_reject_input_changes_even_when_resolution_hides_them(self):
        cases = button_cases.make_cases(self.source, "dark", "#604474")
        cases["after"]["id"] = "other"
        with self.assertRaisesRegex(ValueError, r"仅新增 variants\.water\.controls\.button\.background\.dark"):
            button_cases.verify_cases(cases, self.tokens, "dark", "#604474")
        cases["after"]["id"] = "lakeside"
        cases["restored"]["variants"]["water"]["controls"]["button"]["background"]["dark"] = "#314b60"
        with self.assertRaisesRegex(ValueError, "未恢复原始输入"):
            button_cases.verify_cases(cases, self.tokens, "dark", "#604474")

    def test_reject_new_field_with_same_inherited_color(self):
        cases = button_cases.make_cases(self.source, "dark", "#314B60")
        with self.assertRaisesRegex(ValueError, "改色未生效"):
            button_cases.verify_cases(cases, self.tokens, "dark", "#314B60")

    def test_reject_ineffective_color_or_leaks_in_resolved_values(self):
        cases = button_cases.make_cases(self.source, "light", "#b9def5")
        for path, value, error in (
            ("water.controls.button.background.light", "#e6ebef", "改色未生效"),
            ("water.controls.button.background.dark", "#b9def5", "其他解析值变化"),
            ("water.palette.light.button", "#b9def5", "其他解析值变化"),
            ("mist.controls.button.background.light", "#b9def5", "其他解析值变化"),
        ):
            with self.subTest(path=path):
                results = [resolve_theme(cases[stage], self.tokens) for stage in ("before", "after", "restored")]
                target = results[1]
                *groups, key = path.split(".")
                for group in groups:
                    target = target[group]
                target[key] = value
                with patch.object(button_cases, "resolve_theme", side_effect=results):
                    with self.assertRaisesRegex(ValueError, error):
                        button_cases.verify_cases(cases, self.tokens, "light", "#b9def5")

    def test_reject_incomplete_resolution_after_removal(self):
        cases = button_cases.make_cases(self.source, "dark", "#604474")
        results = [resolve_theme(cases[stage], self.tokens) for stage in ("before", "after", "restored")]
        results[2]["water"]["controls"]["button"]["background"]["dark"] = "#34404b"
        with patch.object(button_cases, "resolve_theme", side_effect=results):
            with self.assertRaisesRegex(ValueError, "未恢复全部解析值"):
                button_cases.verify_cases(cases, self.tokens, "dark", "#604474")

    def test_output_must_be_new_and_inside_build_but_outside_bundle(self):
        build = self.temp / "build"
        build.mkdir()
        (build / "link").symlink_to(self.temp, target_is_directory=True)
        with patch.object(button_cases, "BUILD", build):
            for path in (build, build / "bundle/new", self.temp / "new", build / "../new", build / "link/new"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    button_cases.generate(path)
            self.assertFalse((self.temp / "new").exists())
            self.assertFalse((build / "bundle").exists())
            existing = build / "existing"
            existing.mkdir()
            with self.assertRaises(FileExistsError):
                button_cases.generate(existing)
            self.assertEqual(list(existing.iterdir()), [])
