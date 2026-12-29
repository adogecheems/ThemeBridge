# SPDX-License-Identifier: GPL-3.0-or-later
"""检查主题文件与原生视觉基准相互独立，GTK 和 Qt 接收同一套规则。"""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from themebridge import visual
from themebridge.catalog import load_catalog
from themebridge.custom_gtk import gtk3_overrides, render_tokens
from themebridge.packages import read_theme, register
from tools.tokens import kebab, render_qt, render_sass

ROOT = Path(__file__).resolve().parents[1]


class SharedVisualTests(unittest.TestCase):
    def setUp(self):
        self.catalog = load_catalog(ROOT)

    def test_builtin_edits_do_not_redefine_native_defaults(self):
        # 内置主题允许自定义。用其第一项作判据会吞掉用户的同色覆盖。
        reference = deepcopy(visual.NATIVE_PALETTE)
        profile = self.catalog.profiles["standard"]
        profile["palette"]["light"]["window"] = "#123456"
        profile["palette"]["dark"]["border"] = "#eeEEEE"
        css = render_tokens(profile)
        self.assertIn("--window-bg-color: #123456;", css)
        self.assertIn("--border-color: #eeEEEE;", css)
        self.assertIn("@define-color window_bg_color #123456;", gtk3_overrides(profile, False))
        self.assertIn("@define-color tb_border #eeEEEE;", gtk3_overrides(profile, True))
        cpp = render_qt(self.catalog)
        styles, native = cpp.split("namespace ThemeBridgeVisual {")
        self.assertIn("0x123456", styles)
        self.assertNotIn("0x123456", native)
        self.assertIn("0xfafafb", native)
        self.assertEqual(visual.NATIVE_PALETTE, reference)
        self.assertEqual(visual.native_colors({"window": "#FAFAFB"}, False), {})

    def test_surface_weights_and_feedback_order(self):
        expected = {"browse": (2, 2, 6, 6), "card": (1, 1, 4, 5), "sidebar": (5, 5, 18, 18),
                    "bar": (4, 4, 14, 14), "tab": (8, 7, 28, 27)}
        for role, values in expected.items():
            self.assertEqual(tuple(visual.surface_weight(n, role, dark)
                                   for n in (4, 15) for dark in (False, True)), values)
            for dark in (False, True):
                self.assertEqual(visual.surface_weight(0, role, dark), 0)
                self.assertLessEqual(visual.surface_weight(100, role, dark), 100)
        for key in ("soft", "enhanced"):
            mix = self.catalog.profiles[key]["mix"]
            hover, selected, over = (mix[k] for k in ("hover", "selected", "selectedHover"))
            self.assertLess(hover, visual.press_weight(hover, selected))
            self.assertLess(visual.press_weight(hover, selected), selected)
            self.assertLess(selected, over)
            self.assertLess(over, visual.pressed_weight(selected, over))

    def test_tinted_press_is_clamped_and_window_uses_integer_weights(self):
        profile = self.catalog.profiles["enhanced"]
        for selected, hovered, press in ((30, 38, 46), (20, 100, 100), (80, 35, 0)):
            with self.subTest(selected=selected, hovered=hovered):
                profile["mix"].update(selected=selected, selectedHover=hovered)
                self.assertIn(f"--themebridge-gtk-press-weight: {press}%;", render_tokens(profile))
                for dark in (False, True):
                    css = gtk3_overrides(profile, dark)
                    self.assertIn(f"tb_selected_active alpha(@accent_bg_color, {press / 100});", css)
                    self.assertIn(f"tb_state_active alpha(@accent_bg_color, {(12 + selected + 1) // 2 / 100});", css)
        self.assertEqual([visual.window_tint(n) for n in (0, 1, 2, 3, 4, 5, 15, 100)],
                         [0, 0, 1, 1, 2, 2, 6, 40])
        self.assertIn("windowShare = 40;", render_qt(self.catalog))

    def test_native_geometry_for_compact_controls_is_independent(self):
        profile = self.catalog.profiles["soft"]
        profile["metrics"].update(controlHeight=44, radius=14, cardRadius=14)
        self.catalog.profiles["standard"]["metrics"].update(controlHeight=36, radius=10)
        gtk = render_tokens(profile)
        self.assertIn("--themebridge-gtk-token-control-height: 44px;", gtk)
        self.assertIn("--tb-compact-height: 34px;", gtk)
        self.assertIn("--tb-compact-radius: 9px;", gtk)
        self.assertIn("padding-top: 7px;", gtk3_overrides(profile, False))
        cpp = render_qt(self.catalog).split("namespace ThemeBridgeVisual {")[1]
        self.assertIn("controlHeight = 34;", cpp)
        self.assertIn("radius = 9;", cpp)

    def test_inherited_button_states_use_same_weights_as_overrides(self):
        style = register(self.catalog, read_theme(ROOT / "tests/fixtures/lakeside.tbtheme"))
        profile = self.catalog.profiles[style]
        css = render_tokens(profile)
        gtk = gtk3_overrides(profile, True)
        cpp = render_qt(self.catalog)
        for name, weight in (("hover", 6), ("press", 22)):
            self.assertIn(f"--tb-button-{name}: {weight}%;", css)
            self.assertIn(f"var(--window-fg-color) {weight}%, #314b60", css)
            for color in ("#314b60", "#34404b"):
                self.assertIn(f"mix({color}, @window_fg_color, {weight / 100})", gtk)
            self.assertIn(f"button{name.title()} = {weight};", cpp)

    def test_generator_propagates_duration_and_easing(self):
        with patch.object(visual, "BUTTON_DURATION", 170), \
                patch.object(visual, "BUTTON_EASING", (.2, .4, .6, .8)):
            sass = render_sass(self.catalog.resolve())
            cpp = render_qt(self.catalog)
        self.assertIn("$button-duration: 170ms;", sass)
        self.assertIn("$button-easing: cubic-bezier(0.2, 0.4, 0.6, 0.8);", sass)
        self.assertIn("buttonDuration = 170;", cpp)
        self.assertIn("buttonEasing[] = {0.2, 0.4, 0.6, 0.8};", cpp)

    def test_layout_is_explicit_and_shared_across_templates(self):
        header = (ROOT / "engines/themebridge-qt/common/theme.h").read_text()
        with patch.dict(visual.LAYOUT, navigationInset=11, actionHeight=61):
            cpp = render_qt(self.catalog)
            sass = render_sass(self.catalog.resolve())
            for profile in self.catalog.profiles.values():
                css = render_tokens(profile)
                for name, px in visual.LAYOUT.items():
                    with self.subTest(name=name):
                        self.assertIn(f"inline constexpr int {name} = {px};", cpp)
                        self.assertIn(f"THEMEBRIDGE_DIMENSION({name})", header)
                        self.assertIn(f"$tb-{kebab(name)}: {px}px;", sass)
                        self.assertIn(f"--tb-{kebab(name)}: {px}px;", css)
