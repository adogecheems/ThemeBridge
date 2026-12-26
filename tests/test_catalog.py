"""Contract between the build tools and runtime. No display or session required."""
import json
import shutil
from pathlib import Path
import tempfile
import unittest

from themebridge.catalog import load_catalog
from themebridge.packages import read_theme, save_theme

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

    def test_adwaita_variants_have_distinct_shapes_and_tints(self):
        self.assertEqual(self.base.families["Adwaita"]["standard"], "标准")
        standard = self.base.resolve("standard")
        enhanced = self.base.resolve("enhanced")
        soft = self.base.resolve("soft")
        self.assertEqual(enhanced["metrics"], self.base.tokens["metrics"])
        for name in ("controlHeight", "barHeight"):
            self.assertEqual(standard["metrics"][name], enhanced["metrics"][name])
            self.assertGreaterEqual(soft["metrics"][name] - enhanced["metrics"][name], 8)
        for name in ("radius", "cardRadius"):
            self.assertLess(standard["metrics"][name], enhanced["metrics"][name])
            self.assertLess(enhanced["metrics"][name], soft["metrics"][name])
        self.assertEqual(standard["mix"]["surface"], 0)
        self.assertEqual(standard["mix"]["selectedText"], 0)
        for name in ("surface", "selected", "selectedHover", "selectedText"):
            self.assertLess(standard["mix"][name], soft["mix"][name])
            self.assertLess(soft["mix"][name], enhanced["mix"][name])
        for variant in (standard, enhanced, soft):
            mix = variant["mix"]
            self.assertLess(mix["hover"], mix["selected"])
            self.assertLess(mix["selected"], mix["selectedHover"])
        self.assertEqual(self.base.identify("ThemeBridge-standard-teal-dark"), ("standard", "teal", True))
        self.assertEqual(self.base.identify("ThemeBridge-teal-dark"), ("enhanced", "teal", True))

    def test_retired_styles_are_no_longer_selectable(self):
        self.assertNotIn("Studio", self.base.families)
        for style in ("compact", "studio-clean", "studio-ink"):
            with self.subTest(style=style):
                self.assertNotIn(style, self.base.styles)
                self.assertIsNone(self.base.identify(f"ThemeBridge-{style}-blue"))

    def fixture(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copyfile(ROOT / "tokens.json", root / "tokens.json")
        shutil.copytree(ROOT / "builtins", root / "builtins")
        return root, root / "builtins/adwaita.tbtheme"

    def test_adwaita_is_a_portable_theme(self):
        root, adwaita = self.fixture()
        data = read_theme(adwaita)
        self.assertEqual(list(data["variants"]), ["standard", "enhanced", "soft"])
        self.assertEqual(self.base.default, "enhanced")
        library = root / "personal"
        with self.assertRaisesRegex(ValueError, "名称已存在"):
            save_theme(self.base, library, adwaita)
        self.assertFalse(library.exists())
        source = root / "copy.tbtheme"
        source.write_text(json.dumps({**data, "id": "copy", "name": "个人副本"}))
        catalog, first = save_theme(self.base, library, source)
        self.assertEqual(first, "user-copy-standard")
        for key in data["variants"]:
            imported = "user-copy-" + key
            self.assertEqual(catalog.resolve(imported), self.base.resolve(key))
            self.assertEqual(catalog.profiles[imported], {**self.base.profiles[key], "style": imported})
            self.assertEqual(catalog.profiles[key]["palette"], data["palette"])
            self.assertNotIn(imported, self.base.styles)

    def test_add_builtin_with_its_own_palette_and_sparse_overrides(self):
        root, _ = self.fixture()
        data = read_theme(ROOT / "examples/harbor.tbtheme")
        data["variants"] = {"standard": {"name": "标准", "metrics": {"radius": 6}}}
        (root / "builtins/harbor.tbtheme").write_text(json.dumps(data))
        catalog = load_catalog(root)
        style = "harbor-standard"
        self.assertEqual(catalog.families["海港"], {style: "标准"})
        self.assertEqual(catalog.profiles[style]["palette"], data["palette"])
        self.assertEqual(catalog.identify("ThemeBridge-harbor-standard-purple"), (style, "purple", False))
        tokens = catalog.resolve(style)
        self.assertEqual(tokens["metrics"]["radius"], 6)
        self.assertEqual(tokens["mix"], self.base.tokens["mix"])
        tokens["metrics"]["radius"] = 0
        self.assertEqual(catalog.resolve(style)["metrics"]["radius"], 6)

    def test_display_names_are_not_part_of_the_deployed_identity(self):
        root, path = self.fixture()
        data = read_theme(path)
        data["name"] = "新名称"
        data["variants"]["soft"]["name"] = "宽松"
        path.write_text(json.dumps(data))
        catalog = load_catalog(root)
        self.assertEqual(catalog.families["新名称"]["soft"], "宽松")
        self.assertEqual(catalog.themes, self.base.themes)
        data["variants"]["standard"]["name"] = "宽松"
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "同名变体"):
            load_catalog(root)

    def test_reject_unsafe_ids_and_unknown_fields(self):
        root, path = self.fixture()
        data = read_theme(path)
        for key, patch in (("../blue", {}), ("invalid key", {}), ("user", {}), ("user-x", {}),
                           ("new", {"metrics": {"typo": 1}}), ("foo", {"mix": {"hover": -1}}),
                           ("bar", {"name": ""}), ("extra", {"family": "Adwaita"})):
            with self.subTest(key=key), self.assertRaises(ValueError):
                variants = {**data["variants"], key: {"name": "测试", **patch}}
                path.write_text(json.dumps({**data, "variants": variants}))
                load_catalog(root)
        with self.assertRaises(ValueError):
            self.base.theme_name("purple", True, "not-registered")

    def test_invalid_builtins_fail_instead_of_being_skipped(self):
        root, path = self.fixture()
        data = read_theme(path)
        path.write_text('{"name":"A", "name":"B"}')
        with self.assertRaisesRegex(ValueError, "重复"):
            load_catalog(root)
        path.write_text(json.dumps({**data, "id": "other"}))
        with self.assertRaisesRegex(ValueError, "文件名"):
            load_catalog(root)
        path.write_text(json.dumps({**data, "palette": {}}))
        with self.assertRaisesRegex(ValueError, "palette"):
            load_catalog(root)
        del data["variants"]["enhanced"]
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "默认变体"):
            load_catalog(root)
        path.unlink()
        with self.assertRaisesRegex(ValueError, "默认变体"):
            load_catalog(root)
