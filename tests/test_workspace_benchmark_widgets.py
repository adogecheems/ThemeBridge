# SPDX-License-Identifier: GPL-3.0-or-later
"""用两版 Qt 自己的事件分派核对重绘计时的边界。"""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

from tools.visual.workspace.benchmark import paint


class WidgetFrameTests(unittest.TestCase):
    def test_window_resize_expose_and_update_each_group_only_their_own_child_paints(self):
        if not shutil.which("pkg-config") or not shutil.which("c++"):
            self.skipTest("需要 pkg-config 和 C++ 编译器")
        source = Path(__file__).resolve().parent / "fixtures/workspace_paint.cpp"
        for version in (5, 6):
            with self.subTest(qt=version), tempfile.TemporaryDirectory() as home:
                package = f"Qt{version}Widgets"
                flags = subprocess.run(["pkg-config", "--cflags", "--libs", package], text=True, capture_output=True)
                if flags.returncode:
                    self.skipTest(f"需要 {package} 开发文件")
                binary = Path(home) / "fixture"
                subprocess.run(["c++", "-std=c++17", "-fPIC", source, "-o", binary,
                                *shlex.split(flags.stdout)], check=True, timeout=120)
                raw = {}
                scope = dict(PATH=os.environ["PATH"], HOME=home, LANG="C.UTF-8", XDG_RUNTIME_DIR=home,
                             GSETTINGS_BACKEND="memory",
                             DBUS_SESSION_BUS_ADDRESS="disabled:", QT_QPA_PLATFORM="offscreen")
                with paint.channel(scope, "widgets-update", raw) as (env, descriptors):
                    process = subprocess.Popen([binary], pass_fds=descriptors, env=env)
                    try:
                        self.assertEqual(process.wait(timeout=20), 0)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                        raise
                frames = raw["paint"]["frames"]
                self.assertEqual(len(frames), 3)
                self.assertEqual({row["pid"] for row in frames}, {process.pid})
                self.assertEqual(len({row["xid"] for row in frames}), 1)
                self.assertTrue(all(row["startNs"] < row["endNs"] for row in frames))
