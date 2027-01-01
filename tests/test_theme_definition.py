# SPDX-License-Identifier: GPL-3.0-or-later
"""版本 2 的继承、字段诊断和解析结果隔离。"""
from copy import deepcopy
from pathlib import Path
import re
import unittest

from themebridge.rules import parse_json
from themebridge.definition import resolve_theme

ROOT = Path(__file__).resolve().parents[1]
DELETE = object()


class ThemeDefinitionTests(unittest.TestCase):
    def setUp(self):
        self.tokens = parse_json((ROOT / "tokens.json").read_text(encoding="utf-8"))
        self.palette = {
            "light": dict(window="#fafafa", base="#ffffff", view="#eeeeee", text="#222222",
                          muted="#555555", button="#d0d0d0", border="#888888"),
            "dark": dict(window="#151515", base="#282828", view="#181818", text="#ffffff",
                         muted="#aaaaaa", button="#303030", border="#555555"),
        }
        self.defaults = {"palette": self.palette}
        self.variant = {"name": "紧凑"}
        self.data = dict(format="ThemeBridge", version=2, id="sample", name="样例", defaults=self.defaults,
                         variants={"plain": {"name": "普通"}, "compact": self.variant})

    def check_errors(self, cases, prefix=""):
        for field, value in cases:
            path = prefix + field
            with self.subTest(path=path, value=value):
                data = deepcopy(self.data)
                *groups, key = path.split(".")
                target = data
                for group in groups:
                    target = target.setdefault(group, {})
                if value is DELETE:
                    del target[key]
                else:
                    target[key] = value
                with self.assertRaisesRegex(ValueError, re.escape(path)):
                    resolve_theme(data, self.tokens)

    def test_minimal_variants_keep_ids_order_and_optional_fields(self):
        result = resolve_theme(self.data, self.tokens)
        self.assertEqual(list(result), ["plain", "compact"])
        self.assertEqual(result["plain"], {
            "name": "普通", "metrics": self.tokens["metrics"], "mix": self.tokens["mix"],
            "palette": self.palette,
            "controls": {"button": {"background": {"light": "#d0d0d0", "dark": "#303030"}}},
        })
        self.data.update(id="adwaita", name="Adwaita")
        self.assertEqual(resolve_theme(self.data, self.tokens), result)

    def test_sparse_overrides_inherit_across_both_layers(self):
        self.defaults.update(metrics={"radius": 8, "cardRadius": 14}, mix={"hover": 0, "selected": 36},
                             drawingStyle="future-style")
        self.variant.update(description="较小的圆角", metrics={"radius": 4}, mix={"selected": 100},
                            palette={"dark": {"window": "#aAbbCC"}}, drawingStyle="standard")
        result = resolve_theme(self.data, self.tokens)
        self.assertEqual(result["plain"]["drawingStyle"], "future-style")
        compact = result["compact"]
        self.assertEqual(compact["drawingStyle"], "standard")
        self.assertEqual(compact["description"], "较小的圆角")
        self.assertEqual(compact["metrics"], self.tokens["metrics"] | {"radius": 4, "cardRadius": 14})
        self.assertEqual(compact["mix"], self.tokens["mix"] | {"hover": 0, "selected": 100})
        self.assertEqual(compact["palette"], self.palette | {"dark": self.palette["dark"] | {"window": "#aAbbCC"}})

    def test_control_inheritance_uses_each_modes_final_palette(self):
        self.defaults["controls"] = {"button": {"background": {"dark": "#334455"}}}
        self.variant["palette"] = {"light": {"button": "#ffffff"}, "dark": {"button": "#000000"}}
        before = resolve_theme(self.data, self.tokens)
        self.assertEqual(before["compact"]["controls"]["button"]["background"],
                         {"light": "#ffffff", "dark": "#334455"})
        background = {"light": "#abcdef", "dark": "#123456"}
        self.variant["controls"] = {"button": {"background": background}}
        result = resolve_theme(self.data, self.tokens)
        expected = deepcopy(before)
        expected["compact"]["controls"]["button"]["background"] = background.copy()
        self.assertEqual(result, expected)
        del background["dark"]
        expected["compact"]["controls"]["button"]["background"]["dark"] = "#334455"
        self.assertEqual(resolve_theme(self.data, self.tokens), expected)
        del background["light"]
        self.assertEqual(resolve_theme(self.data, self.tokens), before)

    def test_fixed_accents_can_be_added_together_or_inherited_per_field(self):
        fixed = {"light": {"accent": "#123456", "ink": "#234567"},
                 "dark": {"accent": "#456789", "ink": "#56789a"}}
        self.variant["palette"] = fixed
        result = resolve_theme(self.data, self.tokens)
        self.assertEqual(result["plain"]["palette"], self.palette)
        for mode, colors in fixed.items():
            self.assertEqual(result["compact"]["palette"][mode], self.palette[mode] | colors)
            self.palette[mode].update(colors)
        self.variant["palette"] = {"light": {"ink": "#102030"}}
        compact = resolve_theme(self.data, self.tokens)["compact"]
        self.assertEqual(compact["palette"]["light"], self.palette["light"] | {"ink": "#102030"})
        self.assertEqual(compact["palette"]["dark"], self.palette["dark"])

    def test_inputs_and_variants_are_independent(self):
        self.defaults["controls"] = {"button": {"background": {"light": "#eeeeee"}}}
        data, tokens = deepcopy(self.data), deepcopy(self.tokens)
        result = resolve_theme(self.data, self.tokens)
        other = deepcopy(result["compact"])
        plain = result["plain"]
        for group in ("metrics", "mix"):
            plain[group].clear()
        plain["palette"]["dark"].clear()
        plain["controls"]["button"]["background"].clear()
        self.assertEqual(result["compact"], other)
        self.assertEqual(self.data, data)
        self.assertEqual(self.tokens, tokens)

    def test_lighting_inherits_modes_independently_without_materializing_palette(self):
        gradient = dict(direction="down", **{"from": "#abcdef", "to": "#123456"}, opacity=85)
        shadow = dict(x=1, y=-3, blur=4, color="#765432", opacity=25)
        self.defaults["controls"] = {
            "button": {"gradient": {"light": gradient, "dark": gradient}, "outerShadow": {"light": shadow}},
            "entry": {"innerShadow": {"dark": shadow}},
        }
        self.variant["controls"] = {"button": {"gradient": {"light": dict(gradient, direction="left")}}}
        result = resolve_theme(self.data, self.tokens, explicit_controls=True)
        compact = result["compact"]["controls"]
        self.assertEqual(compact["button"]["gradient"]["light"], dict(gradient, direction="left"))
        self.assertEqual(compact["button"]["gradient"]["dark"], gradient)
        self.assertNotIn("background", compact["button"])
        compact["button"]["outerShadow"]["light"]["x"] = -2
        self.assertEqual(compact["entry"]["innerShadow"]["dark"], shadow)
        self.assertEqual(result["plain"]["controls"], self.defaults["controls"])
        self.assertEqual(shadow["x"], 1)

    def test_lighting_reports_bad_defaults_even_when_replaced(self):
        shadow = dict(x=-8, y=8, blur=12, color="#123456", opacity=100)
        self.defaults["controls"] = {"entry": {"innerShadow": {"light": shadow}}}
        self.variant["controls"] = deepcopy(self.defaults["controls"])
        self.check_errors([("x", -9), ("y", 9), ("blur", -1), ("blur", 13), ("opacity", 101),
                           ("opacity", False), ("color", "#ff000000"), ("color", DELETE), ("unknown", 0)],
                          "defaults.controls.entry.innerShadow.light.")
        self.check_errors([("button.gradient", {}), ("button.gradient.light", []),
                           ("entry.innerShadow.dark", None)], "variants.plain.controls.")

    def test_transition_inherits_per_control_and_preserves_explicit_zero(self):
        self.defaults["controls"] = {"button": {"transition": 2000}, "switch": {"transition": 75}}
        self.variant["controls"] = {"button": {"transition": 0}}
        result = resolve_theme(self.data, self.tokens, explicit_controls=True)
        self.assertEqual(result["plain"]["controls"], self.defaults["controls"])
        self.assertEqual(result["compact"]["controls"],
                         {"button": {"transition": 0}, "switch": {"transition": 75}})
        self.check_errors([("button.transition", -1), ("switch.transition", 2001), ("button.transition", True),
                           ("switch.transition", 150.0), ("button.transition", None),
                           ("entry.transition", 20)], "defaults.controls.")

    def test_old_layout_reports_unsupported_version_first(self):
        self.data["palette"] = self.data.pop("defaults")["palette"]
        self.data["version"] = 1
        with self.assertRaisesRegex(ValueError, "version.*不受支持"):
            resolve_theme(self.data, self.tokens)

    def test_inclusive_limits(self):
        self.data.update(id="a" * 32, name="样" * 40)
        variants = {f"v{i}": {"name": str(i)} for i in range(12)}
        self.data["variants"] = variants
        variants["v0"].update(description="字" * 240,
                              metrics=dict(radius=128, cardRadius=256, controlHeight=256, barHeight=256))
        variants["v1"]["metrics"] = dict(radius=4, cardRadius=4, controlHeight=26, barHeight=26)
        result = resolve_theme(self.data, self.tokens)
        self.assertEqual(list(result), list(variants))
        for key in ("v0", "v1"):
            self.assertEqual(result[key]["metrics"], variants[key]["metrics"])

    def test_required_fields_and_identity(self):
        self.check_errors((field, DELETE) for field in self.data)
        self.check_errors([
            ("format", "Other"), ("version", 2.0), ("version", True), ("version", "2"),
            ("id", "../file"), ("id", "a" * 33), ("name", " 样例"), ("name", "a" * 41),
            ("palette", self.palette), ("defaults", []), ("defaults.name", "多余"),
            ("defaults.palette", DELETE), ("defaults.palette.light", DELETE),
            ("defaults.palette.dark.text", DELETE), ("variants", None), ("variants", {}),
            ("variants", {f"v{i}": {"name": str(i)} for i in range(13)}),
            ("variants.bad--id", {"name": "非法"}), ("variants.compact", []),
            ("variants.compact.name", DELETE), ("variants.compact.name", "普通"),
            ("variants.compact.name", "含\n换行"), ("variants.compact.description", "字" * 241),
        ])

    def test_invalid_overrides_report_their_full_paths(self):
        for prefix in ("defaults.", "variants.compact."):
            self.check_errors([
                ("css", "body {}"), ("drawingStyle", "../unsafe"), ("drawingStyle", None),
                ("metrics", None), ("metrics.radius", 4.0), ("metrics.radius", 3),
                ("metrics.controlHeight", 25), ("metrics.barHeight", 257), ("metrics.typo", 1),
                ("mix", []), ("mix.hover", False), ("mix.hover", -1), ("mix.selected", 101),
                ("palette", []), ("palette.extra", {}), ("palette.dark", None),
                ("palette.light.button", "#123456\n"), ("palette.dark.unknown", "#000000"),
                ("controls", []), ("controls.entry", {}), ("controls.button", None),
                ("controls.button.hover", {}), ("controls.button.background", "#ffffff"),
                ("controls.button.background.dim", "#ffffff"), ("controls.button.background.light", "#fff"),
                ("controls.button.background.dark", None), ("controls.button.background.light", "#ffffffff"),
            ], prefix)

    def test_incomplete_fixed_accent_identifies_missing_mode_and_role(self):
        self.variant["palette"] = {"light": {"accent": "#123456", "ink": "#123456"}}
        with self.assertRaisesRegex(ValueError, r"variants\.compact\.palette\.dark\.accent"):
            resolve_theme(self.data, self.tokens)
        self.palette["light"].update(self.variant["palette"]["light"])
        self.palette["dark"]["accent"] = "#112233"
        with self.assertRaisesRegex(ValueError, r"defaults\.palette\.dark\.ink"):
            resolve_theme(self.data, self.tokens)

    def test_validate_combinations_after_inheritance(self):
        self.defaults["metrics"] = {"radius": 13, "cardRadius": 18, "controlHeight": 36, "barHeight": 44}
        self.check_errors([("metrics.cardRadius", 12), ("metrics.radius", 19),
                           ("metrics.controlHeight", 45), ("metrics.barHeight", 35)], "variants.compact.")
        self.variant["metrics"] = {"radius": 17}
        self.check_errors([("metrics.controlHeight", 33)], "variants.compact.")

    def test_invalid_defaults_cannot_be_hidden_by_every_variant(self):
        self.data["variants"] = {"compact": self.variant}
        self.variant.update(drawingStyle="standard", metrics={"radius": 4}, mix={"hover": 0},
                            palette={"dark": {"text": "#ffffff"}},
                            controls={"button": {"background": {"light": "#ffffff"}}})
        self.defaults["metrics"] = {"cardRadius": 12}
        self.check_errors([("drawingStyle", ""), ("metrics.radius", 13), ("mix.hover", 101),
                           ("palette.dark.text", "red"), ("controls.button.background.light", False)],
                          "defaults.")
