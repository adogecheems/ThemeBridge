# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the real bundle without writing into it or changing desktop settings."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import build


@unittest.skipUnless((build.TARGET / "builtins/adwaita.tbtheme").is_file(), "先构建主题包")
class BundleTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copytree(build.TARGET / "builtins", self.root / "builtins")
        for name in ("tokens.json", build.IMPORT_MARKER, "qt", "samples"):
            (self.root / name).symlink_to(build.TARGET / name)
        shutil.copytree(build.TARGET / "gtk-shared", self.root / "gtk-shared")
        for name in ("gtk3", "gtk4"):
            shutil.copytree(build.TARGET / name, self.root / name)
        self.themes = self.root / "themes"
        self.themes.mkdir()
        self.catalog = build.load_catalog(self.root)
        for name in self.catalog.themes:
            (self.themes / name).symlink_to(build.TARGET / "themes" / name)

    def test_missing_theme_rejected_at_build_and_deployment(self):
        from themebridge.core import validate
        validate(self.root)
        for style in self.catalog.styles:
            with self.subTest(style=style):
                name = self.catalog.theme_name("slate", True, style)
                link = self.themes / name
                link.unlink()
                try:
                    with self.assertRaisesRegex(FileNotFoundError, name):
                        build.verify(self.root)
                    with self.assertRaisesRegex(RuntimeError, name):
                        validate(self.root)
                finally:
                    link.symlink_to(build.TARGET / "themes" / name)

    def test_missing_press_module_rejected_before_application(self):
        from themebridge import core
        (self.root / build.GTK3_MODULE).unlink()
        self.assertEqual(core.framework_report(self.root)["gtk3"]["missing"], [build.GTK3_MODULE])
        with self.assertRaisesRegex(RuntimeError, build.GTK3_MODULE):
            core.validate(self.root)
        with self.assertRaisesRegex(SystemExit, build.GTK3_MODULE):
            build.verify(self.root)

    def test_missing_gtk4_runtime_rejected_before_application(self):
        from themebridge import core
        for name in (build.GTK4_MODULE, build.GTK4_LOADER):
            with self.subTest(path=name):
                path = self.root / name
                path.unlink()
                try:
                    report = core.framework_report(self.root)
                    for backend in ("gtk4", "libadwaita"):
                        self.assertEqual(report[backend]["missing"], [name])
                    with self.assertRaisesRegex(RuntimeError, name):
                        core.validate(self.root)
                    with self.assertRaisesRegex(SystemExit, name):
                        build.verify(self.root)
                finally:
                    shutil.copy2(build.TARGET / name, path)

    def test_optional_kirigami_distinguishes_absent_from_dangling_link(self):
        (self.root / "qt").unlink()
        shutil.copytree(build.TARGET / "qt", self.root / "qt", symlinks=True)
        plugin = self.root / build.KIRIGAMI_PLUGIN
        plugin.unlink(missing_ok=True)
        build.verify(self.root)
        plugin.parent.mkdir(parents=True, exist_ok=True)
        plugin.symlink_to("missing.so")
        with self.assertRaisesRegex(SystemExit, "损坏的 Kirigami"):
            build.verify(self.root)

    def test_shared_files_checked_before_deployment_and_reuse(self):
        from themebridge import core
        from themebridge.gtk_resources import REFERENCE
        theme = build.TARGET / "themes" / self.catalog.themes[0]
        ref = REFERENCE.match((theme / "gtk-3.0/gtk.css").read_text())
        shared = self.root / "gtk-shared"
        path = shared / ref[1]
        original = path.read_bytes()
        path.write_bytes(original + b" ")
        with self.assertRaisesRegex(RuntimeError, "共享样式损坏"):
            core.validate(self.root)
        path.write_bytes(original)
        (shared / "assets/check-symbolic.svg").unlink()
        with self.assertRaisesRegex(RuntimeError, "共享图片"):
            core.validate(self.root)

    def test_cache_key_includes_shared_files_and_rejects_foreign_links(self):
        from themebridge import theme_cache
        root = self.root / "copy"
        shutil.copytree(build.TARGET, root, symlinks=True)
        profile = self.catalog.profiles[self.catalog.default]
        key = theme_cache.source_key(root, profile)
        image = root / "gtk-shared/assets/check-symbolic.svg"
        image.write_bytes(image.read_bytes() + b" ")
        self.assertNotEqual(key, theme_cache.source_key(root, profile))
        link = root / "themes" / self.catalog.theme_name("blue", False, self.catalog.default) / "shared"
        link.unlink()
        link.symlink_to(build.TARGET / "gtk-shared")
        with self.assertRaisesRegex(RuntimeError, "共享资源入口"):
            theme_cache.source_key(root, profile)

    def test_changed_palette_or_set_of_builtins_requires_rebuild(self):
        from themebridge.core import validate
        path = self.root / "builtins/adwaita.tbtheme"
        original = path.read_bytes()
        data = json.loads(original)
        data["defaults"]["palette"]["dark"]["window"] = "#010203"
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(SystemExit, "adwaita.tbtheme"):
            build.verify(self.root)
        with self.assertRaisesRegex(RuntimeError, "设计参数"):
            validate(self.root)
        path.unlink()
        with self.assertRaisesRegex(SystemExit, "内置主题"):
            build.verify(self.root)
        with self.assertRaisesRegex(RuntimeError, "内置主题"):
            validate(self.root)
        path.write_bytes(original)
        shutil.copyfile(ROOT / "examples/paper.tbtheme", path.with_name("paper.tbtheme"))
        with self.assertRaisesRegex(SystemExit, "内置主题"):
            build.verify(self.root)
        with self.assertRaisesRegex(RuntimeError, "设计参数"):
            validate(self.root)

    def test_wrong_style_parameters_rejected(self):
        theme = self.themes / self.catalog.themes[-1]
        original = theme.readlink()
        theme.unlink()
        shutil.copytree(original, theme, symlinks=True)
        (theme / "gtk-4.0/tokens.css").write_text(":root { --wrong: 1px; }")
        with self.assertRaisesRegex(SystemExit, theme.name):
            build.verify(self.root)

    def test_old_engine_with_matching_tokens_cannot_apply_import(self):
        from themebridge import core
        from themebridge.packages import read_theme, register
        catalog = build.load_catalog(self.root)
        style = register(catalog, read_theme(ROOT / "examples/paper.tbtheme"))
        (self.root / build.IMPORT_MARKER).unlink()
        with patch.object(core, "CATALOG", catalog):
            with self.assertRaisesRegex(RuntimeError, "不支持导入"):
                core.validate(self.root, style)
        with self.assertRaisesRegex(SystemExit, build.IMPORT_MARKER):
            build.verify(self.root)
