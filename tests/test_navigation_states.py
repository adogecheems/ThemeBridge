# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from pathlib import Path
import unittest

from themebridge.definition import resolve_theme
from themebridge.navigation_states import STATES, evaluate, replay
from themebridge.rules import parse_json

ROOT = Path(__file__).resolve().parents[1]


class NavigationStatesTests(unittest.TestCase):
    def setUp(self):
        self.data = parse_json((ROOT / "tests/fixtures/navigation.tbtheme").read_text())
        self.tokens = parse_json((ROOT / "tokens.json").read_text())
        self.blue = self.tokens["accents"]["blue"]
        self.defaults = self.data["defaults"]["controls"]["navigation"]
        self.wide = self.data["variants"]["wide"]["controls"]["navigation"]

    def resolve(self, name="standard"):
        variant = resolve_theme(self.data, self.tokens)[name]
        return variant, variant["controls"]["navigation"]["horizontal"]

    def test_icon_and_label_overrides_are_independent(self):
        variant, row = self.resolve()
        before = evaluate(row, variant, self.blue, "selected+focus")
        self.defaults["states"] = {"selected": {"icon": "@ink"}, "focus": {"text": "#983812"}}
        variant, row = self.resolve()
        both = evaluate(row, variant, self.blue, "selected+focus")
        self.assertEqual(both["values"], dict(before["values"], text="#983812", icon=self.blue["light"]))
        self.assertEqual(both["sources"]["icon"][0], "defaults.controls.navigation.states.selected.icon")
        self.assertTrue(both["visible"]["icon"])
        for state, key in (("selected", "text"), ("focus", "icon")):
            colors = evaluate(row, variant, self.blue, state)
            self.assertNotIn("controls.navigation", colors["sources"][key][0])
        contrast = evaluate(row, variant, self.blue, "selected+focus", high_contrast=True)
        self.assertEqual(contrast["values"]["icon"], contrast["values"]["text"])
        for color in ("#fff", "red", "@host", None):
            self.defaults["states"] = {"selected": {"icon": color}}
            with self.assertRaisesRegex(ValueError, "states.selected.icon"):
                self.resolve()

    def test_change_only_pressed_fill(self):
        variant, row = self.resolve()
        before = {state: evaluate(row, variant, self.blue, state) for state in STATES}
        self.defaults["states"] = {"pressed": {"fill": "#516272"}}
        variant, row = self.resolve()
        self.assertEqual(len(before), 18)
        for state, expected in before.items():
            with self.subTest(state=state):
                if "pressed" in state:
                    expected["values"]["fill"] = "#516272"
                    expected["sources"]["fill"] = ["defaults.controls.navigation.states.pressed.fill"]
                self.assertEqual(evaluate(row, variant, self.blue, state), expected)

    def test_variant_and_specificity_apply_by_field(self):
        self.defaults["states"] = {"pressed": {"border": "@ink", "text": "#123456"},
                                   "selected+pressed": {"text": "@button"}}
        self.wide.update(stroke=1, states={"pressed": {"text": "@view"}})
        self.data["variants"]["wide"]["palette"] = {"dark": {"button": "#030201"}}
        original = deepcopy(self.data)
        variant, row = self.resolve("wide")
        self.assertEqual(self.data, original)
        other = variant["controls"]["navigation"]["vertical"]
        result = evaluate(row, variant, self.blue, "pressed+focus+selected", mode="dark")
        self.assertEqual(result["state"], "selected+pressed+focus")
        self.assertEqual(result["values"]["border"], self.blue["dark"])
        self.assertEqual(result["values"]["text"], "#030201")
        self.assertTrue(all(result["visible"].values()))
        self.assertEqual(result["sources"]["text"], [
            "defaults.controls.navigation.states.selected+pressed.text", "palette.dark.button"])
        self.assertEqual(result, evaluate(other, variant, self.blue, result["state"], mode="dark"))
        result["sources"]["border"].clear()
        row["states"]["pressed"]["sources"]["text"].clear()
        self.assertEqual(evaluate(other, variant, self.blue, "pressed")["sources"]["text"],
                         ["variants.wide.controls.navigation.states.pressed.text", "palette.light.view"])
        self.assertTrue(row["states"][result["state"]]["sources"]["border"])

    def test_conflict_is_not_decided_by_order(self):
        self.defaults["states"] = {"selected": {"fill": "#123456"}}
        rules = self.wide["states"] = {"hover": {"fill": "@window"}}
        with self.assertRaisesRegex(ValueError, r"variants.wide.*hover.fill.*defaults.*selected.fill.*selected\+hover.fill"):
            self.resolve()
        rules["hover+selected"] = {"fill": "@ink"}
        variant, row = self.resolve("wide")
        result = evaluate(row, variant, self.blue, "selected+hover+focus")
        self.assertEqual(result["values"]["fill"], self.blue["light"])
        self.assertEqual(result["sources"]["fill"][0], "variants.wide.controls.navigation.states.hover+selected.fill")

    def test_invalid_rules_rejected_even_in_unused_variant(self):
        for patch in (False, {"unknown": {}}, {"hover+pressed": {"fill": "@base"}},
                      {"selected+selected": {"text": "@text"}}, {"inactive+focus": {"focus": "@ink"}},
                      {"disabled+pressed": {"fill": "#abcdef"}}, {"hover": {"unknown": "@text"}},
                      {"hover": {"text": "@host"}}, {"pressed": {"fill": False}}, {"focus": {}},
                      {"selected+focus": {"fill": "@ink"}, "focus+selected": {"text": "@view"}}):
            with self.subTest(patch=patch):
                self.wide["states"] = patch
                with self.assertRaisesRegex(ValueError, "variants.wide.controls.navigation.states"):
                    self.resolve()
        self.wide.clear()
        self.wide["vertical"] = {"states": {}}
        with self.assertRaisesRegex(ValueError, "vertical.states"):
            self.resolve()

    def test_fixed_accent_and_mixed_colors(self):
        for palette in self.data["defaults"]["palette"].values():
            palette.update(window="#ffffff", accent="#000000", ink="#223344")
        self.defaults["states"] = {"normal": {"fill": "@accent"}}
        self.data["defaults"]["mix"] = dict(hover=10, selected=30, selectedHover=40)
        variant, row = self.resolve()
        for state, color in (("normal", "#000000"), ("hover", "#e6e6e6"), ("pressed", "#cccccc"),
                             ("selected", "#b3b3b3"), ("selected+hover", "#999999"),
                             ("selected+pressed", "#808080")):
            with self.subTest(state=state):
                result = evaluate(row, variant, self.blue, state)
                self.assertEqual(result["values"]["fill"], color)
                self.assertEqual(result["sources"]["focus"], ["palette.light.ink"])
                self.assertFalse(result["visible"]["border"])
        with self.assertRaisesRegex(ValueError, "state"):
            evaluate(row, variant, self.blue, "disabled+hover")

    def test_contrast_ignores_custom_and_accent_colors(self):
        self.defaults["states"] = {"focus": {"fill": "#ab1234", "focus": "#ab1234"}}
        variant, row = self.resolve()
        for mode in ("light", "dark"):
            for state in STATES:
                with self.subTest(mode=mode, state=state):
                    result = evaluate(row, variant, self.blue, state, mode=mode, high_contrast=True)
                    self.assertEqual(result["visible"]["focus"], "focus" in state)
                    self.assertNotEqual(result["values"]["fill"], result["values"]["focus"])
                    for key, value in result["values"].items():
                        self.assertRegex(value, r"^#([0-9a-f]{2})\1\1$")
                        self.assertIn("highContrast", result["sources"][key][0])

    def test_cancel_and_release_outside_do_not_select(self):
        for event in ("leave", "disable", "cancel", "deactivate", "blur"):
            with self.subTest(event=event):
                frames = replay(["enter", "press", event, "release", "enable", "activate", "enter"])
                self.assertFalse(any(frame["activated"] for frame in frames))
                self.assertEqual(frames[-1]["state"], "hover")
        frames = replay(["press", "enter", "release"])
        self.assertFalse(frames[-1]["activated"])

    def test_keyboard_press_and_pointer_release_are_distinct(self):
        frames = replay("key-down key-up keyboard key-down release key-up key-down pointer key-up".split())
        self.assertEqual([frame["state"] for frame in frames], [
            "normal", "normal", "focus", "pressed+focus", "pressed+focus", "selected+focus",
            "selected+pressed+focus", "selected", "selected"])
        self.assertEqual([i for i, f in enumerate(frames) if f["activated"]], [5])
        for event in ("disable", "deactivate", "blur", "cancel"):
            with self.subTest(event=event):
                frames = replay(["keyboard", "key-down", event, "key-up"], selected=True)
                self.assertFalse(frames[-1]["activated"])
                self.assertTrue(frames[-1]["state"].startswith("selected"))

    def test_focus_and_selection_survive_independently(self):
        events = ("keyboard pointer enter press leave enter release keyboard deactivate activate "
                  "pointer press release leave keyboard disable deactivate activate enable").split()
        frames = replay(events)
        self.assertEqual([frame["state"] for frame in frames], [
            "focus", "normal", "hover", "pressed", "normal", "pressed", "selected+hover",
            "selected+hover+focus", "selected+inactive", "selected+hover+focus", "selected+hover",
            "selected+pressed", "selected+hover", "selected", "selected+focus", "selected+disabled",
            "selected+disabled+inactive", "selected+disabled", "selected"])
        self.assertEqual([i for i, f in enumerate(frames) if f["activated"]], [6, 12])
        self.assertFalse(any(f["activated"] for f in replay(["disable", "enter", "press", "release"])))
        with self.assertRaisesRegex(ValueError, r"events\[1\]"):
            replay(["enter", "tap"])
