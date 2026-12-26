"""Contract between the build tools and runtime. No display or session required."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from themebridge.catalog import Catalog, load_catalog

ROOT = Path(__file__).resolve().parents[1]


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.base = load_catalog(ROOT)

    def test_every_name_has_exactly_one_meaning(self):
        self.assertEqual(len(self.base.themes), len(self.base.styles) * len(self.base.tokens["accents"]) * 2)
        for name in self.base.themes:
            style, accent, dark = self.base.identify(name)
            self.assertEqual(name, self.base.theme_name(accent, dark, style))
        self.assertEqual(self.base.theme_name("pink", True), "ThemeBridge-pink-dark")
        self.assertIsNone(self.base.identify("ThemeBridge-unknown-pink-dark"))

    def test_adwaita_standard_keeps_native_sizes_and_softens_color(self):
        self.assertEqual(self.base.families["Adwaita"]["standard"], "标准")
        standard = self.base.resolve("standard")
        enhanced = self.base.resolve("enhanced")
        self.assertEqual(standard["metrics"], enhanced["metrics"])
        self.assertEqual(standard["mix"]["surface"], 0)
        self.assertLess(standard["mix"]["selected"], enhanced["mix"]["selected"])
        self.assertEqual(self.base.identify("ThemeBridge-standard-teal-dark"), ("standard", "teal", True))
        self.assertEqual(self.base.identify("ThemeBridge-teal-dark"), ("enhanced", "teal", True))

    def test_retired_styles_are_no_longer_selectable(self):
        self.assertNotIn("Studio", self.base.families)
        for style in ("compact", "studio-clean", "studio-ink"):
            with self.subTest(style=style):
                self.assertNotIn(style, self.base.styles)
                self.assertIsNone(self.base.identify(f"ThemeBridge-{style}-blue"))

    def test_an_unseen_style_only_needs_overrides(self):
        styles = deepcopy(self.base.styles)
        styles["demo-2"] = dict(name="Demo", description="Test", metrics={"radius": 6}, mix={})
        catalog = Catalog(self.base.tokens, styles)
        name = catalog.theme_name("purple", False, "demo-2")
        self.assertEqual(catalog.identify(name), ("demo-2", "purple", False))
        tokens = catalog.resolve("demo-2")
        self.assertEqual(tokens["metrics"]["radius"], 6)
        self.assertEqual(tokens["mix"], self.base.tokens["mix"])
        tokens["metrics"]["radius"] = 0
        self.assertEqual(catalog.resolve("demo-2")["metrics"]["radius"], 6)

    def test_families_are_not_part_of_the_deployed_identity(self):
        data = deepcopy(self.base.styles)
        data["soft"].update(family="Custom", variant="A")
        catalog = Catalog(self.base.tokens, data)
        self.assertEqual(catalog.families["Custom"], {"soft": "A"})
        self.assertEqual(catalog.themes, self.base.themes)
        data["standard"].update(family="Custom", variant="A")
        with self.assertRaisesRegex(ValueError, "同名变体"):
            Catalog(self.base.tokens, data)

    def test_reject_unsafe_ids_and_unknown_fields(self):
        for key, patch in (("../blue", {}), ("invalid key", {}), ("new", {"metrics": {"typo": 1}}),
                           ("foo", {"mix": {"hover": -1}}), ("bar", {"name": ""})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                styles = dict(self.base.styles)
                styles[key] = {**styles[self.base.default], **patch}
                Catalog(self.base.tokens, styles)
        with self.assertRaises(ValueError):
            self.base.theme_name("purple", True, "not-registered")

    def test_duplicate_definition_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "tokens.json").write_bytes((ROOT / "tokens.json").read_bytes())
            (folder / "styles.json").write_text('{"enhanced":{}, "enhanced":{}}')
            with self.assertRaisesRegex(ValueError, "重复"):
                load_catalog(folder)
