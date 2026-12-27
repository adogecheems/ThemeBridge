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


class PreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.tmp), "GSETTINGS_BACKEND": "memory",
            **{f"XDG_{key}_HOME": str(self.tmp / key.lower()) for key in ("DATA", "CONFIG", "CACHE", "STATE")},
            "QT_STYLE_OVERRIDE": "Fusion", "GTK_THEME": "original",
        }))
        self.enterContext(patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]))
        from themebridge import preview
        self.preview = preview

    def test_cli_preview_respects_existing_choice_and_explicit_override(self):
        from themebridge import cli

        for name, override, expected in (
                ("Adwaita", None, "standard"),
                ("ThemeBridge-user-missing-one-green", None, "standard"),
                ("ThemeBridge-standard-green", None, "standard"),
                ("ThemeBridge-soft-green", None, "soft"),
                ("ThemeBridge-green", None, "enhanced"),
                ("ThemeBridge-green", "standard", "standard")):
            args = ["themebridge", "preview", "gtk4", "--scheme", "prefer-dark"]
            if override:
                args.extend(("--style", override))
            with (self.subTest(name=name, override=override), patch.object(sys, "argv", args),
                  patch.object(cli, "Desktop") as desktop, patch.object(self.preview, "launch") as launch):
                desktop.return_value.current.return_value = {
                    "gtk-theme": name, "accent-color": "green", "color-scheme": "default"}
                launch.return_value.wait.return_value = 0
                self.assertEqual(cli.main(), 0)
                launch.assert_called_once_with(cli.BUNDLE, "gtk4", "green", True, expected)
                desktop.return_value.write.assert_not_called()

    def test_private_settings_and_cleanup(self):
        result = self.tmp / "result"
        # Observe what the launched process actually receives, without a display.
        script = """
import json, os, pathlib, sys
config = pathlib.Path(os.environ["XDG_CONFIG_HOME"])
keys = ["GSETTINGS_BACKEND", "GTK_THEME", "QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE",
        "QML_IMPORT_PATH", "THEMEBRIDGE_PREVIEW_FONT"]
pathlib.Path(sys.argv[1]).write_text(json.dumps([
    str(config), (config / "glib-2.0/settings/keyfile").read_text(),
    {key: os.environ.get(key) for key in keys},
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
                    config, keyfile, env = json.loads(result.read_text())
                    self.assertFalse(Path(config).exists())
                    self.assertIn("color-scheme='prefer-dark'", keyfile)
                    self.assertIn("accent-color='green'", keyfile)
                    name = self.preview.theme_name("green", True, style)
                    self.assertIn(f"gtk-theme='{name}'", keyfile)
                    self.assertEqual(env["GSETTINGS_BACKEND"], "keyfile")
                    if framework.startswith("gtk"):
                        self.assertEqual(env["GTK_THEME"], name)
                    else:
                        self.assertIsNone(env["GTK_THEME"])
                        self.assertEqual(env["THEMEBRIDGE_PREVIEW_FONT"], "1")
                        self.assertEqual(env["QT_STYLE_OVERRIDE"], "ThemeBridgeQt")
                        self.assertEqual(env["QT_QUICK_CONTROLS_STYLE"], "ThemeBridgeQt")
                        self.assertEqual(env["QML_IMPORT_PATH"], str(self.tmp / "qt/qml"))
        self.assertEqual(os.environ["GTK_THEME"], "original")
        self.assertEqual(os.environ["QT_STYLE_OVERRIDE"], "Fusion")
        self.assertEqual(os.environ["GSETTINGS_BACKEND"], "memory")

    def test_invalid_choices_and_missing_runtime(self):
        for framework, accent in (("qt4", "blue"), ("qt6", "pink\n"), ("qt6", "teal")):
            with self.subTest(framework=framework, accent=accent):
                with self.assertRaises(RuntimeError):
                    self.preview.launch(self.tmp, framework, accent, False)
        with patch.object(self.preview.shutil, "which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "qml6"):
                self.preview.launch(self.tmp, "quick", "blue", False)


if __name__ == "__main__":
    unittest.main()
