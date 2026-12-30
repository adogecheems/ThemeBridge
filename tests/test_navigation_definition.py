# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from pathlib import Path
import unittest

from themebridge.definition import resolve_theme
from themebridge.rules import parse_json

ROOT = Path(__file__).resolve().parents[1]


class NavigationDefinitionTests(unittest.TestCase):
    def setUp(self):
        self.data = parse_json((ROOT / "tests/fixtures/navigation.tbtheme").read_text())
        self.tokens = parse_json((ROOT / "tokens.json").read_text())
        self.defaults = self.data["defaults"]["controls"]["navigation"]
        self.wide = self.data["variants"]["wide"]["controls"]["navigation"]

    def resolve(self, variant="standard"):
        return resolve_theme(self.data, self.tokens)[variant]["controls"]["navigation"]

    def test_shared_value_and_per_orientation_override(self):
        before = deepcopy(self.data)
        self.assertEqual(self.resolve()["horizontal"]["values"]["gap"], 8)
        self.assertEqual(self.resolve("wide")["horizontal"]["values"]["gap"], 12)
        self.assertEqual(self.resolve("wide")["vertical"], self.resolve()["vertical"])
        self.assertEqual(self.data, before)
        self.defaults["gap"] = 9
        self.assertEqual(self.resolve()["horizontal"]["values"]["gap"], 9)
        self.assertEqual(self.resolve("wide")["vertical"]["values"]["gap"], 9)
        self.wide["vertical"] = {"gap": 0}
        self.assertEqual(self.resolve("wide")["vertical"]["values"]["gap"], 0)

    def test_sources_follow_final_references_and_variant_precedence(self):
        self.defaults.update(gap="@inset", horizontal={"inset": 5}, rowGap="@gap")
        self.wide.clear()
        self.wide.update(inset=7)
        row = self.resolve("wide")["horizontal"]
        self.assertEqual(row["values"]["rowGap"], 7)
        self.assertEqual(row["sources"]["rowGap"], [
            "defaults.controls.navigation.rowGap", "defaults.controls.navigation.gap",
            "variants.wide.controls.navigation.inset"])
        row["sources"]["rowGap"].clear()
        self.assertEqual(self.resolve()["horizontal"]["values"]["rowGap"], 5)
        self.assertEqual(self.resolve()["vertical"]["values"]["rowGap"], 6)

    def test_invalid_layer_even_if_hidden_in_another_variant(self):
        for field, value in (("gap", False), ("gap", 1.5), ("gap", -1), ("gap", "@bad"),
                             ("iconSize", 0), ("focusWidth", "@stroke"), ("base", "host"),
                             ("vertical", []), ("horizontal", {"label": 7}), ("menu", {})):
            with self.subTest(field=field, value=value):
                self.wide.clear()
                self.wide[field] = value
                with self.assertRaisesRegex(ValueError, "variants.wide.controls.navigation." + field):
                    self.resolve()

    def test_cycle_in_one_orientation(self):
        self.defaults["inset"] = "@gap"
        self.wide["horizontal"]["gap"] = "@inset"
        with self.assertRaisesRegex(ValueError, "循环引用.*gap.*inset.*整数"):
            self.resolve()

    def test_engine_cannot_silently_drop_author_values(self):
        with self.assertRaisesRegex(ValueError, "controls.navigation.*离线"):
            resolve_theme(self.data, self.tokens, explicit_controls=True)
