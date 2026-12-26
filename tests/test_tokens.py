# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared token compiler tests. No GUI or installed themes required."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from themebridge.catalog import Catalog
from tools import tokens


class TokenTests(unittest.TestCase):
    def setUp(self):
        self.styles = json.loads((ROOT / "styles.json").read_text(encoding="utf-8"))
        self.data = json.loads((ROOT / "tokens.json").read_text(encoding="utf-8"))

    def test_engine_inputs_are_current(self):
        self.assertEqual(tokens.generate(ROOT, check=True), [])

    def test_every_accent_has_light_and_dark_ink(self):
        rendered = tokens.render(self.data)
        sass = rendered[tokens.GTK / "sass/_accent.scss.in"]
        cpp = rendered[tokens.QT / "tokens.h"]
        for name, color in self.data["accents"].items():
            roles = [color[k] for k in ("fill", "light", "dark")]
            self.assertIn(f"'{name}': ({', '.join(roles)})", sass)
            rgb = ", ".join("0x" + v[1:] for v in roles)
            self.assertIn(f'{{"{name}", {rgb}}}', cpp)

    def test_custom_values_reach_all_backends(self):
        self.data["metrics"].update(radius=8, cardRadius=11, controlHeight=36, barHeight=48)
        self.data["mix"].update(surface=6, hover=12, selected=23)
        rendered = tokens.render(self.data)
        sass = rendered[tokens.GTK / "sass/_accent.scss.in"]
        cpp = rendered[tokens.QT / "tokens.h"]
        css = rendered[tokens.GTK / "theme-light/gtk4/tokens.css"]
        self.assertIn("$selected: 23;", sass)
        self.assertIn("$control-height: 36px;", sass)
        self.assertIn(f'{{"{Catalog.default}", 8, 11, 36, 48, 6, 12, 23,', cpp)
        self.assertIn("--themebridge-gtk-token-control-height: 36px;", css)
        self.assertIn("--themebridge-gtk-token-bar-height: 48px;", css)
        self.assertIn("--themebridge-gtk-token-selected: 23%;", css)
        self.assertIn("--themebridge-gtk-token-card-radius: 11px;", css)

    def test_runtime_style_table_matches_gtk_catalog(self):
        # Overlapping, hyphenated names cannot use a prefix match.
        for key, radius in (("sample", 7), ("sample-dense", 5)):
            self.styles[key] = {"name": key, "description": key,
                                "metrics": {"radius": radius}, "mix": {"hover": 19}}
        catalog = Catalog(self.data, self.styles)
        cpp = tokens.render(self.data, self.styles)[tokens.QT / "tokens.h"]
        for style in catalog.styles:
            profile = catalog.resolve(style)
            values = [profile[group][role] for group, roles in
                      (("metrics", tokens.METRICS), ("mix", tokens.MIX)) for role in roles]
            marker = '{"' + style + '", ' + ", ".join(map(str, values)) + ", {"
            table = cpp.split(marker, 1)[1].split("}}", 1)[0]
            for accent in tokens.ACCENTS:
                for dark in (False, True):
                    self.assertIn('"' + catalog.theme_name(accent, dark, style) + '"', table)
            css = tokens.render(profile)[tokens.GTK / "theme-light/gtk4/tokens.css"]
            self.assertIn(f'--themebridge-gtk-token-radius: {profile["metrics"]["radius"]}px;', css)
            self.assertIn(f'--themebridge-gtk-token-hover: {profile["mix"]["hover"]}%;', css)

    def test_invalid_data_rejected(self):
        for path, value in [(("accents", "pink", "fill"), "#ffooo0"),
                            (("accents", "blue", "dark"), "#abc"),
                            (("mix", "selectedHover"), 101), (("mix", "hover"), False),
                            (("metrics", "controlHeight"), 4), (("metrics", "radius"), 129)]:
            with self.subTest(path=path):
                data = deepcopy(self.data)
                node = data
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = value
                with self.assertRaises(ValueError):
                    tokens.render(data)

    def test_check_detects_stale_inputs_without_overwriting(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tokens.json").write_text(json.dumps(self.data))
            (root / "styles.json").write_text(json.dumps(self.styles))
            for relative in tokens.render(self.data):
                (root / relative).parent.mkdir(parents=True, exist_ok=True)
            tokens.generate(root)
            self.assertEqual(tokens.generate(root), [])
            target = tokens.QT / "tokens.h"
            (root / target).write_text("manual change")
            self.assertEqual(tokens.generate(root, check=True), [target])
            self.assertEqual((root / target).read_text(), "manual change")
            self.assertEqual(tokens.generate(root), [target])
            self.assertEqual(tokens.generate(root, check=True), [])


if __name__ == "__main__":
    unittest.main()
