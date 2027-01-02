# SPDX-License-Identifier: GPL-3.0-or-later
"""在无桌面的临时目录验证 GTK 资源规划与注册表分派。"""
from dataclasses import replace
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from themebridge import gtk_adapter as gtk
from themebridge.catalog import load_catalog
from themebridge.engines import GTK3_MODULE, GTK4_LOADER, GTK4_MODULE, REGISTRY
from themebridge.gtk_login import login_environment
from themebridge.packages import read_theme, register


ROOT = Path(__file__).resolve().parents[1]
GENERATOR = Path("/usr/lib/systemd/user-environment-generators/30-systemd-environment-d-generator")


class GtkAdapterTests(unittest.TestCase):
    def setUp(self):
        self.data = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.runtime = self.data / "themebridge"
        self.bundle = self.data / "bundle"
        self.builtins = load_catalog(ROOT)
        self.catalog = load_catalog(ROOT)
        self.style = register(self.catalog, read_theme(ROOT / "examples/harbor.tbtheme"))

    def deployment(self, style):
        name = self.catalog.theme_name("teal", True, style)
        return gtk.deployment(self.bundle, self.runtime, self.catalog, self.builtins, style, name)

    @unittest.skipUnless(GENERATOR.is_file(), "未安装 systemd 环境生成器")
    def test_login_only_adds_gtk3_and_preserves_existing_modules(self):
        folder = self.data / "environment.d"
        folder.mkdir()
        bundle = self.data / "应用 目录"
        (folder / "99-themebridge-gtk3.conf").write_text(login_environment(bundle))
        for modules in ("", "canberra-gtk-module:/home/user/my module.so"):
            with self.subTest(modules=modules):
                (folder / "80-existing.conf").write_text(
                    'GTK_MODULES="original"\n' + (f'GTK3_MODULES="{modules}"\n' if modules else ""))
                output = subprocess.check_output([GENERATOR], text=True, timeout=10,
                                                 env=dict(HOME=str(self.data), XDG_CONFIG_HOME=str(self.data)))
                env = dict(line.split("=", 1) for line in shlex.split(output) if line.startswith("GTK"))
                self.assertEqual(env["GTK_MODULES"], "original")
                self.assertEqual(env["GTK3_MODULES"], str(bundle / GTK3_MODULE) + (":" + modules if modules else ""))

    def test_press_module_only_used_by_normal_gtk3_preview(self):
        target = REGISTRY["gtk3"]
        with self.assertRaisesRegex(RuntimeError, "按住反馈"):
            gtk.preview_environment(self.bundle, target, "ThemeBridge-pink", False, False)
        self.assertEqual(gtk.preview_environment(self.bundle, target, "ThemeBridge-pink", True, True),
                         {"GTK_THEME": "HighContrastInverse"})
        with self.assertRaisesRegex(RuntimeError, "GTK 4 设置模块"):
            gtk.preview_environment(self.bundle, REGISTRY["gtk4"], "ThemeBridge-pink", False, False)
        for name in (GTK4_MODULE, GTK4_LOADER):
            path = self.bundle / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("模块")
        settings = gtk.preview_environment(self.bundle, REGISTRY["gtk4"], "ThemeBridge-pink", False, False)
        self.assertNotIn("GTK3_MODULES", settings)
        self.assertEqual(settings["GTK_THEME"], "ThemeBridge-pink")
        self.assertEqual(settings["GIO_EXTRA_MODULES"].split(":")[0], str((self.bundle / GTK4_LOADER).parent))
        self.assertEqual(gtk.preview_environment(self.bundle, REGISTRY["gtk4"], "ThemeBridge-pink", False, True),
                         {"GTK_THEME": "Default"})

    def test_private_resources_and_public_names_are_separate(self):
        standard = self.deployment("standard")
        self.assertFalse(standard.colors)
        self.assertEqual(standard.themes, ("ThemeBridge-standard-teal-dark",))
        self.assertIn("ThemeBridge-standard-blue/gtk-4.0/accent-widgets.css", standard.block)
        personal = self.deployment(self.style)
        self.assertEqual(len(set(personal.colors)), 18)
        self.assertIn(self.runtime.as_uri(), personal.block)
        self.assertNotIn(self.bundle.as_uri(), personal.block)
        self.assertEqual(personal.themes, (self.catalog.theme_name("teal", True, self.style),))
        with self.assertRaisesRegex(RuntimeError, "变体"):
            gtk.deployment(self.bundle, self.runtime, self.catalog, self.builtins,
                           self.style, standard.themes[0])
        self.assertEqual(list(self.data.iterdir()), [])

    def test_delayed_imports_resolve_after_retracting_the_public_name(self):
        bundle = self.data / "程序 包"
        (bundle / "gtk-shared").mkdir(parents=True)
        name = self.catalog.theme_name("green", True, "soft")
        state = dict(bundle=str(bundle), themes=[name])
        old = state.copy()
        gtk.plan_entry(state)
        gtk.prepare_entry(self.runtime, state)
        path, original, entry = next(gtk.links(self.data, self.runtime, old, state))
        self.assertEqual(original, bundle / "themes" / name)
        self.assertEqual(entry, self.runtime / "gtk" / name)
        for item in gtk.targets("refresh"):
            for sheet in item.paths(bundle, name):
                sheet.parent.mkdir(parents=True, exist_ok=True)
                sheet.write_text("/* 已加载 */")
        path.parent.mkdir()
        path.symlink_to(entry)
        gtk.check_entry(self.data, name, state)
        files = [p.relative_to(entry) for p in entry.rglob("*.css")]
        self.assertEqual(len(files), 4)
        pending = {file: (path / file).read_text() for file in files}
        with self.assertRaisesRegex(RuntimeError, "本地修改"):
            (path / files[0]).write_text("/* 外部修改 */")
            gtk.check_entry(self.data, name, state)
        path.unlink()
        for file, text in pending.items():
            self.assertEqual(text, f'@import url("{(original / file).as_uri()}");\n')
            self.assertTrue((original / file).is_file())

    def test_handoff_and_restore_plan_always_checks_unchanged_links(self):
        builtin = self.catalog.theme_name("teal", True, "enhanced")
        personal = self.catalog.theme_name("teal", False, self.style)
        old = dict(bundle=str(self.data / "previous"), themes=[personal, builtin])
        new = dict(bundle=str(self.bundle), themes=[personal, builtin])
        changes = list(gtk.links(self.data, self.runtime, old, new))
        self.assertIn((self.data / "themes" / personal, self.runtime / "themes" / personal,
                       self.runtime / "themes" / personal), changes)
        self.assertIn((self.data / "themes" / builtin, self.data / "previous/themes" / builtin,
                       self.bundle / "themes" / builtin), changes)
        self.assertTrue(all(target is None for _, _, target in gtk.links(self.data, self.runtime, new, None)))
        self.assertEqual(list(self.data.iterdir()), [])

    def test_registry_keeps_diagnostics_independent_of_preview(self):
        gtk4 = replace(REGISTRY["gtk4"], preview="", actions=("diagnose",))
        with patch.dict(REGISTRY, {"gtk4": gtk4}):
            self.assertIs(gtk.diagnostics()["4"], gtk4)
            command = gtk.diagnostic_command(gtk4, "ThemeBridge-blue", self.data, self.bundle)
            self.assertEqual(command[-1], self.data / "themes/ThemeBridge-blue/gtk-4.0/gtk.css")
            with self.assertRaisesRegex(RuntimeError, "不支持预览"):
                gtk.preview_command(gtk4, self.data)
        with self.assertRaisesRegex(RuntimeError, "GTK"):
            gtk.preview_command(REGISTRY["qt6"], self.data)
        with self.assertRaisesRegex(RuntimeError, "不支持预览"):
            gtk.preview_command(REGISTRY["libadwaita"], self.data)

    def test_missing_gtk_provider_never_uses_other_engines(self):
        with patch.dict(REGISTRY, {"qt5": REGISTRY["qt5"]}, clear=True):
            self.assertFalse(gtk.diagnostics())
            with self.assertRaisesRegex(RuntimeError, "GTK"):
                self.deployment("standard")
            with self.assertRaisesRegex(RuntimeError, "GTK"):
                gtk.generate(self.bundle, self.data, self.catalog, self.builtins, "blue", False, self.style)
        self.assertEqual(list(self.data.iterdir()), [])

    def test_stylesheet_keeps_external_rules_and_original_empty_file(self):
        css = gtk.css_path(self.data / "config")
        block = self.deployment("soft").block
        standalone = f'@import "{self.data}/themes/adw-gtk3/gtk-4.0/accent-widgets.css";'
        extra = '\n@import "personal.css";\n'
        for original in (None, "", standalone + extra):
            state = dict(block=block, css_existed=original is not None)
            applied = gtk.stylesheet(original, css, self.data, None, state)
            self.assertEqual(applied.count(block), 1)
            if original:
                self.assertIn("ThemeBridge paused", applied)
                self.assertTrue(applied.endswith(extra))
            self.assertEqual(gtk.stylesheet(applied, css, self.data, state, None), original)
        self.assertFalse(css.exists())

    def test_refresh_accepts_only_managed_choices_and_nonempty_stylesheets(self):
        name = self.catalog.theme_name("teal", True, "soft")
        state = dict(themes=[name], style="soft", last={"gtk-theme": name},
                     selection=self.catalog.selection("soft"))
        current = {"gtk-theme": name, "accent-color": "teal", "color-scheme": "prefer-dark"}
        self.assertIsNone(gtk.refresh(state, current | {"gtk-theme": "Adwaita"}, self.catalog, "soft"))
        pending = gtk.refresh(state, current, self.catalog, "soft")
        for item in gtk.targets("refresh"):
            for entry in item.paths(self.data, name):
                entry.parent.mkdir(parents=True, exist_ok=True)
                entry.write_text("/* loaded */")
        gtk.check_entry(self.data, name)
        self.assertEqual(pending.updated(state, self.runtime, self.catalog, Path.read_text), state)
        changed = gtk.refresh(state, current | {"accent-color": "red"}, self.catalog, "soft")
        self.assertEqual(changed.updated(state, self.runtime, self.catalog, Path.read_text)["themes"],
                         ["ThemeBridge-soft-red-dark"])
        (self.data / "themes" / name / "gtk-4.0/gtk.css").write_text("")
        with self.assertRaisesRegex(RuntimeError, "主题文件不完整"):
            gtk.check_entry(self.data, name)
