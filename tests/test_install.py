# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise deployment and GNOME preference changes inside disposable user homes."""
import json
from itertools import product
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


class InstallTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(home), "GSETTINGS_BACKEND": "memory",
            **{f"XDG_{k}_HOME": str(home / k.lower()) for k in ("DATA", "CONFIG", "STATE", "CACHE")},
        }))
        self.enterContext(patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]))
        from themebridge import core, install

        # GIO caches its first backend process-wide. Refuse to touch a non-memory
        # backend even if another suite initialized GIO before this one.
        self.assertEqual(core.Gio.SettingsBackend.get_default().__gtype__.name,
                         "GMemorySettingsBackend")
        self.install = install
        self.core = core
        self.desktop = core.Desktop()
        self.addCleanup(self.desktop.write, self.desktop.explicit())
        self.addCleanup(self.desktop.a11y.reset, "high-contrast")
        self.app = install.Installation(self.desktop)
        self.assertEqual(self.app.data, home / "data")
        self.assertEqual(self.app.config, home / "config")
        self.bundle = home / "fixture"
        self.enterContext(patch.object(install, "BUNDLE", self.bundle))
        self.enterContext(patch.object(install, "ROOT", self.bundle))
        self.put(self.bundle / "tokens.json", json.dumps(core.TOKENS))
        self.put(self.bundle / "styles.json", json.dumps(core.STYLES))
        for name in ("qmldir", "Theme/qmldir", "Button.qml"):
            self.put(self.bundle / "qt/qml/QtAdwaita" / name)
        self.put(self.bundle / "bin/themebridge")
        self.put(self.bundle / "assets" / (install.APP_ID + ".svg"))
        for style, accent, dark in product(core.STYLES, core.ACCENTS, (False, True)):
            files = core.components(self.bundle, accent, dark, style)
            for path in files.values():
                self.put(path)
            for framework in ("gtk3", "gtk4"):
                self.put(files[framework].parent / "gtk-dark.css")
            for name in ("accent-widgets.css", "libadwaita.css", "libadwaita-tweaks.css", "tokens.css"):
                self.put(files["gtk4"].parent / name)

    @staticmethod
    def put(path, text="fixture"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())

    def snapshot(self):
        # Include contents, file modes, link destinations and explicit settings.
        files = {}
        for root in (self.app.data, self.app.config):
            for path in root.rglob("*"):
                if path.is_symlink():
                    files[path] = path.readlink()
                elif path.is_file():
                    files[path] = (path.read_bytes(), path.stat().st_mode)
        return self.desktop.explicit(), files

    def test_install_reapply_restore(self):
        self.desktop.write({"gtk-theme": "Previous", "accent-color": "green"})
        before = self.snapshot()
        self.assertEqual(self.app.apply("pink", "prefer-dark"), "ThemeBridge-pink-dark")
        self.assertTrue(self.app.installed)
        self.assertEqual(self.desktop.current(), {"accent-color": "pink", "color-scheme": "prefer-dark",
                                                 "gtk-theme": "ThemeBridge-pink-dark"})
        self.assertEqual(len(self.core.THEMES), 18 * len(self.core.STYLES))
        for name in self.core.THEMES:
            link = self.app.data / "themes" / name
            self.assertEqual(link.readlink(), self.app.runtime / "themes" / name)
            self.assertTrue((link / "gtk-3.0/gtk.css").is_file())
        self.assertIn("QT_STYLE_OVERRIDE=QtAdwaita", self.app.environment.read_text())
        self.assertIn("QT_QUICK_CONTROLS_STYLE=QtAdwaita", self.app.environment.read_text())
        self.assertIn(str(self.app.executable), self.app.launcher.read_text())
        self.assertIn("watch", self.app.autostart.read_text())
        self.assertEqual(self.app.apply("teal", "prefer-light", auto=False), "ThemeBridge-teal")
        self.assertFalse(self.app.autostart.exists())
        self.assertEqual(self.app.css.read_text().count(self.app.css_block()), 1)
        self.assertTrue(self.app.restore())
        self.assertFalse(self.app.installed)
        self.assertFalse(self.app.restore())
        self.assertEqual(self.snapshot(), before)

    def test_source_install_and_reapply_from_installed_manager(self):
        # A source build has the launcher outside the bundle. Subsequent edits
        # through the installed app read the tree which is about to be replaced.
        source = self.bundle.parent / "source"
        self.put(source / "themebridge/__init__.py")
        for directory in ("assets", "bin"):
            (self.bundle / directory).rename(source / directory)
        before = self.snapshot()
        with patch.object(self.install, "ROOT", source):
            self.app.apply("teal")
        with patch.object(self.install, "ROOT", self.app.runtime), \
                patch.object(self.install, "BUNDLE", self.app.runtime):
            self.app.apply("purple", "prefer-dark")
            self.assertTrue(self.app.executable.exists())
            self.assertTrue((self.app.runtime / "themebridge/__init__.py").is_file())
            self.app.restore()
        self.assertEqual(self.snapshot(), before)

    def test_upgrade_from_retired_variants(self):
        self.desktop.write({"gtk-theme": "Previous", "accent-color": "green"})
        before = self.snapshot()
        for style in ("compact", "studio-clean", "studio-ink"):
            with self.subTest(style=style):
                self.app.apply("pink", "prefer-dark")
                # Recreate the previous release's managed links and GTK 4 import.
                old = self.app.state()
                name = f"ThemeBridge-{style}-pink-dark"
                blue = f"ThemeBridge-{style}-blue"
                for theme in (name, blue):
                    target = self.app.runtime / "themes" / theme
                    self.put(target / "gtk-3.0/gtk.css")
                    self.put(target / "gtk-4.0/accent-widgets.css")
                    (self.app.data / "themes" / theme).symlink_to(target)
                old.update(style=style, files=self.install.manifest(self.app.runtime))
                old["last"]["gtk-theme"] = name
                old["block"] = old["block"].replace("ThemeBridge-blue", blue)
                self.put(self.app.css, old["block"])
                self.put(self.app.marker, json.dumps(old))
                self.desktop.write({"gtk-theme": name})

                self.assertEqual(self.app.apply(), "ThemeBridge-pink-dark")
                self.assertEqual(self.desktop.current(), {"gtk-theme": "ThemeBridge-pink-dark",
                                                         "accent-color": "pink", "color-scheme": "prefer-dark"})
                self.assertEqual(self.app.css.read_text(), self.app.css_block())
                self.assertEqual({p.name for p in (self.app.data / "themes").iterdir()}, set(self.core.THEMES))
                self.assertTrue(self.app.restore())
                self.assertEqual(self.snapshot(), before)

    def test_css_migration_preserves_other_rules_and_later_edits(self):
        original = self.install.OLD_IMPORT + "\n/* 用户样式 */\r\nbutton { color: blue; }\r\n"
        self.put(self.app.css, original)
        self.app.css.chmod(0o640)
        self.app.apply()
        self.assertNotIn(self.install.OLD_IMPORT, self.app.css.read_text())
        self.assertIn("用户样式", self.app.css.read_text())
        more = "label { color: red; }\n"
        with self.app.css.open("ab") as f:
            f.write(more.encode())
        self.app.apply()
        self.app.restore()
        self.assertEqual(self.app.css.read_bytes(), (original + more).encode())
        self.assertEqual(self.app.css.stat().st_mode & 0o777, 0o640)

    def test_switch_style_sync_and_restore(self):
        self.put(self.app.css, "/* existing */")
        original = self.snapshot()
        self.app.apply("pink", "prefer-dark")
        with patch.object(self.install, "BUNDLE", self.app.runtime), \
                patch.object(self.install, "ROOT", self.app.runtime), \
                patch("shutil.copytree", side_effect=AssertionError("unnecessary copy")):
            for style in self.core.STYLES:
                self.app.apply(style=style)
                self.assertIn(self.app.css_block(style), self.app.css.read_text())
                self.assertEqual(self.app.css.read_text().count("/* ThemeBridge begin */"), 1)
                self.desktop.write({"accent-color": "green", "color-scheme": "default"})
                self.assertTrue(self.app.sync())
                self.assertEqual(self.desktop.current()["gtk-theme"],
                                 self.core.theme_name("green", False, style))
                self.app.apply("pink", "prefer-dark")
                self.assertEqual(self.desktop.current()["gtk-theme"],
                                 self.core.theme_name("pink", True, style))
        self.app.restore()
        self.assertEqual(original, self.snapshot())

    def test_legacy_import_line_endings(self):
        for ending in ("", "\n", "\r\n"):
            with self.subTest(ending=ending):
                original = self.install.OLD_IMPORT + ending
                self.put(self.app.css, original)
                self.app.apply()
                self.assertNotIn(self.install.OLD_IMPORT, self.app.css.read_text())
                self.app.restore()
                self.assertEqual(self.app.css.read_bytes(), original.encode())

    def test_empty_css_remains_present(self):
        self.put(self.app.css, "")
        self.app.apply()
        self.app.restore()
        self.assertEqual(self.app.css.read_bytes(), b"")

    def test_sync_and_manual_user_choices(self):
        self.assertFalse(self.app.sync())
        self.app.apply("pink", "prefer-dark")
        self.assertFalse(self.app.sync())
        self.desktop.write({"accent-color": "purple", "color-scheme": "default"})
        self.assertTrue(self.app.sync())
        self.assertEqual(self.desktop.current()["gtk-theme"], "ThemeBridge-purple")
        self.assertFalse(self.app.sync())
        self.desktop.write({"gtk-theme": "Manual", "accent-color": "red"})
        self.assertFalse(self.app.sync())
        chosen = self.desktop.explicit()
        self.app.restore()
        self.assertEqual(self.desktop.explicit(), chosen)

    def test_sync_rejects_foreign_theme_and_invalid_installation(self):
        self.app.apply("teal")
        self.desktop.write({"accent-color": "purple"})
        link = self.app.data / "themes/ThemeBridge-purple"
        target = link.readlink()
        other = self.bundle / "foreign-theme"
        self.put(other / "gtk-3.0/gtk.css")
        self.put(other / "gtk-4.0/gtk.css")
        link.unlink()
        link.symlink_to(other)
        before = self.snapshot()
        with self.assertRaises(RuntimeError):
            self.app.sync()
        self.assertEqual(self.snapshot(), before)
        link.unlink()
        link.symlink_to(target)
        state = self.app.state()
        state["config"] = str(self.bundle / "other-config")
        self.put(self.app.marker, json.dumps(state))
        before = self.snapshot()
        with self.assertRaises(RuntimeError):
            self.app.sync()
        self.assertEqual(self.snapshot(), before)

    def test_high_contrast_suspends_changes(self):
        self.desktop.a11y.set_boolean("high-contrast", True)
        before = self.snapshot()
        with self.assertRaises(RuntimeError):
            self.app.apply("red")
        self.assertEqual(before, self.snapshot())
        self.desktop.a11y.set_boolean("high-contrast", False)
        self.app.apply("red")
        self.desktop.a11y.set_boolean("high-contrast", True)
        self.desktop.write({"accent-color": "teal"})
        self.assertFalse(self.app.sync())
        self.assertEqual(self.desktop.current()["gtk-theme"], "ThemeBridge-red")
        self.desktop.a11y.set_boolean("high-contrast", False)
        self.assertTrue(self.app.sync())
        self.assertEqual(self.desktop.current()["gtk-theme"], "ThemeBridge-teal")

    def test_external_files_and_symlinks_block_first_install(self):
        target = self.bundle / "private"
        self.put(target, "private")
        for path in (self.app.environment, self.app.launcher, self.app.autostart,
                     self.app.data / "themes" / self.core.THEMES[-1], self.app.css, self.app.runtime):
            with self.subTest(path=path):
                path.parent.mkdir(parents=True, exist_ok=True)
                if path in (self.app.css, self.app.runtime):
                    path.symlink_to(target)
                else:
                    self.put(path, "external")
                before = self.snapshot()
                with self.assertRaises(RuntimeError):
                    self.app.apply("teal")
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(target.read_text(), "private")
                path.unlink()

    def test_local_changes_prevent_overwrite_and_restore(self):
        self.app.apply("slate")
        for path in (self.app.css, self.app.environment, self.app.executable, self.app.autostart,
                     self.app.launcher, self.app.data / "themes" / self.core.THEMES[-1]):
            with self.subTest(path=path):
                link = path.readlink() if path.is_symlink() else None
                if link:
                    path.unlink()
                else:
                    previous = path.read_bytes()
                self.put(path, "edited")
                before = self.snapshot()
                for action in (self.app.apply, self.app.restore):
                    with self.assertRaises(RuntimeError):
                        action()
                    self.assertEqual(self.snapshot(), before)
                if link:
                    path.unlink()
                    path.symlink_to(link)
                else:
                    path.write_bytes(previous)
        self.assertTrue(self.app.restore())

    def test_invalid_inputs_and_incomplete_bundle(self):
        before = self.snapshot()
        for accent, scheme in (("../unknown", "default"), ("pink", "invalid")):
            with self.assertRaises(ValueError):
                self.app.apply(accent, scheme)
        last = self.core.components(self.bundle, "slate", True)
        quick = self.bundle / "qt/qml/QtAdwaita"
        for path in (last["gtk3"], last["gtk3"].parent / "gtk-dark.css",
                     last["gtk4"].parent / "gtk-dark.css", quick / "Button.qml", quick / "Theme/qmldir"):
            with self.subTest(path=path):
                path.unlink()
                with self.assertRaises(RuntimeError):
                    self.app.apply()
                self.assertEqual(self.snapshot(), before)
                self.put(path)

    def test_settings_failure_rolls_back_install_update_and_remove(self):
        self.put(self.app.css, "/* user */")
        for stage in ("install", "update", "remove"):
            with self.subTest(stage=stage):
                if stage == "update":
                    self.app.apply("purple", auto=False)
                    self.put(self.bundle / "bin/themebridge", "new executable")
                before = self.snapshot()
                with patch.object(self.desktop, "write", side_effect=RuntimeError("locked")):
                    with self.assertRaisesRegex(RuntimeError, "locked"):
                        if stage == "remove":
                            self.app.restore()
                        else:
                            self.app.apply("orange")
                self.assertEqual(self.snapshot(), before)

    def test_partial_file_failure_restores_earlier_writes(self):
        self.put(self.app.css, "/* original */\n")
        before = self.snapshot()
        write = self.install.write

        def fail_launcher(path, text):
            if path == self.app.launcher:
                raise OSError("no space")
            write(path, text)

        with patch.object(self.install, "write", fail_launcher):
            with self.assertRaisesRegex(OSError, "no space"):
                self.app.apply()
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
