# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared token compiler tests. No GUI or installed themes required."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from themebridge.catalog import Catalog
from themebridge.packages import read_theme, register
from themebridge.custom_gtk import render_tokens, suggested_color
from tools import tokens


class TokenTests(unittest.TestCase):
    def setUp(self):
        self.adwaita = read_theme(ROOT / "builtins/adwaita.tbtheme")
        self.data = json.loads((ROOT / "tokens.json").read_text(encoding="utf-8"))

    def catalog(self):
        catalog = Catalog(self.data)
        register(catalog, self.adwaita, builtin=True)
        return catalog

    def test_engine_inputs_are_current(self):
        self.assertEqual(tokens.generate(ROOT, check=True), [])

    def test_form_marks_are_compiled_from_the_same_geometry(self):
        with patch.dict(tokens.visual.FORM_MARK, stroke=2.25, tick=((4, 9), (9, 14), (16, 6))):
            cpp = tokens.render(self.catalog())[tokens.QT / "tokens.h"]
        self.assertIn("formMarkStroke = 2.25;", cpp)
        self.assertIn("formTick[] = {{4, 9}, {9, 14}, {16, 6}};", cpp)
        self.assertIn("formDash[] = {{5, 10}, {15, 10}};", cpp)

    def test_every_accent_has_light_and_dark_ink(self):
        rendered = tokens.render(self.catalog())
        sass = rendered[tokens.GTK / "sass/_accent.scss.in"]
        cpp = rendered[tokens.QT / "tokens.h"]
        for name, color in self.data["accents"].items():
            roles = [color[k] for k in ("fill", "light", "dark")]
            self.assertIn(f"'{name}': ({', '.join(roles)})", sass)
            rgb = ", ".join("0x" + v[1:] for v in roles)
            self.assertIn(f'{{"{name}", {rgb}}}', cpp)

    def test_primary_button_preserves_dark_accents_and_limits_luminance(self):
        def channel(c):
            value = c / 255
            return value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4

        self.assertEqual(suggested_color("#000000"), "#000000")
        self.assertEqual(suggested_color("#9141ac"), "#9141ac")
        self.assertEqual(suggested_color("#2190a4"), "#187080")
        sass = tokens.render_sass(self.data)
        for name, preset in self.data["accents"].items():
            self.assertIn(f"'{name}': {suggested_color(preset['fill'])},", sass)
        for fill in ["#ffffff", "#ffff00", *(p["fill"] for p in self.data["accents"].values())]:
            rgb = bytes.fromhex(suggested_color(fill)[1:])
            # Check the lightest state, including rounding of the white overlay.
            hover = [(9 * c + 255 + 5) // 10 for c in rgb]
            y = sum(w * channel(c) for c, w in zip(hover, (.2126, .7152, .0722)))
            self.assertGreaterEqual(1.05 / (y + .05), 4.5, fill)

    def test_custom_values_reach_all_backends(self):
        # Leave these values inherited in the fixture, independent of Adwaita's overrides.
        self.adwaita["variants"][Catalog.default] = {"name": "测试"}
        self.data["metrics"].update(radius=8, cardRadius=11, controlHeight=36, barHeight=48)
        self.data["mix"].update(surface=6, hover=12, selected=23)
        rendered = tokens.render(self.catalog())
        sass = rendered[tokens.GTK / "sass/_accent.scss.in"]
        cpp = rendered[tokens.QT / "tokens.h"]
        css = rendered[tokens.GTK / "theme-light/gtk4/tokens.css"]
        self.assertIn("$selected: 23;", sass)
        self.assertIn("$control-height: 36px;", sass)
        self.assertIn(f'{{"{Catalog.default}", 8, 11, 36, 48, 6, 12, 23,', cpp)
        self.assertIn("--themebridge-gtk-token-control-height: 36px;", css)
        self.assertIn("--themebridge-gtk-token-bar-height: 48px;", css)
        self.assertIn("--themebridge-gtk-token-selected: 23%;", css)
        self.assertIn("--themebridge-gtk-token-card-radius: 11px;", css)

    def test_runtime_style_table_uses_catalog_identity(self):
        # Overlapping, hyphenated names cannot use a prefix match.
        for key, radius in (("sample", 7), ("sample-dense", 5)):
            self.adwaita["variants"][key] = dict(name=key, metrics={"radius": radius}, mix={"hover": 19})
        catalog = self.catalog()
        cpp = tokens.render(catalog)[tokens.QT / "tokens.h"]
        self.assertTrue(cpp.split("Style styles[] = {")[1].lstrip().startswith('{"standard",'))
        for style in catalog.styles:
            profile = catalog.resolve(style)
            values = [profile[group][role] for group, roles in
                      (("metrics", tokens.METRICS), ("mix", tokens.MIX)) for role in roles]
            marker = '{"' + style + '", ' + ", ".join(map(str, values)) + ","
            table = cpp.split(marker, 1)[1].split("},", 1)[0]
            item = catalog.styles[style]
            self.assertIn(f'"{item["theme_id"]}", "{item["variant_id"]}",', table)
            self.assertNotIn("ThemeBridge-", cpp)
            css = render_tokens(catalog.profiles[style])
            self.assertIn(f'--themebridge-gtk-token-radius: {profile["metrics"]["radius"]}px;', css)
            self.assertIn(f'--themebridge-gtk-token-hover: {profile["mix"]["hover"]}%;', css)

    def test_both_palettes_reach_the_engines_and_fixed_accents_are_optional(self):
        self.adwaita["defaults"]["palette"]["light"]["window"] = "#abcdef"
        self.adwaita["defaults"]["palette"]["dark"]["window"] = "#123456"
        catalog = self.catalog()
        harbor = read_theme(ROOT / "examples/harbor.tbtheme")
        harbor["defaults"]["palette"]["light"]["accent"] = "#000000"
        style = register(catalog, harbor, builtin=True)
        rendered = tokens.render(catalog)
        css = rendered[tokens.GTK / "theme-light/gtk4/tokens.css"]
        cpp = rendered[tokens.QT / "tokens.h"]
        for color in ("#abcdef", "#123456"):
            self.assertIn(f"--window-bg-color: {color};", css)
        self.assertNotIn("--accent-bg-color:", css)
        for key in (catalog.default, style):
            entry = cpp.split("Style styles[] = {")[1].split('{"' + key + '", ', 1)[1].split('\n    {"', 1)[0]
            for mode in ("light", "dark"):
                palette = catalog.profiles[key]["palette"][mode]
                roles = ("window", "base", "view", "text", "muted", "button", "border")
                values = ["0x" + palette[role][1:] for role in roles]
                if key == style:
                    values.extend(("true", "0x" + palette["accent"][1:], "0x" + palette["ink"][1:]))
                self.assertIn("{" + ", ".join(values) + "}", entry)

    def test_per_mode_button_override_reaches_both_engines_without_changing_palette(self):
        self.adwaita["defaults"]["controls"] = {"button": {"background": {"light": "#123abc"}}}
        standard = self.adwaita["variants"]["standard"]
        standard["controls"] = {"button": {"background": {"light": "#000000"}}}
        catalog = self.catalog()
        rendered = tokens.render(catalog)
        cpp = rendered[tokens.QT / "tokens.h"]
        self.assertEqual(cpp.count(", false, 0, 0, 0x000000}"), 1)
        self.assertEqual(cpp.count(", false, 0, 0, 0x123abc}"), 2)
        css = rendered[tokens.GTK / "theme-light/gtk4/tokens.css"]
        self.assertIn("background-color: #000000", css)
        self.assertIn("prefers-contrast: no-preference", css)
        self.assertNotIn("prefers-color-scheme: dark", css)
        self.assertNotIn("entry", css)
        self.assertNotIn("--tb-button:", css)
        self.assertEqual(catalog.profiles["standard"]["palette"], self.adwaita["defaults"]["palette"])
        fixed = read_theme(ROOT / "examples/harbor.tbtheme")
        fixed["variants"]["swell"]["controls"] = {"button": {"background": {"dark": "#ffffff"}}}
        register(catalog, fixed, builtin=True)
        self.assertIn(", true, 0x087f81, 0x7ee1d4, 0xffffff}", tokens.render_qt(catalog))

    def test_invalid_data_rejected(self):
        for path, value in [(("accents", "pink", "fill"), "#ffooo0"),
                            (("accents", "blue", "dark"), "#abc"),
                            (("mix", "selectedHover"), 101), (("mix", "hover"), False),
                            (("metrics", "controlHeight"), 4), (("metrics", "radius"), 129)]:
            with self.subTest(path=path):
                data = deepcopy(self.data)
                node = data
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = value
                with self.assertRaises(ValueError):
                    tokens.render_sass(data)

    def test_check_detects_stale_inputs_without_overwriting(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tokens.json").write_text(json.dumps(self.data))
            (root / "builtins").mkdir()
            (root / "builtins/adwaita.tbtheme").write_text(json.dumps(self.adwaita))
            for relative in tokens.render(self.catalog()):
                (root / relative).parent.mkdir(parents=True, exist_ok=True)
            tokens.generate(root)
            self.assertEqual(tokens.generate(root), [])
            target = tokens.QT / "tokens.h"
            (root / target).write_text("manual change")
            self.assertEqual(tokens.generate(root, check=True), [target])
            self.assertEqual((root / target).read_text(), "manual change")
            self.assertEqual(tokens.generate(root), [target])
            self.assertEqual(tokens.generate(root, check=True), [])


if __name__ == "__main__":
    unittest.main()
