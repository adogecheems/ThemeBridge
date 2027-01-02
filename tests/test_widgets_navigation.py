# SPDX-License-Identifier: GPL-3.0-or-later
"""以相同委托核对 Qt 5 和 Qt 6 的尺寸、命中和键鼠切换。"""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

from tools.visual.navigation_profile import encode, profile, read_theme, runtime_layout, settings_layout

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures"
BUNDLE = Path(os.getenv("THEMEBRIDGE_WIDGETS_BUILD", ROOT / "build/bundle/qt")).resolve()


class SettingsListTests(unittest.TestCase):
    def test_navigation(self):
        if not shutil.which("xvfb-run") or not shutil.which("xauth"):
            self.skipTest("需独立 Xvfb 及 xauth")
        theme = read_theme(FIXTURES / "settings.tbtheme")
        for major in (5, 6):
            folder = BUNDLE / f"qt{major}"
            if not (folder / "styles" / f"libthemebridgeqt{major}.so").is_file():
                self.skipTest(f"请先构建 Qt {major} 样式")
            with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp:
                flags = subprocess.check_output(["pkg-config", "--cflags", "--libs",
                                                 f"Qt{major}Widgets", f"Qt{major}Test", "xtst", "x11"], text=True)
                probe = Path(tmp) / "probe"
                subprocess.run(["c++", "-std=c++17", "-fPIC", FIXTURES / "widgets_navigation.cpp",
                                "-o", probe, *shlex.split(flags)], check=True)
                for variant in ("standard", "wide"):
                    data = profile(theme, variant)
                    for host in (0, 19):
                        with self.subTest(major=major, variant=variant, host=host):
                            env = dict(HOME=tmp, PATH=os.environ["PATH"], XDG_RUNTIME_DIR=tmp,
                                       GSETTINGS_BACKEND="memory", DBUS_SESSION_BUS_ADDRESS="disabled:",
                                       QT_SCALE_FACTOR="2" if variant == "wide" else "1",
                                       QT_PLUGIN_PATH=str(folder), QT_STYLE_OVERRIDE="ThemeBridgeQt",
                                       THEMEBRIDGE_NAVIGATION=encode(data), HOST_SPACING=str(host))
                            layout = settings_layout(theme, variant)
                            if not host:
                                layout = runtime_layout(dict(native=False, navigation=dict(theme=theme, variant=variant),
                                                             scheme="default", accent="blue", high_contrast=variant == "wide"))
                                env["SAMPLE_PAINT"] = "1"
                            env["THEMEBRIDGE_SETTINGS_LAYOUT"] = encode(layout)
                            result = subprocess.check_output(["xvfb-run", "-a", probe], env=env,
                                                             text=True, timeout=30)
                            run = json.loads(result)
                            self.assertTrue(run["qt"].startswith(f"{major}."))
                            self.assertEqual(run["horizontal"]["scale"], 2 if variant == "wide" else 1)
                            self.check_list(data, run)
                            if not host:
                                colors = layout["paint"]
                                controls = run["controls"]
                                inset, width = layout["actionSpacing"], controls["width"]
                                quarter = inset + (width - 2 * inset) // 4
                                self.assertEqual(controls["centers"], [
                                    inset, quarter, width - inset, width - inset, width - quarter, inset])
                                if variant == "standard":
                                    self.assertEqual(controls["fills"], [controls["accent"]] * 3)
                                keys = ("window", "window", "card", "border", "border", "card",
                                        "accent", "button", "button", "button")
                                self.assertEqual(run["surfaces"], [colors[k] for k in keys])
                                popup = run["popup"]
                                for condition in ("open", "canceled", "chosen", "buddy", "pending", "commit", "default", "hints"):
                                    self.assertTrue(popup[condition], popup)
                                self.assertEqual(popup["width"], run["fields"][0])
                                self.assertEqual(popup["height"], layout["controlHeight"])
                                self.assertEqual(popup["total"], popup["height"] * 2)
                                self.assertLessEqual(popup["overlap"], 0)
                            state = data["horizontal"]["states"]
                            self.assertEqual([sample[1:] for sample in run["edge"]],
                                             [[state["normal"]["fill"], 1], [state["hover"]["fill"], 0]] * 2)
                            self.assertEqual([run["edge"][1][0] - run["edge"][0][0],
                                              run["edge"][2][0] - run["edge"][3][0]], [1, 1])
                            if host:
                                self.assertEqual(run["column"][0], run["column"][1])
                            self.assertEqual(run["form"], [60, 42 if host else 40, 60, 12, 6, 6, 0, 0, 14])
                            self.assertEqual(run["layout"][:6], [0, 0, 0, 0, 0, 150])
                            self.assertEqual(run["fields"], [144, 136, 40, 40, 6, 0, 0])
                            short, current, ink, gap = run["feedback"]
                            self.assertGreater(current, short)
                            self.assertGreaterEqual(current, ink)
                            self.assertEqual(gap, 6)
                            self.assertEqual(run["restored"], [host, True, 45, host, 0, 3])
                            # 保留应用指定的高度。短按钮只按标签及其内距申请空间。
                            width, label = run["layout"][6:]
                            self.assertLessEqual(abs(width - max(40, label + 34)), 2)

    def check_list(self, data, run):
        for orientation in ("horizontal", "vertical"):
            result = run[orientation]
            colors = data[orientation]["states"]
            self.assertEqual(result["hits"], [0, 0, -1, -1])
            self.assertEqual([result[k] for k in ("held", "canceled", "clicked")], [0, 0, 1])
            self.assertEqual(result["focus"], result["row"])
            label = result["text"]
            self.assertGreater(result["baseline"] + result["frame"], label[1])
            self.assertLess(result["baseline"] + result["frame"], label[1] + label[3])
            selected = colors["selected+focus"]
            transparent, solid, alpha = result["glyph"]
            self.assertEqual(transparent, selected["fill"])
            self.assertEqual(solid, selected["text"])
            self.assertEqual(result["art"][1:], ["#2e3436", "#f08040"])
            for i in (1, 3, 5):
                base = int(transparent[i:i+2], 16)
                text = int(solid[i:i+2], 16)
                expected = (text * 128 + base * 127) / 255
                self.assertAlmostEqual(int(alpha[i:i+2], 16), expected, delta=1)
            self.assertEqual(result["pixels"], [colors["selected+focus"]["focus"], colors["selected+hover"]["fill"]])
            x, y, width, height = result["row"]
            icon, text = result["icon"], result["text"]
            if orientation == "horizontal":
                self.assertEqual([x, y, height, icon[0]], [6, 6, 36, 20])
                self.assertEqual(text[0] - icon[0] - icon[2], data[orientation]["values"]["gap"])
                self.assertEqual(result["second"][1] - y - height, 2)
            else:
                self.assertEqual([x, y], [30, 30])
                self.assertEqual(text[1] - icon[1] - icon[3], 8)
                self.assertEqual(result["second"][0] - x - width, 2)
