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
