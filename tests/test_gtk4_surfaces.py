# SPDX-License-Identifier: GPL-3.0-or-later
"""检查 GTK 4 共用的浏览与编辑分区、个人配色及交互强度。"""
from pathlib import Path
import re
import unittest

from themebridge.catalog import load_catalog
from themebridge.custom_gtk import overlay_sheets, render_tokens


class Gtk4SurfaceTests(unittest.TestCase):
    def setUp(self):
        self.profiles = load_catalog(Path(__file__).resolve().parents[1]).profiles

    def test_layered_surfaces_are_independent_of_native_geometry(self):
        self.assertEqual(overlay_sheets(self.profiles["standard"]), ())
        for variant, browse, bar, sidebar, tabs, cards in (
            ("soft", 2, 4, 5, (8, 7), (1, 1)),
            ("enhanced", 6, 14, 18, (28, 27), (4, 5)),
        ):
            profile = self.profiles[variant]
            self.assertIn("tinted.css", overlay_sheets(profile))
            self.assertEqual("relaxed.css" in overlay_sheets(profile), variant == "soft")
            css = render_tokens(profile)
            light, dark = css.split("prefers-color-scheme: dark")
            for mode, section, base in ((0, light, "@card_bg_color"), (1, dark, "#333337")):
                with self.subTest(variant=variant, dark=mode):
                    for role, weight in (("browse", browse), ("bar", bar), ("sidebar", sidebar), ("tab", tabs[mode])):
                        self.assertIn(f"--tb-{role}-weight: {weight}%;", section)
                    self.assertIn(f"--card-bg-color: color-mix(in srgb, @accent_bg_color {cards[mode]}%, {base});", section)

    def test_palette_overrides_are_local_to_each_role_and_scheme(self):
        profile = self.profiles["enhanced"]
        profile["palette"]["light"]["view"] = "#123456"
        profile["palette"]["dark"]["base"] = "#654321"
        light, dark = render_tokens(profile).split("prefers-color-scheme: dark")
        self.assertIn("@define-color view_bg_color #123456;", light)
        self.assertIn("--tb-browse-weight: 0%;", light)
        self.assertIn("--card-bg-color: color-mix(", light)
        self.assertIn("--tb-browse-weight: 6%;", dark)
        self.assertIn("--card-bg-color: #654321;", dark)
        self.assertNotIn("--card-bg-color: color-mix(", dark)

    def test_hover_and_press_are_distinct_from_selection(self):
        for variant, hover, active, selected_active in (
            ("soft", "currentColor", 12, 31), ("enhanced", "@accent_bg_color", 21, 46)
        ):
            with self.subTest(variant=variant):
                css = render_tokens(self.profiles[variant])
                self.assertIn(f"--tb-hover-ink: {hover};", css)
                self.assertIn(f"--tb-press-weight: {active}%;", css)
                self.assertIn(f"--themebridge-gtk-press-weight: {selected_active}%;", css)

    def test_legacy_views_share_browse_and_selection_without_targeting_documents(self):
        root = Path(__file__).resolve().parents[1]
        css = (root / "engines/themebridge-gtk/src/theme-light/gtk4/tinted.css").read_text()
        for rule, state in (("--view-bg-color: var(--tb-browse);", ""),
                            ("background-color: var(--tb-selected);", ":selected")):
            with self.subTest(rule=rule):
                self.assertIn(rule, css)
                selectors = css.split(rule, 1)[0].rsplit("}", 1)[-1].split("{", 1)[0]
                for node in ("iconview", "treeview.view"):
                    self.assertRegex(selectors, rf"\b{re.escape(node)}[^,]*{state}\s*(?:,|$)")
                self.assertNotIn("textview", selectors)
                self.assertNotRegex(selectors, r"(?:^|,)\s*\.view\b")
