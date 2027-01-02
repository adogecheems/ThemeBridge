# SPDX-License-Identifier: GPL-3.0-or-later
"""GTK 3 的浏览区、卡片、选择状态和紧凑工具栏。"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from themebridge.catalog import load_catalog
from themebridge.custom_gtk import gtk3_overrides

ROOT = Path(__file__).resolve().parents[1]


class Gtk3SurfaceTests(unittest.TestCase):
    def setUp(self):
        self.profiles = load_catalog(ROOT).profiles

    def test_browse_and_card_start_from_separate_neutral_surfaces(self):
        for style, view, light, dark in (("soft", 0.02, 0.01, 0.01), ("enhanced", 0.06, 0.04, 0.05)):
            for is_dark, base, card in ((False, "#ffffff", light), (True, "#333337", dark)):
                with self.subTest(style=style, dark=is_dark):
                    css = gtk3_overrides(self.profiles[style], is_dark)
                    self.assertNotIn("@define-color view_bg_color", css)
                    self.assertIn(f"tb_browse mix(@view_bg_color, @accent_bg_color, {view});", css)
                    self.assertIn(f"card_bg_color mix({base}, @accent_bg_color, {card});", css)
                    for state in ("tb_tree_selected", "tb_tree_selected_hover"):
                        self.assertRegex(css, rf"{state} [^;]*mix\(@tb_browse, @accent_bg_color,")
        for is_dark in (False, True):
            css = gtk3_overrides(self.profiles["standard"], is_dark)
            self.assertNotIn("@define-color tb_browse", css)
            self.assertNotIn("@define-color card_bg_color", css)

    def test_personal_view_and_card_have_priority_in_their_own_scheme(self):
        profile = self.profiles["enhanced"]
        profile["palette"]["dark"]["base"] = "#3a3b3c"
        profile["palette"]["light"]["view"] = "#f0f4f8"
        light, dark = (gtk3_overrides(profile, mode) for mode in (False, True))
        self.assertIn("@define-color view_bg_color #f0f4f8;", light)
        self.assertIn("tb_browse @view_bg_color;", light)
        self.assertIn("card_bg_color mix(", light)
        self.assertIn("card_bg_color #3a3b3c;", dark)
        self.assertIn("tb_browse mix(", dark)
        profile["mix"]["surface"] = 0
        self.assertNotIn("@define-color card_bg_color", gtk3_overrides(profile, False))

    def test_hover_selection_and_press_are_distinct(self):
        for style, ink, hover, press, checked, pressed in (
                ("soft", "window_fg_color", 0.07, 0.12, 0.17, 0.31),
                ("enhanced", "accent_bg_color", 0.12, 0.21, 0.30, 0.46)):
            with self.subTest(style=style):
                css = gtk3_overrides(self.profiles[style], False)
                self.assertIn(f"tb_state_hover alpha(@{ink}, {hover});", css)
                self.assertIn(f"tb_state_active alpha(@accent_bg_color, {press});", css)
                self.assertIn(f"tb_selected alpha(@accent_bg_color, {checked});", css)
                self.assertIn(f"tb_selected_active alpha(@accent_bg_color, {pressed});", css)
                self.assertIn("tb_checked @tb_selected;", css)
                self.assertIn("tb_tab_checked_active @tb_selected_active;", css)

    def test_tree_hover_composites_translucent_default_foreground_once(self):
        soft = self.profiles["soft"]
        self.assertIn("tb_tree_hover mix(@tb_browse, @window_fg_color, 0.056);", gtk3_overrides(soft, False))
        self.assertIn("mix(@tb_browse, @window_fg_color, 0.07)", gtk3_overrides(soft, True))
        soft["palette"]["light"]["text"] = "#030304"
        self.assertIn("tb_tree_hover mix(@tb_browse, @window_fg_color, 0.07);", gtk3_overrides(soft, False))
        self.assertIn("tb_tree_hover mix(@tb_browse, @accent_bg_color, 0.12);",
                      gtk3_overrides(self.profiles["enhanced"], False))

    def test_dark_tree_fallback_respects_explicit_ink_and_palette(self):
        for style in ("standard", "soft", "enhanced"):
            profile = self.profiles[style]
            self.assertNotIn("shade(currentColor", gtk3_overrides(profile, False))
            for role in ("view", "text", "accent"):
                palette = profile["palette"]
                changed = palette["dark"] | {role: "#303050", **({"ink": "#ffeeaa"} if role == "accent" else {})}
                custom = profile | {"palette": palette | {"dark": changed}}
                self.assertNotIn("shade(currentColor", gtk3_overrides(custom, True))
            profile["mix"]["selectedText"] = 28
            self.assertNotIn("shade(currentColor", gtk3_overrides(profile, True))

    def test_dark_tree_fallback_in_gtk(self):
        # 模拟应用在深色树表上强制纯黑文字。保留不同前景的原底色，核对各状态可辨。
        path = os.pathsep.join((str(ROOT / "build/bin"), os.environ["PATH"]))
        if any(not shutil.which(name, path=path) for name in ("xvfb-run", "Xvfb", "xauth")):
            self.skipTest("未找到独立的 Xvfb 测试环境")
        script = """
import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk
from pathlib import Path
from themebridge.catalog import load_catalog
from themebridge.custom_gtk import gtk3_overrides
profiles = load_catalog(Path.cwd()).profiles
for style in ('standard', 'soft', 'enhanced'):
    css = '@define-color accent_bg_color #d56199; @define-color view_bg_color #1d1d20;'
    css += gtk3_overrides(profiles[style], True)
    black_fills = set()
    for state in ('row', 'hover', 'selected', 'selected_hover', 'backdrop'):
        for ink in ('white', '#777777', '#010000', '#760042', '#24a148', 'black'):
            provider = Gtk.CssProvider()
            rule = 'treeview {color: %s; background-color: @tb_tree_%s;}' % (ink, state)
            provider.load_from_data((css + rule).encode())
            tree = Gtk.TreeView()
            context = tree.get_style_context()
            context.add_provider(provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            color = context.get_property('background-color', context.get_state())
            rgb = (color.red, color.green, color.blue)
            if ink == 'white':
                normal = rgb
            if ink == 'black':
                # 每个通道至少为 #767676 的亮度，黑字对比度超过 4.5∶1。
                assert min(rgb) >= 118 / 255, (style, state, ink, rgb)
                black_fills.add(tuple(round(c * 255) for c in rgb))
            else:
                assert rgb == normal, (style, state, ink, rgb)
    assert len(black_fills) == 5, (style, black_fills)
"""
        with tempfile.TemporaryDirectory() as home:
            env = dict(HOME=home, PATH=path, GSETTINGS_BACKEND="memory", GDK_BACKEND="x11",
                       NO_AT_BRIDGE="1", GTK_THEME="Adwaita", XDG_CONFIG_HOME=home)
            subprocess.run(["xvfb-run", "-a", "-w", "1", sys.executable, "-c", script],
                           cwd=ROOT, env=env, check=True, timeout=40)

    def test_toolbar_keeps_compact_icon_buttons_inside_tool_items(self):
        profile = self.profiles["soft"]
        for height in (40, 44):
            profile["metrics"]["controlHeight"] = height
            css = gtk3_overrides(profile, False)
            selector = "box:not(.linked) > button.image-button:not(.text-button)"
            self.assertIn(f"min-width: {height - 10}px;", css.split(selector, 1)[1].split("}", 1)[0])
            for scope in ("toolbar ", "headerbar ", "actionbar ", ".primary-toolbar "):
                compact = css.split(scope + selector, 1)[1].split("}", 1)[0]
                self.assertIn("min-width: 24px;", compact)

    def test_file_chooser_has_its_own_native_selection(self):
        for dark, focus in ((False, "#636363"), (True, "#cecece")):
            standard = self.profiles["standard"]
            css = gtk3_overrides(standard, dark)
            self.assertIn(f"tb_file_focus {focus};", css)
            self.assertIn("tb_file_selected mix(@view_bg_color, #959595, 0.25);", css)
            self.assertIn("tb_file_selected_hover mix(@view_bg_color, #959595, 0.32);", css)
            self.assertRegex(css, r"tb_tree_selected [^;]*mix\(@view_bg_color, @accent_bg_color,")
            for style in ("soft", "enhanced"):
                css = gtk3_overrides(self.profiles[style], dark)
                self.assertNotIn("tb_file_selected", css)
                self.assertIn("dialog.background { background-color: mix(@window_bg_color,", css)
            standard["palette"]["dark" if dark else "light"]["view"] = "#456789"
            self.assertNotIn("tb_file_selected", gtk3_overrides(standard, dark))

    def test_tree_sidebar_has_its_own_surface_and_restores_browse(self):
        path = os.pathsep.join((str(ROOT / "build/bin"), os.environ["PATH"]))
        bundle = ROOT/"build/bundle"
        if not (bundle/"themes/ThemeBridge-standard-pink").is_dir() or any(
                not shutil.which(name, path=path) for name in ("xvfb-run", "Xvfb", "xauth")):
            self.skipTest("请先构建 GTK 主题包并准备 Xvfb")
        script = """
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
settings = Gtk.Settings.get_default()
settings.set_property("gtk-enable-animations", False)
tree = Gtk.TreeView()
context = tree.get_style_context()
def background(state):
    return context.get_property("background-color", state).to_string()
for variant in ("standard-", "soft-", ""):
    for mode in ("", "-dark"):
        theme = "ThemeBridge-" + variant + "pink" + mode
        settings.set_property("gtk-theme-name", theme)
        browse = background(Gtk.StateFlags.NORMAL)
        context.add_class("sidebar")
        for flag, role in ((Gtk.StateFlags.NORMAL, "sidebar_bg_color"),
                           (Gtk.StateFlags.BACKDROP, "sidebar_backdrop_color")):
            found, expected = context.lookup_color(role)
            actual = background(flag)
            assert found and actual == expected.to_string(), (theme, role, actual, expected.to_string())
        assert background(Gtk.StateFlags.NORMAL) != browse, (theme, browse)
        context.remove_class("sidebar")
        assert background(Gtk.StateFlags.NORMAL) == browse
"""
        with tempfile.TemporaryDirectory() as home:
            env = dict(HOME=home, PATH=path, LANG="C.UTF-8", GSETTINGS_BACKEND="memory",
                       XDG_CONFIG_HOME=home, XDG_DATA_DIRS=f"{bundle}:/usr/share", NO_AT_BRIDGE="1",
                       GDK_BACKEND="x11", DBUS_SESSION_BUS_ADDRESS=f"unix:path={home}/disabled")
            result = subprocess.run(["xvfb-run", "-a", "-w", "1", sys.executable, "-c", script],
                                    cwd=ROOT, env=env, capture_output=True, text=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("Theme parsing error", result.stderr)

    def test_file_chooser_spacing_and_module_restore(self):
        from themebridge.engines import GTK3_MODULE

        path = os.pathsep.join((str(ROOT / "build/bin"), os.environ["PATH"]))
        module = ROOT / "build/bundle" / GTK3_MODULE
        if not module.is_file() or any(not shutil.which(name, path=path)
                                       for name in ("xvfb-run", "Xvfb", "xauth")):
            self.skipTest("请先构建 GTK 主题包并准备 Xvfb")
        # 自定义预览树表和应用明确指定的文件名留白不得被接管。
        script = """
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk
settings = Gtk.Settings.get_default()
settings.set_property("gtk-enable-animations", False)
settings.set_property("gtk-font-name", "Sans 8")
fallback = Gtk.CssProvider()
fallback.load_from_data(b"filechooser treeview.view { -GtkTreeView-vertical-separator: 77; }")
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), fallback,
                                         Gtk.STYLE_PROVIDER_PRIORITY_THEME - 1)
win = Gtk.FileChooserDialog(action=Gtk.FileChooserAction.OPEN)
chooser = next(c for c in win.get_content_area().get_children() if isinstance(c, Gtk.FileChooserWidget))
prefs = Gio.Settings.new("org.gtk.Settings.FileChooser")
split = chooser.get_template_child(Gtk.FileChooserWidget, "browse_widgets_hpaned")
original = prefs.get_int("sidebar-width")
sidebar = split.get_child1()
label = chooser.get_template_child(Gtk.FileChooserWidget, "list_name_renderer")
tree = chooser.get_template_child(Gtk.FileChooserWidget, "browse_files_tree_view")
preview, other = Gtk.TreeView(model=Gtk.ListStore(str)), Gtk.CellRendererText()
preview.get_model().append(["一"])
preview.get_model().append(["二"])
preview.set_grid_lines(Gtk.TreeViewGridLines.BOTH)
preview.append_column(Gtk.TreeViewColumn("文件", other, text=0))
win.set_preview_widget(preview)
win.set_preview_widget_active(True)
win.show_all()

def switch(theme, expected):
    settings.set_property("gtk-theme-name", theme)
    loop = GLib.MainLoop()
    GLib.timeout_add(160, loop.quit)
    loop.run()
    assert label.get_padding() == expected, (theme, label.get_padding())
    assert other.get_padding() == (2, 2), other.get_padding()
    if theme.startswith("ThemeBridge"):
        assert tree.style_get_property("vertical-separator") == 15
        assert preview.style_get_property("vertical-separator") != 15

switch("ThemeBridge-pink", (0, 0))
# 横线计入命中步距，竖线不额外占用高度。动态切换要更新已有列的尺寸请求。
def row_step(lines):
    preview.set_grid_lines(lines)
    loop = GLib.MainLoop()
    GLib.timeout_add(130, loop.quit)
    loop.run()
    return preview.get_background_area(Gtk.TreePath.new_from_indices([1]), None).y

pitch = row_step(Gtk.TreeViewGridLines.BOTH)
assert pitch > 0
for mode in (Gtk.TreeViewGridLines.NONE, Gtk.TreeViewGridLines.HORIZONTAL,
             Gtk.TreeViewGridLines.VERTICAL, Gtk.TreeViewGridLines.BOTH):
    assert row_step(mode) == pitch, (mode, pitch, row_step(mode))
natural = sidebar.get_preferred_width()[1]
assert split.get_position() == natural, (split.get_position(), natural)
assert prefs.get_int("sidebar-width") == original
switch("HighContrast", (2, 2))
assert split.get_position() == original, (split.get_position(), original, sidebar.get_preferred_width())
switch("ThemeBridge-soft-pink", (0, 0))
assert split.get_position() == natural
win.hide()
assert prefs.get_int("sidebar-width") == original
win.show()
switch("ThemeBridge-soft-pink", (0, 0))
assert split.get_position() == natural
split.set_position(222)
label.set_padding(7, 3)
switch("Adwaita", (7, 3))
switch("ThemeBridge-standard-pink", (7, 3))
assert split.get_position() == 222
win.hide()
assert prefs.get_int("sidebar-width") == 222
win.destroy()
"""
        with tempfile.TemporaryDirectory() as home:
            env = dict(HOME=home, PATH=path, LANG="zh_CN.UTF-8", GSETTINGS_BACKEND="memory", GDK_BACKEND="x11",
                       NO_AT_BRIDGE="1", GTK3_MODULES=str(module), XDG_CONFIG_HOME=home,
                       XDG_DATA_DIRS=f"{ROOT / 'build/bundle'}:/usr/share",
                       DBUS_SESSION_BUS_ADDRESS=f"unix:path={home}/disabled")
            result = subprocess.run(["xvfb-run", "-a", "-w", "1", sys.executable, "-c", script],
                                    cwd=ROOT, env=env, capture_output=True, text=True, timeout=45)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("Theme parsing error", result.stderr)
