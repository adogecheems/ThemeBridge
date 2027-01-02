# SPDX-License-Identifier: GPL-3.0-or-later
"""Check portable GTK resources against the bundled engine and real CSS parsers."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from themebridge.catalog import load_catalog
from themebridge.custom_gtk import gtk3_overrides, render_gtk, render_gtk3, render_overlay, render_tokens
from themebridge.gtk_resources import relocate
from themebridge.packages import read_theme, register

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "build/bundle"


class GtkProfileTests(unittest.TestCase):
    def test_builtin_palette_follows_system_accent_and_contrast(self):
        catalog = load_catalog(ROOT)
        profile = catalog.profiles[catalog.default]
        css = render_tokens(profile)
        self.assertNotIn("--accent-bg-color:", css)
        self.assertNotIn("--window-bg-color:", css)
        self.assertNotIn("@import", css)
        self.assertIn("tb_profile_loaded", css)
        for variant in ("soft", "enhanced"):
            overlay = render_tokens(catalog.profiles[variant])
            self.assertIn('url("surfaces.css")', overlay)
            self.assertNotIn('url("profile.css")', overlay)
            self.assertNotIn("--window-bg-color:", overlay)

    def test_native_drawing_accepts_individual_overrides(self):
        catalog = load_catalog(ROOT)
        data = read_theme(ROOT / "builtins/adwaita.tbtheme")
        data["defaults"]["palette"]["dark"]["window"] = "#010101"
        data["defaults"]["palette"]["light"]["button"] = "#abc123"
        for item in data["variants"].values():
            item["name"] += "副本"
        style = register(catalog, {**data, "name": "原生日夜", "id": "native-copy"})
        css = render_tokens(catalog.profiles[style])
        self.assertIn("background-color: #abc123", css)
        self.assertIn("--window-bg-color: #010101;", css)
        self.assertNotIn("--window-fg-color:", css)
        self.assertNotIn("--view-bg-color:", css)
        self.assertEqual(css.count("prefers-contrast: no-preference"), 2)

    def test_window_tint_is_derived_once_and_respects_each_palette(self):
        catalog = load_catalog(ROOT)
        for style, percent in (("soft", 2), ("enhanced", 6)):
            profile = catalog.profiles[style]
            with self.subTest(style=style):
                css = render_tokens(profile)
                window_mix = f"var(--accent-bg-color) {percent}%, var(--window-bg-color)"
                self.assertEqual(css.count(window_mix), 2)
                weight = 1 if style == "soft" else 5
                self.assertIn(f"--card-bg-color: color-mix(in srgb, @accent_bg_color {weight}%, #333337);", css)
                self.assertNotIn("--window-bg-color:", css)
                for dark in (False, True):
                    self.assertIn(f"mix(@window_bg_color, @accent_bg_color, {percent / 100})",
                                  gtk3_overrides(profile, dark))

        data = read_theme(ROOT / "builtins/adwaita.tbtheme")
        data["defaults"]["palette"]["light"]["window"] = "#edeeef"
        data["defaults"]["palette"]["dark"]["base"] = "#30313a"
        data["variants"]["soft"]["mix"]["surface"] = 10
        register(catalog, {**data, "name": "窗底", "id": "canvas"})
        profile = catalog.profiles["user-canvas-soft"]
        light, dark = render_tokens(profile).split("prefers-color-scheme: dark")
        self.assertIn("--window-bg-color: #edeeef", light)
        self.assertNotIn("window.background", light)
        self.assertIn("var(--accent-bg-color) 4%, var(--window-bg-color)", dark)
        self.assertIn("--card-bg-color: #30313a", dark)
        self.assertNotIn("#333337", dark)
        self.assertNotIn("window.background", gtk3_overrides(profile, False))
        self.assertIn("mix(@window_bg_color, @accent_bg_color, 0.04)", gtk3_overrides(profile, True))
        self.assertIn("@define-color card_bg_color #30313a", gtk3_overrides(profile, True))

    def test_sidebar_roles_keep_profile_base_border_and_backdrop(self):
        catalog = load_catalog(ROOT)
        custom = register(catalog, read_theme(ROOT / "examples/harbor.tbtheme"))
        for drawing in ("relaxed", "tinted", "standard", "future"):
            profile = catalog.profiles[custom] | {"drawingStyle": drawing}
            overlay = render_tokens(profile)
            self.assertIn('url("surfaces.css")', overlay)
            for dark, scheme in enumerate(("light", "dark")):
                palette = profile["palette"][scheme]
                with self.subTest(drawing=drawing, scheme=scheme):
                    gtk3 = gtk3_overrides(profile, dark)
                    for role in ("sidebar", "secondary_sidebar"):
                        self.assertIn(f"@define-color {role}_bg_color {palette['window']};", overlay)
                        # GTK 4 从命名色混色，不能再把窗口色直接赋给侧栏变量。
                        self.assertNotIn(f"--{role.replace('_', '-')}-bg-color:", overlay)
                        for sheet in (overlay, gtk3):
                            self.assertIn(f"@define-color {role}_border_color {palette['border']};", sheet)
                            self.assertIn(f"@define-color {role}_backdrop_color {palette['window']};", sheet)
                    if drawing in ("relaxed", "tinted"):
                        mix = min(100, (profile["mix"]["surface"] * 120 + 50) // 100) / 100
                        value = f"mix({palette['window']}, @accent_bg_color, {mix})"
                        self.assertIn(f"@define-color secondary_sidebar_bg_color {value};", gtk3)
                    else:
                        self.assertIn("@define-color secondary_sidebar_bg_color @sidebar_bg_color;", gtk3)

    def test_native_copy_only_changes_requested_metrics_and_states(self):
        catalog = load_catalog(ROOT)
        data = read_theme(ROOT / "builtins/adwaita.tbtheme")
        standard = data["variants"]["standard"]
        standard["metrics"] = dict(radius=11, controlHeight=38, barHeight=50, cardRadius=15)
        standard["mix"]["selected"] = 40
        style = register(catalog, {**data, "name": "大按钮", "id": "large-buttons"})
        css = render_tokens(catalog.profiles[style])
        self.assertIn('url("relaxed.css")', css)
        self.assertIn("--themebridge-gtk-token-radius: 11px;", css)
        self.assertIn("min-height: var(--themebridge-gtk-token-bar-height)", css)
        self.assertIn("border-top-left-radius: var(--themebridge-gtk-token-card-radius)", css)
        self.assertIn("var(--accent-bg-color) 40%, transparent", css)
        self.assertNotIn("var(--accent-bg-color) 32%, transparent", css)
        self.assertNotIn('url("tinted.css")', css)
        self.assertNotIn("background-color:", render_tokens(catalog.profiles["standard"]))

    def test_override_is_scoped_to_the_selected_mode_and_independent_buttons(self):
        catalog = load_catalog(ROOT)
        for style in ("standard", "soft", "enhanced", register(catalog, read_theme(ROOT / "examples/paper.tbtheme"))):
            with self.subTest(style=style):
                original = catalog.profiles[style]
                profile = original | {"controls": original["controls"] | {"button": {"background": {"dark": "#ab12cd"}}}}
                self.assertEqual(gtk3_overrides(profile, False), gtk3_overrides(original, False))
                css3 = gtk3_overrides(profile, True)
                prefix = gtk3_overrides(original, True)
                self.assertTrue(css3.startswith(prefix))
                css4 = render_tokens(profile)
                dark = css4.split("prefers-color-scheme: dark")
                self.assertEqual(len(dark), 2)
                self.assertNotIn("#ab12cd", dark[0])
                for css in (css3[len(prefix):], dark[1]):
                    self.assertIn("background-color: #ab12cd;", css)
                    self.assertIn(":not(.suggested-action)", css)
                    self.assertIn(":not(.toggle)", css)
                    self.assertIn(":not(:disabled)", css)
                    self.assertNotIn("entry", css)

    def test_transition_scope_and_zero(self):
        profile = load_catalog(ROOT).profiles["standard"]
        themed = profile | {"controls": {"button": {"transition": 0}, "switch": {"transition": 810}}}
        for css in (gtk3_overrides(themed, False), render_tokens(themed)):
            self.assertIn("switch:not(:disabled) { transition-duration: 810ms; }", css)
            self.assertIn(":not(.image-button) { transition-duration: 0ms; }", css)
            self.assertNotIn("entry { transition-duration", css)
        self.assertNotIn("transition-duration:", render_tokens(profile))

    def test_lighting_layers_stay_scoped_and_keep_focus_and_press_feedback(self):
        original = load_catalog(ROOT).profiles["standard"]
        shadow = dict(color="#554433", x=1, y=3, blur=5, opacity=50)
        gradient = {"from": "#112233", "to": "#334455", "direction": "left", "opacity": 80}
        profile = original | {"controls": original["controls"] | {
            "entry": {"innerShadow": {"light": dict(shadow, x=-2)}},
            "button": {"gradient": {"light": gradient}, "outerShadow": {"light": shadow}},
        }}
        self.assertEqual(gtk3_overrides(profile, True), gtk3_overrides(original, True))
        for css, blur in ((gtk3_overrides(profile, False), "2.5"), (render_tokens(profile), "5")):
            self.assertIn(f"inset -2px 3px {blur}px alpha(#554433, 0.5)", css)
            self.assertEqual("padding: 1px 9px; box-shadow: inset" in css, blur == "2.5")
            self.assertIn(f"box-shadow: 1px 3px {blur}px alpha(#554433, 0.5)", css)
            self.assertIn("linear-gradient(to left, alpha(#112233, 0.8), alpha(#334455, 0.8))", css)
            self.assertRegex(css, r":active \{ [^}]*linear-gradient\(to left, [^;]*#334455[^;]*#112233")
            self.assertIn(":not(.search)", css)
            self.assertIn(":not(.toggle)", css)
            self.assertIn("box-shadow: none;", css)
        self.assertIn("background-origin: border-box;", gtk3_overrides(profile, False))
        self.assertIn("inset 0 0 0 2px alpha(@accent_color, 0.5)", gtk3_overrides(profile, False))
        self.assertIn("prefers-contrast: no-preference", render_tokens(profile))
        gradient["opacity"] = shadow["opacity"] = 0
        del profile["controls"]["entry"]
        self.assertEqual(render_tokens(profile), render_tokens(original))

    def test_system_accent_replaces_fixed_profile_without_changing_template(self):
        catalog = load_catalog(ROOT)
        fixed = register(catalog, read_theme(ROOT / "examples/harbor.tbtheme"))
        system = register(catalog, read_theme(ROOT / "examples/paper.tbtheme"))
        profile = catalog.profiles[system]
        accent = catalog.tokens["accents"]["blue"]["fill"]
        template = f"@define-color accent_bg_color {accent};\n"
        for dark in (False, True):
            with self.subTest(dark=dark):
                source = render_gtk3(template, catalog.profiles[fixed], dark)
                result = render_gtk3(source, profile, dark)
                self.assertEqual(result, template + gtk3_overrides(profile, dark))
                self.assertEqual(result.count("@define-color accent_bg_color "), 1)
                self.assertNotIn("@define-color tb_suggested ", result)
                self.assertEqual(render_gtk3(result, profile, dark), result)


@unittest.skipUnless((BUNDLE / "themes").is_dir(), "先构建主题包")
class ImportedGtkTests(unittest.TestCase):
    def render(self, sample):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        catalog = load_catalog(ROOT)
        style = register(catalog, read_theme(ROOT / "examples" / sample))
        self.profile = catalog.profiles[style]
        self.name = catalog.theme_name("blue", False, style)
        self.theme = self.root / self.name
        self.theme.mkdir()
        render_gtk(BUNDLE / "themes/ThemeBridge-blue", self.theme, False, self.profile)

    def test_renamed_copy_matches_all_prebuilt_variants(self):
        from themebridge import core
        catalog = load_catalog(ROOT)
        data = read_theme(ROOT / "builtins/adwaita.tbtheme")
        register(catalog, {**data, "id": "copy", "name": "副本"})
        self.enterContext(patch.object(core, "CATALOG", catalog))
        self.enterContext(patch.object(core, "theme_name", catalog.theme_name))
        with tempfile.TemporaryDirectory() as tmp:
            for style in data["variants"]:
                for dark in (False, True):
                    with self.subTest(style=style, dark=dark):
                        original = core.prepare_theme(BUNDLE, Path(tmp), "purple", dark, style)
                        copy = core.prepare_theme(BUNDLE, Path(tmp), "purple", dark, "user-copy-" + style)
                        self.assertTrue(original.is_relative_to(BUNDLE))
                        self.assertTrue(copy.is_relative_to(tmp))
                        for sheet in ("gtk-3.0/gtk.css", "gtk-3.0/gtk-dark.css", "gtk-4.0/tokens.css"):
                            expected = relocate((original / sheet).read_text(), original)
                            self.assertEqual(expected, (copy / sheet).read_text(), sheet)

    def test_unspecified_template_changed_palette_keeps_its_own_entry_color(self):
        from themebridge import core
        catalog = load_catalog(ROOT)
        data = read_theme(ROOT / "builtins/adwaita.tbtheme")
        del data["variants"]["soft"]["drawingStyle"]
        data["defaults"]["palette"]["light"]["button"] = "#ffeedd"
        register(catalog, {**data, "id": "custom", "name": "自定义色板"})
        self.enterContext(patch.object(core, "CATALOG", catalog))
        self.enterContext(patch.object(core, "theme_name", catalog.theme_name))
        with tempfile.TemporaryDirectory() as tmp:
            path = core.prepare_theme(BUNDLE, Path(tmp), "blue", False, "user-custom-soft")
            tokens = (path / "gtk-4.0/tokens.css").read_text()
            self.assertIn("--tb-button: #ffeedd;", tokens)
            self.assertNotIn("--tb-search-bg:", tokens)
            self.assertNotIn("entry.search:not(.flat)", (path / "gtk-3.0/gtk.css").read_text())

    def test_standalone_and_thumbnail_use_the_same_palette(self):
        self.render("harbor.tbtheme")
        self.assertIn(f"GtkTheme={self.name}", (self.theme / "index.theme").read_text().splitlines())
        overlay = self.root / "thumbnail"
        overlay.mkdir()
        render_overlay(BUNDLE / "themes/ThemeBridge-blue", overlay, self.profile)
        for sheet in ("gtk-4.0/accent-widgets.css", "gtk-4.0/tokens.css"):
            self.assertEqual((self.theme / sheet).read_bytes(), (overlay / sheet).read_bytes())
        tokens = (self.theme / "gtk-4.0/tokens.css").read_text()
        for mode, sheet in (("light", "gtk.css"), ("dark", "gtk-dark.css")):
            palette = self.profile["palette"][mode]
            gtk3 = (self.theme / "gtk-3.0" / sheet).read_text()
            self.assertIn(f"@define-color accent_bg_color {palette['accent']};", gtk3)
            self.assertIn(f"@define-color tb_border {palette['border']};", gtk3)
            shared = BUNDLE / "gtk-shared"
            pattern = rf'@import url\("{re.escape(shared.as_uri())}/([0-9a-f]{{64}}\.css)"\);'
            gtk3 = re.sub(pattern, lambda match: (shared / match[1]).read_text(), gtk3)
            self.assertIn("background-color: @tb_suggested;", gtk3)
            self.assertIn("image(@tb_tree_selected)", gtk3)
            self.assertIn(f"--accent-bg-color: {palette['accent']};", tokens)
            self.assertIn(f"--window-bg-color: {palette['window']};", tokens)

    def test_system_accent_and_relocatable_stylesheets(self):
        self.render("paper.tbtheme")
        self.assertNotIn("--accent-bg-color:", (self.theme / "gtk-4.0/tokens.css").read_text())
        for dark, sheet in ((False, "gtk.css"), (True, "gtk-dark.css")):
            css = (self.theme / "gtk-3.0" / sheet).read_text()
            self.assertTrue(css.endswith(gtk3_overrides(self.profile, dark)))
            self.assertEqual(css, render_gtk3(css, self.profile, dark))
        self.assertFalse(any(p.is_symlink() for p in self.theme.rglob("*")))
        for version in ("3.0", "4.0"):
            for sheet in ("gtk.css", "gtk-dark.css"):
                css = (self.theme / ("gtk-" + version) / sheet).read_text()
                imports = [line for line in css.splitlines() if line.startswith("@import")]
                self.assertTrue(imports)
                for rule in imports:
                    self.assertIn((BUNDLE / "gtk-shared").as_uri() + "/", rule)
        moved = self.theme.rename(self.root / "moved")
        # GTK 3 and GTK 4 must run in separate processes. No display is needed.
        script = """
import gi, sys
gi.require_version('Gtk', sys.argv[1])
from gi.repository import Gtk
for path in sys.argv[2:]:
    parser = Gtk.CssProvider()
    errors = []
    parser.connect('parsing-error', lambda _, section, error: errors.append(error.message))
    parser.load_from_path(path)
    if errors:
        sys.exit(f"{path}: {errors}")
"""
        env = dict(os.environ, HOME=str(self.root), GSETTINGS_BACKEND="memory",
                   XDG_CONFIG_HOME=str(self.root / "config"), XDG_DATA_HOME=str(self.root / "data"),
                   XDG_CACHE_HOME=str(self.root / "cache"))
        for key in ("DISPLAY", "WAYLAND_DISPLAY", "GTK_THEME", "GTK_MODULES"):
            env.pop(key, None)
        for version in ("3.0", "4.0"):
            sheets = [moved / f"gtk-{version}" / name for name in ("gtk.css", "gtk-dark.css")]
            subprocess.run([sys.executable, "-c", script, version, *sheets], check=True, env=env, timeout=30)
