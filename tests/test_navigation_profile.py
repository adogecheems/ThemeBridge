# SPDX-License-Identifier: GPL-3.0-or-later
"""隔离窗口中的导航参数与主题求值相同。"""
from hashlib import sha256
import json
from pathlib import Path
import unittest

from themebridge.navigation import LENGTHS, ORIENTATIONS
from themebridge.navigation_states import STATES
from tools.visual import navigation_profile as nav

FIXTURE = Path(__file__).parent / "fixtures/navigation.tbtheme"


class ProfileTest(unittest.TestCase):
    def setUp(self):
        self.theme = nav.read_theme(FIXTURE)
        self.options = dict(navigation=dict(theme=self.theme, variant="standard"), native=False,
                            accent="blue", scheme="default", high_contrast=False)

    def test_runtime_is_deterministic(self):
        profile = nav.profile(self.theme)
        raw, digest = nav.runtime(self.options)
        self.assertEqual(json.loads(raw), profile)
        self.assertEqual(sha256(raw.encode()).hexdigest(), digest)
        self.assertEqual(nav.runtime(dict(self.options, framework="qt5")), (raw, digest))
        self.assertEqual(profile["version"], 1)
        for name in ORIENTATIONS:
            row = profile[name]
            self.assertEqual(set(row["values"]), set(LENGTHS))
            self.assertEqual(set(row["states"]), set(STATES))
            for state in row["states"].values():
                self.assertEqual(set(state), {"fill", "text", "border", "focus"})

    def test_two_foregrounds_preserve_old_wire_format_when_identical(self):
        node = self.theme["defaults"]["controls"]["navigation"]
        original = nav.profile(self.theme)
        for field in ("icon", "text"):
            node["states"] = {"selected": {field: "#6a228d"}}
            changed = nav.profile(self.theme)
            self.assertEqual(changed["version"], 2)
            for orientation in ORIENTATIONS:
                for state, paint in changed[orientation]["states"].items():
                    before = original[orientation]["states"][state]
                    expected = dict(before, icon=before["text"])
                    if "selected" in state:
                        expected[field] = "#6a228d"
                    self.assertEqual(paint, expected)
            self.assertEqual(nav.profile(self.theme, high_contrast=True)["version"], 1)
        node["states"] = {"focus": dict(text="#113355", icon="#113355")}
        self.assertEqual(nav.profile(self.theme)["version"], 1)

    def test_row_metrics(self):
        self.assertEqual(nav.settings_layout(self.theme, "standard")["actionHeight"], 54)
        soft = nav.read_theme(FIXTURE.with_name("settings.tbtheme"))
        for name in ("standard", "wide"):
            self.assertEqual(nav.settings_layout(soft, name),
                             dict(version=2, actionHeight=60, controlHeight=40, actionPadding=14,
                                  barHeight=46, columnSpacing=0, groupTitleHeight=36, comboWidth=144,
                                  spinWidth=136, spinStepWidth=33, indicatorSize=20,
                                  buttonPadding=17, buttonPaddingY=4,
                                  actionSpacing=12, buttonSpacing=6))

    def test_form_paint_depends_on_the_theme_and_system_contrast(self):
        options = dict(self.options, navigation=dict(theme=nav.read_theme(FIXTURE.with_name("settings.tbtheme")),
                                                     variant="standard"))
        layout = nav.runtime_layout(options)
        paint = layout.pop("paint")
        self.assertEqual(layout, nav.settings_layout(**options["navigation"]))
        self.assertEqual(paint["window"], "#fafafb")
        self.assertEqual(paint["card"], "#ffffff")
        self.assertEqual((paint["radius"], paint["cardRadius"], paint["stroke"]), (9, 12, 1))
        self.assertEqual(nav.runtime_layout(dict(options, scheme="prefer-dark"))["paint"]["window"], "#222226")
        for scheme, paper, ink in (("default", "#ffffff", "#000000"), ("prefer-dark", "#000000", "#ffffff")):
            contrast = nav.runtime_layout(dict(options, high_contrast=True, scheme=scheme))["paint"]
            self.assertEqual([contrast[k] for k in ("window", "card", "button", "onAccent")], [paper] * 4)
            self.assertEqual([contrast[k] for k in ("text", "border", "accent")], [ink] * 3)
            self.assertEqual(contrast["stroke"], 2)
        with self.assertRaises(ValueError):
            nav.runtime_layout(dict(options, native=True))

    def test_selection_color_follows_theme_or_system_before_contrast(self):
        layout = nav.runtime_layout(self.options)
        self.assertEqual(nav.selection_color(self.options, layout), "#3584e4")
        self.assertNotEqual(layout["paint"]["accent"], "#3584e4")
        palette = self.theme["defaults"]["palette"]
        palette["light"].update(accent="#256388", ink="#175675")
        palette["dark"].update(accent="#93cbee", ink="#99cfea")
        for scheme, fill, contrast in (("default", "#256388", "#000000"),
                                       ("prefer-dark", "#93cbee", "#ffffff")):
            for high in (True, False):
                options = dict(self.options, high_contrast=high, scheme=scheme)
                self.assertEqual(nav.selection_color(options, nav.runtime_layout(options)),
                                 contrast if high else fill)

    def test_one_field(self):
        standard = nav.profile(self.theme)
        wide = nav.profile(self.theme, "wide")
        self.assertEqual(standard["horizontal"]["values"]["gap"], 8)
        self.assertEqual(wide["horizontal"]["values"]["gap"], 12)
        standard["horizontal"]["values"]["gap"] = 12
        self.assertEqual(standard, wide)

    def test_state_override_and_accessibility(self):
        self.theme["defaults"]["controls"]["navigation"]["states"] = {"pressed": {"fill": "#123456"}}
        dark = dict(self.options, scheme="prefer-dark")
        raw, _ = nav.runtime(dark)
        states = json.loads(raw)["vertical"]["states"]
        self.assertEqual(states["selected+pressed"]["fill"], "#123456")
        self.assertNotEqual(states["normal"]["fill"], "#123456")
        high, _ = nav.runtime(dict(dark, high_contrast=True))
        self.assertNotIn("#123456", high)
        self.assertEqual(json.loads(high)["horizontal"]["states"]["normal"]["fill"], "#000000")

    def test_never_override_native_or_infer_missing_rules(self):
        with self.assertRaisesRegex(ValueError, "原生"):
            nav.runtime(dict(self.options, native=True))
        with self.assertRaisesRegex(ValueError, "未定义变体"):
            nav.profile(self.theme, "unknown")
        self.theme["variants"].pop("wide")
        del self.theme["defaults"]["controls"]["navigation"]
        with self.assertRaisesRegex(ValueError, "未声明"):
            nav.runtime(self.options)
