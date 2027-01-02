# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the native preview launcher without touching a desktop or installing."""
import json
from itertools import product
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from themebridge.engines import GTK3_MODULE, GTK4_LOADER, GTK4_MODULE, KIRIGAMI_PLUGIN, REGISTRY, SAMPLES


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.tmp), "GSETTINGS_BACKEND": "memory",
            **{f"XDG_{key}_HOME": str(self.tmp / key.lower()) for key in ("DATA", "CONFIG", "CACHE", "STATE")},
            "QT_STYLE_OVERRIDE": "Fusion", "GTK_THEME": "original", "GTK3_MODULES": "user-original",
        }))
        self.enterContext(patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]))
        from themebridge import preview
        for name in (GTK3_MODULE, GTK4_LOADER, GTK4_MODULE):
            (self.tmp / name).parent.mkdir(parents=True, exist_ok=True)
            (self.tmp / name).write_bytes(b"fixture")
        self.preview = preview

    def test_cli_preview_respects_existing_choice_and_explicit_override(self):
        from themebridge import cli

        # 单独改 GNOME 的主题名不能发布选择。旧记录仍可用于默认预览。
        soft = {"style": "soft", "themes": ["ThemeBridge-soft-green"]}
        selected = dict(soft, selection=cli.CATALOG.selection("enhanced"))
        for name, state, override, expected in (
                ("Adwaita", None, None, "standard"),
                ("ThemeBridge-user-missing-one-green", None, None, "standard"),
                ("ThemeBridge-soft-green", None, None, "standard"),
                ("ThemeBridge-soft-green", soft, None, "soft"),
                ("ThemeBridge-green", selected, None, "enhanced"),
                ("Adwaita", selected, None, "enhanced"),
                ("ThemeBridge-green", selected, "standard", "standard")):
            args = ["themebridge", "preview", "gtk4", "--scheme", "prefer-dark"]
            if override:
                args.extend(("--style", override, "--accent", "teal"))
            with (self.subTest(name=name, override=override), patch.object(sys, "argv", args),
                  patch.object(cli, "DesktopIntegration") as integration, patch.object(cli, "Desktop") as desktop,
                  patch.object(self.preview, "launch") as launch):
                integration.return_value.desktop = desktop.return_value
                integration.return_value.integrated = state is not None
                integration.return_value.legacy = False
                integration.return_value.state.return_value = state
                desktop.return_value.current.return_value = {
                    "gtk-theme": name, "accent-color": "green", "color-scheme": "default"}
                launch.return_value.wait.return_value = 0
                self.assertEqual(cli.main(), 0)
                launch.assert_called_once_with(cli.BUNDLE, "gtk4", "teal" if override else "green", True, expected)
                desktop.return_value.write.assert_not_called()

    def test_preview_navigation_switch_uses_standard_selection_channel(self):
        from themebridge import preview
        command = ["demo"]
        profile = preview.CATALOG.profiles["standard"] | {"controls": {"navigation": {}}}
        desktop = unittest.mock.MagicMock()
        desktop.high_contrast = False
        desktop.ui.get_value.return_value.print_.return_value = "false"
        with (patch.dict(preview.CATALOG.profiles, standard=profile),
              patch.object(preview, "check_engine"), patch.object(preview, "Desktop", return_value=desktop),
              patch.object(preview, "_command", return_value=command), patch.object(preview, "_Window"),
              patch.object(preview, "prepare_theme"), patch.object(preview, "write_preview_selection"),
              patch.object(preview, "components", return_value={"gtk4": Path("test")}),
              patch.object(preview.qt_adapter, "environment", side_effect=lambda root, target, env: env),
              patch.object(preview.gtk_adapter, "preview_environment", return_value={})):
            for key in ("gtk4", "qt5", "quick", "kirigami"):
                preview.launch(self.tmp, key, "blue", False, "standard")
                actual, env, sandbox = preview._Window.call_args.args
                sandbox.cleanup()
                expected = ["demo", "--"] if key in ("quick", "kirigami") else ["demo"]
                self.assertEqual(actual, [*expected, "--navigation-preview"])
                self.assertNotIn("THEMEBRIDGE_NAVIGATION", env)
                self.assertEqual(command, ["demo"])

    def test_private_settings_and_cleanup(self):
        result = self.tmp / "result"
        # Observe what the launched process actually receives, without a display.
        script = """
import json, os, pathlib, sys
config = pathlib.Path(os.environ["XDG_CONFIG_HOME"])
data = pathlib.Path(os.environ["XDG_DATA_HOME"])
state = data / "themebridge/.themebridge-integration.json"
keys = ["GSETTINGS_BACKEND", "GTK_THEME", "QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE",
        "QML_IMPORT_PATH", "THEMEBRIDGE_PREVIEW_FONT", "GTK3_MODULES", "GIO_EXTRA_MODULES"]
pathlib.Path(sys.argv[1]).write_text(json.dumps([
    str(config), (config / "glib-2.0/settings/keyfile").read_text(),
    {key: os.environ.get(key) for key in keys},
    json.loads(state.read_text()) if state.exists() else None, (data / "themes").exists(),
]))
"""
        args = [sys.executable, "-c", script, result]
        with patch.object(self.preview, "_command", return_value=args):
            for framework, style in product(self.preview.FRAMEWORKS, self.preview.CATALOG.styles):
                with self.subTest(framework=framework, style=style):
                    child = self.preview.launch(self.tmp, framework, "green", True, style)
                    if framework.startswith("gtk"):
                        deadline = time.monotonic() + 5
                        while child.poll() is None and time.monotonic() < deadline:
                            time.sleep(.01)
                    else:
                        child.wait(timeout=5)
                    self.assertEqual(child.returncode, 0)
                    config, keyfile, env, state, themes = json.loads(result.read_text())
                    self.assertFalse(Path(config).exists())
                    self.assertIn("color-scheme='prefer-dark'", keyfile)
                    self.assertIn("accent-color='green'", keyfile)
                    name = self.preview.theme_name("green", True, style)
                    self.assertEqual(env["GSETTINGS_BACKEND"], "keyfile")
                    module = str(self.tmp / GTK3_MODULE) if framework == "gtk3" else None
                    self.assertEqual(env["GTK3_MODULES"], module)
                    if framework == "gtk4":
                        self.assertEqual(env["GIO_EXTRA_MODULES"].split(":")[0], str((self.tmp / GTK4_LOADER).parent))
                    else:
                        self.assertEqual(env["GIO_EXTRA_MODULES"], os.getenv("GIO_EXTRA_MODULES"))
                    if framework.startswith("gtk"):
                        self.assertIn(f"gtk-theme='{name}'", keyfile)
                        self.assertEqual(env["GTK_THEME"], name)
                        self.assertIsNone(state)
                    else:
                        self.assertNotIn("gtk-theme=", keyfile)
                        self.assertEqual(state, dict(version=1, selection=self.preview.CATALOG.selection(style)))
                        self.assertFalse(themes)
                        self.assertIsNone(env["GTK_THEME"])
                        self.assertEqual(env["THEMEBRIDGE_PREVIEW_FONT"], "1")
                        self.assertEqual(env["QT_STYLE_OVERRIDE"], "ThemeBridgeQt")
                        self.assertEqual(env["QT_QUICK_CONTROLS_STYLE"], "ThemeBridgeQt")
                        self.assertEqual(env["QML_IMPORT_PATH"], str(self.tmp / "qt/qml"))
        self.assertEqual(os.environ["GTK_THEME"], "original")
        self.assertEqual(os.environ["GTK3_MODULES"], "user-original")
        self.assertEqual(os.environ["QT_STYLE_OVERRIDE"], "Fusion")
        self.assertEqual(os.environ["GSETTINGS_BACKEND"], "memory")

    def test_draft_preserves_accessibility_preferences(self):
        result = self.tmp / "preferences"
        script = """
from gi.repository import Gio
import json, os, pathlib, sys
ui = Gio.Settings.new("org.gnome.desktop.interface")
a11y = Gio.Settings.new("org.gnome.desktop.a11y.interface")
pathlib.Path(sys.argv[1]).write_text(json.dumps([
    ui.get_string("gtk-theme") if os.getenv("GTK_THEME") else None, ui.get_boolean("enable-animations"),
    a11y.get_boolean("high-contrast"), os.getenv("GTK_THEME")]))
"""
        from gi.repository import GLib
        prefs = self.preview.Desktop()
        args = [sys.executable, "-c", script, result]
        with (patch.object(self.preview, "_command", return_value=args),
              patch.object(self.preview, "Desktop", return_value=prefs),
              patch.object(type(prefs), "high_contrast", True),
              patch.object(prefs.ui, "get_value", side_effect={
                  "enable-animations": GLib.Variant("b", False), "font-name": GLib.Variant("s", "Sans 10")
              }.__getitem__)):
            for framework, dark, system in [("gtk3", False, "HighContrast"), ("gtk3", True, "HighContrastInverse"),
                                            ("gtk4", True, "Default"), ("qt6", False, None), ("quick", True, None),
                                            ("kirigami", False, None)]:
                with self.subTest(framework=framework, dark=dark):
                    child = self.preview.launch(self.tmp, framework, "teal", dark, "soft")
                    self.assertEqual(child.wait(timeout=8), 0)
                    self.assertEqual(json.loads(result.read_text()),
                                     [self.preview.theme_name("teal", dark, "soft") if system else None, False, True, system])

    @patch("shutil.which", return_value="qml6")
    def test_kirigami_requires_its_own_sample_and_platform_plugin(self, _qml):
        command = self.preview.qt_adapter.preview_command
        quick, kirigami = REGISTRY["quick"], REGISTRY["kirigami"]
        for path in quick.paths(self.tmp, ""):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        with self.assertRaisesRegex(RuntimeError, "未安装.*Kirigami"):
            command(self.tmp, kirigami)
        self.assertEqual(command(self.tmp, quick), ["qml6", SAMPLES / "Reading.qml"])

        plugin = self.tmp / KIRIGAMI_PLUGIN
        plugin.parent.mkdir(parents=True)
        plugin.write_bytes(b"fixture")
        self.assertEqual(command(self.tmp, kirigami), ["qml6", SAMPLES / "ReadingKirigami.qml"])
        quick.paths(self.tmp, "")[0].unlink()
        with self.assertRaisesRegex(RuntimeError, "Kirigami 的预览文件不完整"):
            command(self.tmp, kirigami)

    def test_invalid_choices_and_missing_runtime(self):
        for framework, accent in (("qt4", "blue"), ("qt6", "pink\n"), ("qt6", "teal")):
            with self.subTest(framework=framework, accent=accent):
                with self.assertRaises(RuntimeError):
                    self.preview.launch(self.tmp, framework, accent, False)
        with patch.object(self.preview.qt_adapter.shutil, "which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "qml6"):
                self.preview.launch(self.tmp, "quick", "blue", False)


if __name__ == "__main__":
    unittest.main()
