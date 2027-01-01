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

from tools.visual.navigation_profile import encode, profile, read_theme, settings_layout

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
                                                 f"Qt{major}Widgets", f"Qt{major}Test"], text=True)
                probe = Path(tmp) / "probe"
                subprocess.run(["c++", "-std=c++17", "-fPIC", FIXTURES / "widgets_navigation.cpp",
                                "-o", probe, *shlex.split(flags)], check=True)
                for variant in ("standard", "wide"):
                    data = profile(theme, variant)
                    for host in (0, 19):
                        with self.subTest(major=major, variant=variant, host=host):
                            env = dict(HOME=tmp, PATH=os.environ["PATH"], XDG_RUNTIME_DIR=tmp,
                                       GSETTINGS_BACKEND="memory", DBUS_SESSION_BUS_ADDRESS="disabled:",
                                       QT_PLUGIN_PATH=str(folder), QT_STYLE_OVERRIDE="ThemeBridgeQt",
                                       THEMEBRIDGE_NAVIGATION=encode(data), HOST_SPACING=str(host))
                            env["THEMEBRIDGE_SETTINGS_LAYOUT"] = encode(settings_layout(theme, variant))
                            result = subprocess.check_output(["xvfb-run", "-a", probe], env=env,
                                                             text=True, timeout=30)
                            run = json.loads(result)
                            self.assertTrue(run["qt"].startswith(f"{major}."))
                            self.check_list(data, run)
                            if host:
                                self.assertEqual(run["column"][0], run["column"][1])
                            self.assertEqual(run["form"], [60, 40, 60, 12, 6, 6, 14, 14])

    def check_list(self, data, run):
        for orientation in ("horizontal", "vertical"):
            result = run[orientation]
            colors = data[orientation]["states"]
            self.assertEqual(result["hits"], [0, 0, -1, -1])
            self.assertEqual([result[k] for k in ("held", "canceled", "clicked")], [0, 0, 1])
            self.assertEqual(result["focus"], result["row"])
            self.assertEqual(result["pixels"], [colors["selected+focus"]["focus"], colors["selected"]["fill"]])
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
