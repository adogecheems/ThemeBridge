# SPDX-License-Identifier: GPL-3.0-or-later
"""校验 Qt 两代共用的 Pango 字形、基线、缩放与原生文字回退条件。"""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]


class GlyphTests(unittest.TestCase):
    def test_shaping_and_fallback(self):
        if not all(shutil.which(cmd) for cmd in ("pkg-config", "c++")):
            self.skipTest("需要 pkg-config 和 C++ 编译器")
        results = []
        for qt in ("Qt5Gui", "Qt6Gui"):
            flags = subprocess.run(["pkg-config", "--cflags", "--libs", qt, "pangocairo"],
                                   text=True, capture_output=True)
            if flags.returncode:
                self.skipTest(f"需要 {qt} 和 pangocairo")
            with TemporaryDirectory() as temp:
                binary = Path(temp) / "probe"
                subprocess.run(["c++", "-std=c++17", "-fPIC", "-DTHEMEBRIDGE_NAVIGATION_PANGO",
                                "-I", ROOT / "engines/themebridge-qt/common",
                                ROOT / "tests/fixtures/navigation_glyphs.cpp",
                                *shlex.split(flags.stdout), "-o", binary], check=True)
                env = dict(HOME=temp, XDG_RUNTIME_DIR=temp, QT_QPA_PLATFORM="offscreen",
                           PATH=os.environ["PATH"], DBUS_SESSION_BUS_ADDRESS="disabled:")
                results.append(json.loads(subprocess.check_output([binary], env=env, timeout=20)))
        self.assertEqual(results[0], results[1])
        self.assertGreater(results[0][1][1], results[0][0][1])
