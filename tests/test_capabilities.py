# SPDX-License-Identifier: GPL-3.0-or-later
"""引擎契约与模板选择。"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from themebridge.capabilities import query
from themebridge.catalog import load_catalog
from themebridge.packages import read_theme, register

ROOT = Path(__file__).resolve().parents[1]


class CapabilityTests(unittest.TestCase):
    def test_navigation_is_scoped_to_text_and_symbolic_icons(self):
        actions = ("navigation.text", "navigation.icon", "navigation.font", "navigation.image")
        profile = {"style": "sample", "controls": {"navigation": {}}}
        targets = query(profile, effects=actions)["frameworks"]
        for key, item in targets.items():
            limits = item["navigation"]
            self.assertTrue(limits["declared"])
            self.assertEqual(limits["preview"], "preview" in item["actions"])
            self.assertIn("高对比度", limits["highContrast"])
            self.assertEqual(set(item["unsupportedEffects"]), {"navigation.font", "navigation.image"})
            if key in ("qt5", "qt6", "quick", "kirigami"):
                self.assertIn("1024", limits["fontFallback"])
        self.assertFalse(query({"style": "standard"}, "gtk4")["frameworks"]["gtk4"]["navigation"]["declared"])

    def test_effects_have_per_framework_fallbacks(self):
        report = query({"style": "sample", "drawingStyle": "soft"},
                       effects=("search.inset", "button.gradient", "button.outerShadow", "entry.innerShadow",
                                "button.hover", "switch.animation", "button.innerShadow"))
        self.assertEqual(report["apiVersion"], 2)
        targets = report["frameworks"]
        self.assertEqual(set(targets), {"gtk3", "gtk4", "libadwaita", "qt5", "qt6", "quick", "kirigami"})
        for key, target in targets.items():
            missing = target["unsupportedEffects"]
            self.assertEqual(missing["button.innerShadow"], "unsupported-effect")
            for effect in ("button.gradient", "button.outerShadow", "entry.innerShadow"):
                self.assertIn(effect, target["effects"])
                self.assertNotIn(effect, missing)
            self.assertNotIn("button.hover", missing)
            self.assertIn("button.background", target["effects"])
            self.assertEqual("search.inset" in missing, key in ("qt5", "qt6", "quick", "kirigami"))
            self.assertNotIn("switch.animation", missing)
            for effect in ("button.transition", "switch.transition"):
                self.assertIn(effect, target["effects"])
            self.assertIn("终态", target["transitionFallback"])
            self.assertEqual("switch.transition" in target.get("transitionLimits", {}),
                             key in ("gtk3", "gtk4", "libadwaita"))
            self.assertTrue(target["fallback"])

    def test_kirigami_has_platform_effects_and_its_own_fallback(self):
        effects = ("card.background", "card.radius", "card.spacing", "header.background")
        targets = query({"style": "soft"}, effects=effects)["frameworks"]
        self.assertEqual(set(targets["quick"]["unsupportedEffects"]), set(effects))
        kirigami = targets["kirigami"]
        self.assertFalse(kirigami["unsupportedEffects"])
        self.assertEqual(set(kirigami["effects"]), set(targets["quick"]["effects"]) | set(effects))
        self.assertIn("Kirigami", kirigami["fallback"])
        self.assertEqual(kirigami["engine"], targets["quick"]["engine"])
        self.assertIn("preview", kirigami["actions"])

    def test_unknown_request_preserves_identity_and_reports_fallback(self):
        profile = {"style": "user-sample-variant", "drawingStyle": "future"}
        report = query(profile, "gtk3")
        self.assertEqual(list(report["frameworks"]), ["gtk3"])
        self.assertEqual(report["styleId"], profile["style"])
        self.assertEqual(report["requestedDrawingStyle"], "future")
        self.assertEqual(report["drawingStyle"], "enhanced")
        self.assertEqual(report["drawingFallbackReason"], "unknown-drawing-style")
        self.assertEqual(profile["drawingStyle"], "future")

    def test_cli_without_desktop_bundle_or_installation(self):
        from contextlib import redirect_stdout
        import io
        from themebridge import cli

        out = io.StringIO()
        with (patch.object(cli, "Desktop", side_effect=AssertionError),
              patch.object(cli, "DesktopIntegration", side_effect=AssertionError),
              patch("sys.argv", ["themebridge", "capabilities", "--style", "soft", "--framework", "quick",
                                 "--drawing-style", "future", "--effect", "button.innerShadow", "--json"]),
              redirect_stdout(out)):
            self.assertEqual(cli.main(), 0)
        result = json.loads(out.getvalue())
        self.assertEqual(result["styleId"], "soft")
        self.assertEqual(result["drawingStyle"], "enhanced")
        self.assertEqual(result["drawingFallbackReason"], "unknown-drawing-style")
        self.assertIn("button.innerShadow", result["frameworks"]["quick"]["unsupportedEffects"])
        self.assertEqual(cli.CATALOG.profiles["soft"]["drawingStyle"], "relaxed")

    def test_renamed_copies_and_unspecified_template(self):
        catalog = load_catalog(ROOT)
        data = read_theme(ROOT / "builtins/adwaita.tbtheme")
        for key, item in data["variants"].items():
            renamed = {**data, "name": "副本" + key, "id": "copy-" + key, "variants": {"v": item}}
            style = register(catalog, renamed)
            self.assertEqual(catalog.profiles[style]["drawingStyle"], catalog.profiles[key]["drawingStyle"])
            del item["drawingStyle"]
            plain = register(catalog, {**renamed, "id": "plain-" + key, "name": "未指定" + key})
            self.assertNotIn("drawingStyle", catalog.profiles[plain])
            self.assertEqual(query(catalog.profiles[plain])["drawingStyle"], "standard")
        for name in ("harbor", "paper"):
            style = register(catalog, read_theme(ROOT / f"examples/{name}.tbtheme"))
            report = query(catalog.profiles[style])
            self.assertEqual(report["requestedDrawingStyle"], "")
            self.assertEqual(report["drawingFallbackReason"], "")
        missing = query(catalog.profiles["soft"])["frameworks"]
        self.assertNotIn("search.inset", missing["qt6"]["unsupportedEffects"])
        self.assertFalse(missing["gtk3"]["unsupportedEffects"])

    def test_malformed_drawing_identifiers_are_rejected_before_import(self):
        data = read_theme(ROOT / "examples/harbor.tbtheme")
        catalog = load_catalog(ROOT)
        for value in (None, 42, ["soft"], "../soft", "abc--def", "soft\n", "a" * 33):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "variants.swell.drawingStyle"):
                data["variants"]["swell"]["drawingStyle"] = value
                register(catalog, data)
        self.assertNotIn("user-harbor-daybreak", catalog.styles)

    def test_identical_inputs_use_explicit_template_only(self):
        from themebridge import core
        from themebridge.custom_gtk import gtk3_overrides, render_tokens
        data = read_theme(ROOT / "builtins/adwaita.tbtheme")
        item = data["variants"]["soft"]
        styles = ("standard", "enhanced", "soft", "future")
        data["variants"] = {f"test-{i}": dict(item, name=str(i), drawingStyle=key)
                            for i, key in enumerate(styles)}
        catalog = load_catalog(ROOT)
        register(catalog, dict(data, name="模板测试", id="sample"))
        self.enterContext(patch.object(core, "CATALOG", catalog))
        self.enterContext(patch.object(core, "theme_name", catalog.theme_name))
        for i, key in enumerate(styles):
            style = f"user-sample-test-{i}"
            profile = catalog.profiles[style]
            self.assertEqual(catalog.resolve(style), catalog.resolve("soft"))
            self.assertEqual(profile["palette"], catalog.profiles["soft"]["palette"])
            expected = "enhanced" if key == "future" else key
            self.assertEqual(core.gtk_template(ROOT, "teal", True, style),
                             core.gtk_template(ROOT, "teal", True, catalog.default))
            for dark in (True, False):
                css3 = gtk3_overrides(profile, dark)
                css4 = render_tokens(profile)
                if expected == "standard":
                    self.assertNotIn("entry.search", css3)
                    self.assertNotIn("--tb-search-inset", css4)
                else:
                    inset = 13 if expected == "soft" else 9
                    self.assertIn(f"padding-left: {inset - 1}px", css3)
                    self.assertIn(f"--tb-search-inset: {inset}px", css4)

    @unittest.skipUnless((ROOT / "build/bundle/samples/qt6").is_file(), "先构建主题包")
    def test_real_plugins_agree_with_preflight_for_the_same_variant(self):
        from themebridge.engines import QT_STYLE

        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        env = dict(os.environ, GSETTINGS_BACKEND="keyfile", HOME=str(home), XDG_RUNTIME_DIR=str(home),
                   DBUS_SESSION_BUS_ADDRESS="disabled:", QT_QPA_PLATFORM="offscreen",
                   QT_QPA_PLATFORMTHEME="generic", QT_STYLE_OVERRIDE=QT_STYLE)
        for folder in ("CONFIG", "CACHE", "DATA", "STATE"):
            env[f"XDG_{folder}_HOME"] = str(home / folder.lower())
        bundle = ROOT / "build/bundle"
        catalog = load_catalog(ROOT)
        data = read_theme(ROOT / "examples/harbor.tbtheme")
        style = register(catalog, data)
        path = home / "data/themebridge/.themebridge-integration.json"
        path.parent.mkdir(parents=True)
        selection = catalog.selection(style)
        original = selection["profile"]
        for drawing in (None, "standard", "soft", "future", "enhanced", "native", "relaxed", "tinted"):
            profile = original if drawing is None else dict(original, drawingStyle=drawing)
            path.write_text(json.dumps(dict(version=1, selection=dict(selection, profile=profile))))
            forecast = query(profile)
            for version in ("qt5", "qt6"):
                with self.subTest(drawing=drawing, version=version):
                    env["QT_PLUGIN_PATH"] = str(bundle / "qt" / version)
                    output = subprocess.check_output([bundle / "samples" / version, "--diagnose"],
                                                     cwd=home, env=env, timeout=15)
                    result = json.loads(output)
                    self.assertEqual(result["requestedTheme"], style)
                    self.assertEqual(result["fallbackReason"], "")
                    for key in ("apiVersion", "styleId", "requestedDrawingStyle", "drawingStyle",
                                "drawingFallbackReason"):
                        self.assertEqual(result[key], forecast[key])
