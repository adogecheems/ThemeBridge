# SPDX-License-Identifier: GPL-3.0-or-later
"""核对湖畔三阶段主题输入和部署结果，并注入改色失效和无关字段变化。"""
from copy import deepcopy
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

from themebridge.rules import parse_json
from themebridge.definition import resolve_theme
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

    def deploy_case(self, source, overrides):
        # 六份输入共用标识。每次使用独立主题库和部署目录，避免复用上个阶段的文件。
        home = source.parent
        style = "user-lakeside-water"
        defaults = self.source["defaults"]
        shared = dict(version=2, palette=defaults["palette"],
                      metrics=self.tokens["metrics"] | defaults["metrics"],
                      mix=self.tokens["mix"] | defaults["mix"])
        expected = dict(shared, style=style, controls={"button": {"background": overrides}})
        with patch.dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / "config"),
                        XDG_DATA_HOME=str(home / "data"), XDG_CACHE_HOME=str(home / "cache"),
                        GSETTINGS_BACKEND="memory"):
            from themebridge import core

            catalog = deepcopy(core.BUILTINS)
            with patch.object(core, "CATALOG", catalog), patch.object(core, "theme_name", catalog.theme_name):
                mist = core.import_theme(source)
                self.assertEqual(mist, "user-lakeside-mist")
                self.assertEqual(catalog.profiles[style], expected)
                core.reload_themes()
                core.check_engine(core.BUNDLE, style)
                self.assertEqual(catalog.profiles[mist], dict(shared, style=mist, controls=defaults["controls"]))
                self.assertEqual(catalog.profiles[style], expected)
                folders = {mode: core.prepare_theme(core.BUNDLE, home / "data", "teal", mode == "dark", style)
                           for mode in ("light", "dark")}

        for folder in folders.values():
            self.assertEqual(parse_json((folder / "themebridge.json").read_text()), expected)
        return folders, self.check_gtk(folders, expected)

    def check_gtk(self, folders, expected):
        tokens = (folders["light"] / "gtk-4.0/tokens.css").read_text()
        self.assertEqual((folders["dark"] / "gtk-4.0/tokens.css").read_text(), tokens)
        self.assertIn('@import url("profile.css");', tokens)
        profile = (folders["light"] / "gtk-4.0/profile.css").read_text()
        self.assertEqual((folders["dark"] / "gtk-4.0/profile.css").read_text(), profile)
        # 个人入口指向随程序分发的共享模板，核对最终规则及归属。
        ref = re.fullmatch(r'@import url\("(file:///[^"]+)"\);\s*', profile)
        self.assertIsNotNone(ref)
        sheet = Path(unquote(urlsplit(ref[1]).path))
        self.assertEqual(sheet.parent, ROOT / "build/bundle/gtk-shared")
        profile = sheet.read_text()
        self.assertRegex(profile, r"entry:not\(\.flat\)[^{]*\{\s*background-color: var\(--tb-button\);")
        selected, hover = expected["mix"]["selected"], expected["mix"]["selectedHover"]
        self.assertIn(f"--themebridge-gtk-token-selected: {selected}%;", tokens)
        self.assertIn(f"--themebridge-gtk-token-selected-hover: {hover}%;", tokens)
        overrides = expected["controls"]["button"]["background"]
        _, light, dark = tokens.split("prefers-color-scheme: ")
        sheets = {}
        for mode, gtk4 in (("light", light), ("dark", dark)):
            self.assertTrue(gtk4.startswith(mode + ")"))
            css3 = (folders[mode] / "gtk-3.0/gtk.css").read_text()
            sheets[mode] = (css3, gtk4)
            _, gtk3 = css3.split("/* ThemeBridge GTK 3 profile */")
            if mode == "dark":
                for folder in folders.values():
                    self.assertTrue((folder / "gtk-3.0/gtk-dark.css").read_text().endswith(gtk3))
            entry = expected["palette"][mode]["button"]
            self.assertRegex(gtk3, r"entry:not\(\.flat\)[^{]*\{\s*background-color: " + entry + ";")
            self.assertIn(f"--tb-button: {entry};", gtk4)
            self.assertIn(f"@define-color tb_selected alpha(@accent_bg_color, {selected / 100});", gtk3)
            self.assertIn(f"@define-color tb_selected_hover alpha(@accent_bg_color, {hover / 100});", gtk3)
            # 排除与输入框共用底色的规则，只检查独立的普通文字按钮。
            for toolkit, css in (("GTK 3", gtk3), ("GTK 4", gtk4)):
                colors = re.findall(r"button\.text-button[^\n{]*:not\(\.suggested-action\)"
                                    r"[^\n{]*:not\(\.toggle\)[^\n{]*\{ background-color: (#[0-9a-fA-F]{6});", css)
                self.assertEqual(colors, [overrides[mode]] if mode in overrides else [], f"{toolkit} {mode}")
        return sheets

    @unittest.skipUnless((ROOT / "build/bundle/themes").is_dir(), "请先构建主题包")
    def test_import_and_deploy_button_cases(self):
        output = self.temp / "cases"
        button_cases.generate(output)
        # 浅色继承色板时不应写入显式覆盖，深色删除变体覆盖后仍有主题默认值。
        for mode, other, initial, color in (
            ("light", "dark", {"dark": "#314b60"}, "#b9def5"),
            ("dark", "light", {"light": "#b9def5", "dark": "#314b60"}, "#604474"),
        ):
            with self.subTest(mode=mode):
                group = output / mode
                before, old_css = self.deploy_case(group / "before" / SAMPLE.name, initial)
                _, new_css = self.deploy_case(group / "after" / SAMPLE.name, initial | {mode: color})
                restored, _ = self.deploy_case(group / "restored" / SAMPLE.name, initial)
                self.assertEqual(old_css[other], new_css[other])
                for scheme, folder in before.items():
                    files = {p.relative_to(folder) for p in folder.rglob("*") if p.is_file()}
                    recovered = restored[scheme]
                    self.assertEqual(files, {p.relative_to(recovered) for p in recovered.rglob("*") if p.is_file()})
                    for name in sorted(files):
                        self.assertEqual((folder / name).read_bytes(), (recovered / name).read_bytes(), name)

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
