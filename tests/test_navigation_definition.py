# SPDX-License-Identifier: GPL-3.0-or-later
from copy import deepcopy
from pathlib import Path
import unittest

from themebridge.catalog import Catalog
from themebridge.definition import resolve_theme
from themebridge.navigation_runtime import compile_navigation, compile_settings
from themebridge.packages import register
from themebridge.rules import validate_profile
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

    def test_import_preserves_resolved_overrides_and_dynamic_colors(self):
        self.defaults.update(inset=4, rowGap="@inset", states={
            "selected": {"text": "@ink", "icon": "#adeefe"}, "hover": {"fill": "#58abcd"}})
        self.wide.update(states={"focus+selected": {"icon": "@window"}})
        catalog = Catalog(self.tokens)
        register(catalog, self.data)
        for key, resolved in resolve_theme(self.data, self.tokens).items():
            profile = catalog.selection("user-navigation-" + key)["profile"]
            validate_profile(profile)
            nav = profile["controls"]["navigation"]
            self.assertEqual(nav["vertical"]["rowGap"], 4)
            self.assertEqual(nav["horizontal"]["gap"], 12 if key == "wide" else 8)
            self.assertEqual(nav["states"]["selected+hover"]["fill"], "#58abcd")
            self.assertNotIn("sources", str(profile))
            for accent in self.tokens["accents"].values():
                for mode in ("light", "dark"):
                    for contrast in (True, False):
                        for compile_rule in (compile_navigation, compile_settings):
                            args = accent, mode, contrast
                            self.assertEqual(compile_rule(profile, *args), compile_rule(resolved, *args))

    def test_invalid_deployment_never_reuses_author_syntax(self):
        catalog = Catalog(self.tokens)
        name = register(catalog, self.data)
        for key, value in (("horizontal", {"gap": "@inset"}), ("vertical", {"gap": False}),
                           ("states", {"selected": {"text": "@missing"}}),
                           ("states", {"hover+selected": {"icon": "#ffffff"}}),
                           ("states", {"focus": {}}), ("states", []), ("base", "adwaita-1")):
            profile = catalog.selection(name)["profile"]
            navigation = profile["controls"]["navigation"]
            if key in ("horizontal", "vertical"):
                navigation[key].update(value)
            else:
                navigation[key] = value
            with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, "controls.navigation"):
                validate_profile(profile)

    def test_copy_and_explicit_dimensions_match_and_deleting_restores_inheritance(self):
        original = resolve_theme(self.data, self.tokens, explicit_controls=True)
        self.data.update(id="copied", name="副本")
        self.defaults.clear()
        for orientation in ("horizontal", "vertical"):
            self.defaults[orientation] = original["standard"]["controls"]["navigation"][orientation]
        self.assertEqual(resolve_theme(self.data, self.tokens, explicit_controls=True), original)
        del self.wide["horizontal"]
        reset = resolve_theme(self.data, self.tokens, explicit_controls=True)
        self.assertEqual(reset["wide"]["controls"], reset["standard"]["controls"])
        self.assertNotEqual(original["wide"]["controls"], reset["wide"]["controls"])
