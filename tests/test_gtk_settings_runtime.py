# SPDX-License-Identifier: GPL-3.0-or-later
"""从 GTK 的真实常规入口启动独立二进制，确认角色、回退和进程隔离。"""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from themebridge.catalog import load_catalog
from themebridge.engines import GTK3_MODULE, GTK4_LOADER, GTK4_MODULE
from themebridge.gtk_settings_css import settings_resource, settings_sheet
from themebridge.navigation_runtime import compile_settings
from themebridge.visual import FORM_MARK, FORM_STYLE

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "build/bundle"
MODULES = (GTK3_MODULE, GTK4_MODULE, GTK4_LOADER)


class SettingsResourceTest(unittest.TestCase):
    def test_spin_buttons_leave_room_for_the_value(self):
        catalog = load_catalog(ROOT)
        layout = compile_settings(catalog.profiles["soft"], catalog.tokens["accents"]["blue"], "light", False)
        self.assertEqual(layout["spinStepWidth"], 33)
        for gtk4 in (False, True):
            spin = "spinbutton.tb-settings-button:not(.vertical)"
            for key in ("spinStepWidth", "paint"):
                self.assertNotIn(spin, settings_sheet({k: v for k, v in layout.items() if k != key}, gtk4))
            for contrast in (False, True):
                data = compile_settings(catalog.profiles["soft"], catalog.tokens["accents"]["blue"], "light", contrast)
                sheet = settings_sheet(dict(data, spinStepWidth=35), gtk4)
                self.assertIn("min-width: 35px", sheet.split(spin + " > button {", 1)[1].split("}", 1)[0])
                for direction, sign in (("ltr", ""), ("rtl", "-")):
                    rule = sheet.split(f"{spin}:dir({direction}) > button {{", 1)[1].split("}", 1)[0]
                    self.assertIn(f'inset {sign}{data["paint"]["stroke"]}px 0 {data["paint"]["border"]}', rule)
            for invalid in (False, 0, -1, 68, 10000, "33"):
                with self.subTest(gtk4=gtk4, width=invalid), self.assertRaises(ValueError):
                    settings_sheet(dict(layout, spinStepWidth=invalid), gtk4)

    def test_high_contrast_controls_use_resolved_form_colors(self):
        catalog = load_catalog(ROOT)
        profile = catalog.profiles["soft"]
        accent = catalog.tokens["accents"]["blue"]
        for gtk4 in (False, True):
            for mode in ("light", "dark"):
                with self.subTest(gtk4=gtk4, mode=mode):
                    ordinary = compile_settings(profile, accent, mode, False)
                    normal = settings_sheet(ordinary, gtk4)
                    layout = compile_settings(profile, accent, mode, True)
                    css = settings_sheet(layout, gtk4)
                    scale = ".tb-settings-row scale:not(.color):not(:disabled)"
                    slider = scale + ".horizontal:not(.marks-before):not(.marks-after):not(.fine-tune) trough slider"
                    self.assertNotIn(slider, normal)
                    handle = css.split(slider + " {", 1)[1].split("}", 1)[0]
                    self.assertIn(f'background: {layout["paint"]["onAccent"]}', handle)
                    self.assertIn(f'border: 1px solid {layout["paint"]["border"]}', handle)
                    self.assertIn(f'min-width: {layout["indicatorSize"]}px', handle)
                    self.assertIn("box-shadow: none", handle)
                    for sheet, settings in ((normal, ordinary), (css, layout)):
                        trough = sheet.split(scale + " trough {", 1)[1].split("}", 1)[0]
                        self.assertIn(f'background-color: {settings["paint"]["border"]}', trough)
                        self.assertIn("border: none", trough)
                        self.assertIn("box-shadow: none", trough)
                        for orientation, dimension in (("horizontal", "height"), ("vertical", "width")):
                            rule = sheet.split(f"{scale}.{orientation} trough highlight {{", 1)[1].split("}", 1)[0]
                            self.assertIn(f"min-{dimension}: 4px", rule)
                    self.assertNotIn(scale, settings_sheet({k: v for k, v in layout.items() if k != "paint"}, gtk4))
                    selected = scale + " trough highlight {"
                    self.assertNotIn(selected, normal)
                    rule = css.split(selected, 1)[1].split("}", 1)[0]
                    self.assertIn(f'background-color: {layout["paint"]["accent"]}', rule)
                    self.assertIn(f'color: {layout["paint"]["onAccent"]}', rule)
                    self.assertIn("background-image: none", rule)

    def test_high_contrast_fields_keep_one_pixel_of_the_native_box(self):
        catalog = load_catalog(ROOT)
        profile = catalog.profiles["soft"]
        accent = catalog.tokens["accents"]["blue"]
        for gtk4 in (False, True):
            for mode in ("light", "dark"):
                with self.subTest(gtk4=gtk4, mode=mode):
                    layout = compile_settings(profile, accent, mode, True)
                    css = settings_sheet(layout, gtk4)
                    normal = settings_sheet(compile_settings(profile, accent, mode, False), gtk4)
                    border = layout["paint"]["border"]
                    host = "window:not(.tb-settings-window) " if gtk4 else ""
                    dropdown = "dropdown.tb-settings-button > button" if gtk4 else "combobox.tb-settings-button button.combo"
                    fields = f"{host}entry.tb-settings-button, {host}{dropdown} {{"
                    self.assertNotIn(fields, normal)
                    rule = css.split(fields, 1)[1].split("}", 1)[0]
                    self.assertIn(f"border: 1px solid {border}", rule)
                    self.assertIn(f"inset 0 0 0 1px {border}", rule)
                    self.assertNotIn("padding", rule)

    def test_form_weight_and_native_choices_use_common_style(self):
        catalog = load_catalog(ROOT)
        for contrast in (False, True):
            layout = compile_settings(catalog.profiles["soft"], catalog.tokens["accents"]["blue"], "dark", contrast)
            for gtk4 in (False, True):
                with self.subTest(gtk4=gtk4, contrast=contrast):
                    css = settings_sheet(layout, gtk4)
                    weight = f'font-weight: {FORM_STYLE["formStrongWeight"]};'
                    for label in ("label.tb-settings-heading", ".tb-settings-title, headerbar", "button.tb-settings-button > label",
                                  "button.combo cellview", "dropdown.tb-settings-button > button label"):
                        rule = css.split(label, 1)[1].split("}", 1)[0]
                        self.assertIn(weight, rule)
                        self.assertIn("font-size: inherit", rule)
                    for selector in (".tb-settings-choice:not(:disabled) > radio:checked",
                                     ".tb-settings-row:not(:disabled) > check:checked",
                                     ".tb-settings-choice:not(:disabled) > check:indeterminate"):
                        rule = css.split(selector, 1)[1].split("}", 1)[0]
                        self.assertIn('background-color: ' + (layout["paint"]["accent"] if contrast else "@accent_bg_color"), rule)
                        self.assertIn(f'color: {layout["paint"]["onAccent"]}', rule)
                        self.assertIn("box-shadow: none", rule)
                    self.assertIn(f'border-radius: {FORM_STYLE["formCheckRadius"]}px', css)
                    inset = (layout["indicatorSize"] - FORM_STYLE["formRadioDot"]) / 2
                    self.assertIn(f'inset 0 0 0 {inset:g}px', css)
                    self.assertIn(f'inset 0 0 0 {FORM_STYLE["formChoiceStroke"]}px {layout["paint"]["border"]}', css)

    def test_choice_mark_is_local_and_uses_original_selection_color(self):
        catalog = load_catalog(ROOT)
        profile = catalog.profiles["soft"]
        accent = catalog.tokens["accents"]["blue"]
        for gtk4 in (False, True):
            with self.subTest(gtk4=gtk4):
                data = settings_resource(profile, accent, gtk4)
                self.assertNotIn("url(", data)
                self.assertNotIn("@", data)
                self.assertIn(f'background-color: {accent["fill"]}', data)
                options = compile_settings(profile, accent, "light", False)
                self.assertNotEqual(options["paint"]["accent"], accent["fill"])
                custom = "#ebca01"
                sheet = settings_sheet(options, gtk4, selection_color=custom)
                self.assertIn(f'background-color: {custom}', sheet)
                personal = profile | {"palette": {k: v | {"accent": custom, "ink": "#704000"}
                                                  for k, v in profile["palette"].items()}}
                resource = settings_resource(personal, accent, gtk4)
                self.assertIn(f"background-color: {custom}", resource)
                self.assertNotIn("url(", resource)
                self.assertNotIn("@", resource)
                self.assertIn("check:checked:not(:indeterminate)", resource)
                self.assertIn("radio:indeterminate", resource)
                with self.assertRaises(ValueError):
                    settings_sheet(options, gtk4, selection_color="url(bad)")
                for size in (options["indicatorSize"], options["indicatorSize"] + 1):
                    factor = size / FORM_MARK["size"]
                    radius = FORM_MARK["stroke"] * factor / 2
                    css = settings_sheet(dict(options, indicatorSize=size), gtk4)
                    for state in ("tick", "dash"):
                        for x, y in FORM_MARK[state]:
                            disk = f"radial-gradient(circle {radius:g}px at {x * factor:g}px {y * factor:g}px"
                            self.assertIn(disk, css)
                    self.assertNotIn("radial-gradient(circle at", css)
                self.assertIn("background-repeat: no-repeat", sheet)

    def test_resource_follows_resolved_theme_and_version(self):
        catalog = load_catalog(ROOT)
        profile = catalog.profiles["soft"]
        accent = catalog.tokens["accents"]["blue"]
        for gtk4 in (False, True):
            with self.subTest(gtk4=gtk4):
                data = settings_resource(profile, accent, gtk4)
                self.assertTrue(data.startswith("[layout]\nversion=1\n"))
                self.assertIn("horizontal-gap=8\n", data)
                self.assertEqual(data.count("light=.tb-navigation-horizontal"), 1)
                self.assertEqual(data.count("dark=.tb-navigation-horizontal"), 1)
                for orientation in ("horizontal", "vertical"):
                    selector = f".tb-navigation-{orientation} > button.tb-navigation-item"
                    self.assertEqual(data.count(selector + " > box > label { font-weight: bold;"), 2)
                self.assertEqual("border-spacing:" in data, gtk4)
                self.assertNotIn("url(", data)
                self.assertNotIn("@import", data)
                self.assertEqual(settings_resource(profile | dict(controls={}), accent, gtk4),
                                 "[layout]\nversion=0\n")


@unittest.skipUnless(all((BUNDLE / m).is_file() for m in MODULES) and shutil.which("xvfb-run")
                     and shutil.which("cc") and shutil.which("pkg-config"), "需要 GTK 模块、编译器和 Xvfb")
class NativeSettingsTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = root
        self.env = dict(HOME=str(root), TMPDIR=str(root), XDG_DATA_HOME=str(root / "data"),
                        XDG_CACHE_HOME=str(root / "cache"), XDG_CONFIG_HOME=str(root / "config"),
                        XDG_RUNTIME_DIR=str(root), XDG_DATA_DIRS=f"{BUNDLE}:/usr/share",
                        DBUS_SESSION_BUS_ADDRESS="disabled:", GSETTINGS_BACKEND="memory",
                        LANG="C.UTF-8", PATH=os.environ["PATH"], GTK_A11Y="none", GDK_BACKEND="x11",
                        GSK_RENDERER="cairo", GDK_DISABLE="gl,vulkan", GTK3_MODULES=str(BUNDLE / GTK3_MODULE),
                        GIO_EXTRA_MODULES=str((BUNDLE / GTK4_LOADER).parent))

    def run_host(self, host, theme, managed, **overrides):
        env = self.env | dict(GTK_THEME=theme) | overrides
        result = subprocess.run(["xvfb-run", "-a", host, "managed" if managed else "plain"], env=env,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(f"受管={int(managed)} 旁组=0 禁用={int(managed)}", result.stdout)
        self.assertNotIn("CRITICAL", result.stderr)
        return result.stderr

    def test_both_gtk_versions_and_missing_private_resource(self):
        for version, package in ((3, "gtk+-3.0"), (4, "gtk4")):
            with self.subTest(gtk=version):
                flags = subprocess.check_output(["pkg-config", "--cflags", "--libs", package], text=True)
                host = self.root / f"host{version}"
                subprocess.run(["cc", "-std=c11", "-Wno-deprecated-declarations", "-o", host,
                                ROOT / "tests/fixtures/gtk_settings_native.c", *shlex.split(flags)],
                               check=True, timeout=60)
                self.run_host(host, "ThemeBridge-soft-blue", True)
                self.run_host(host, "ThemeBridge-soft-blue", True, TB_TEST_EARLY_GIO="1")
                self.run_host(host, "ThemeBridge-soft-blue", True, TB_TEST_EARLY_GIO="dispatch")
                self.run_host(host, "Adwaita", False, TB_TEST_EARLY_GIO="1")
                self.run_host(host, "Adwaita", False)
                self.run_host(host, "ThemeBridge-soft-blue", False, GTK3_MODULES="", GIO_EXTRA_MODULES="")
                name = "ThemeBridge-user-broken-blue"
                path = self.root / "data/themes" / name
                version_dir = f"gtk-{version}.0"
                source = BUNDLE / "themes/ThemeBridge-soft-blue" / version_dir / "gtk.css"
                folder = path / version_dir
                folder.mkdir(parents=True)
                (folder / "gtk.css").write_text(f'@import url("{source.as_uri()}");\n')
                for content in ("[layout]\nversion=999\n", "[layout]\nversion=1\nhorizontal-gap=-1\n"):
                    (folder / "navigation.ini").write_text(content)
                    self.assertIn("未找到有效的设置资源", self.run_host(host, name, False))

    def test_navigation_weight_survives_host_label_style_changes(self):
        script = ROOT / "tests/fixtures/gtk_navigation_weight.py"
        for version in ("3", "4"):
            for entry in ("native", "preview"):
                with self.subTest(version=version, entry=entry):
                    env = self.env | dict(GTK_THEME="ThemeBridge-soft-blue", GDK_SCALE="2")
                    if entry == "preview":
                        env.update(GTK3_MODULES="", GIO_EXTRA_MODULES="")
                    cmd = ["xvfb-run", "-a", sys.executable, "-I", script, version, entry]
                    result = subprocess.run(cmd, env=env, text=True, capture_output=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertNotIn("CRITICAL", result.stderr)

    def test_pointer_replaces_keyboard_cue_only_for_managed_controls(self):
        command = ["xvfb-run", "-a", sys.executable, "-I", ROOT / "tests/fixtures/gtk_settings_pointer.py"]
        for framework in ("gtk3", "gtk4"):
            with self.subTest(framework=framework):
                result = subprocess.run([*command, framework], env=self.env | dict(GTK_THEME="ThemeBridge-soft-blue"),
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("CRITICAL", result.stderr)

    def test_same_form_reacts_to_logical_font_size_and_preserves_host_requests(self):
        script = ROOT / "tests/fixtures/gtk_settings_height.py"
        for version in ("3", "4"):
            for entrypoint in ("native", "preview"):
                with self.subTest(version=version, entrypoint=entrypoint):
                    env = self.env | dict(GTK_THEME="ThemeBridge-blue", GDK_SCALE="2")
                    if entrypoint == "preview":
                        env.update(GTK3_MODULES="", GIO_EXTRA_MODULES="")
                    command = ["xvfb-run", "-a", "-s", "-screen 0 1200x900x24 -dpi 96",
                               sys.executable, "-I", script, version, entrypoint]
                    process = subprocess.run(command, env=env, capture_output=True, text=True, timeout=30)
                    self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
                    self.assertNotIn("CRITICAL", process.stderr)

    def test_form_rows_preserve_clicks_and_late_list_activation(self):
        command = ["xvfb-run", "-a", sys.executable, "-I", ROOT / "tests/fixtures/gtk_settings_rows.py"]
        for name in ("native", "preview"):
            with self.subTest(runtime=name):
                env = self.env | dict(GTK_THEME="ThemeBridge-soft-blue")
                if name == "preview":
                    env["GIO_EXTRA_MODULES"] = ""
                result = subprocess.run([*command, name], env=env, capture_output=True, text=True, timeout=20)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn("CRITICAL", result.stderr)

    def test_existing_local_gtk_symbols(self):
        code = """import ctypes, os, sys
from pathlib import Path
lib = ctypes.CDLL("libgtk-4.so.1", mode=os.RTLD_LOCAL | os.RTLD_LAZY)
assert lib.gtk_get_major_version() == 4
assert not hasattr(ctypes.CDLL(None), "gtk_get_major_version")
from gi.repository import Gio
Gio.Vfs.get_default()
assert sys.argv[1] in Path("/proc/self/maps").read_text()
"""
        subprocess.run([sys.executable, "-I", "-c", code, BUNDLE / GTK4_MODULE],
                       env=self.env, check=True, timeout=15)

    def test_gio_alone_does_not_load_gtk(self):
        code = """from gi.repository import Gio
from pathlib import Path
Gio.Vfs.get_default()
maps = Path('/proc/self/maps').read_text()
assert 'libgtk-4.so' not in maps and 'libthemebridge-gtk4.so' not in maps
"""
        subprocess.run([sys.executable, "-c", code], env=self.env, check=True, timeout=10)
