# SPDX-License-Identifier: GPL-3.0-or-later
"""原生 Widgets 样例接口和隔离 X11 实测。"""
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest

from tools.visual.workspace.spec import validate
from tools.visual.workspace.widgets.check import BUNDLE, Driver, HERE, PLAN


def can_replay():
    return (all(shutil.which(name) for name in ("Xvfb", "xvfb-run", "xauth", "dbus-run-session", "xrandr"))
            and all((BUNDLE.parent / "workspace/widgets" / key).is_file()
                    and (BUNDLE / "qt" / key / "styles" / f"libthemebridge{key}.so").is_file()
                    for key in ("qt5", "qt6")))


class WidgetTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_launcher_rejects_other_frameworks(self):
        result = subprocess.run([HERE / "run", "--framework", "quick"], cwd=self.root, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn(b"qt5", result.stderr)
        self.assertIn(b"qt6", result.stderr)

    def test_read_requires_current_process_and_valid_state(self):
        driver = Driver.__new__(Driver)
        driver.path = self.root / "state.json"
        driver.process = SimpleNamespace(pid=678)
        self.assertIsNone(driver.read())
        state = validate.read_json(validate.ROOT / "ready.json")
        state["pid"] = 678
        validate.write_state(driver.path, state)
        self.assertEqual(driver.read(), state)
        for change in ({"pid": 111}, {"seq": 0}, {"objects": {}}, {"focus": "unmapped"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate.write_state(driver.path, state | change)
                driver.read()
        validate.write_state(driver.path, validate.read_json(validate.ROOT / "error.json"))
        with self.assertRaises(ValueError):
            driver.read()

    def test_popup_origin_and_scale(self):
        driver = Driver.__new__(Driver)
        driver.scale = 2
        driver.attributes = lambda xid: SimpleNamespace(x=700, y=300, map_state=2)
        state = {"window": {"xid": 53}, "objects": {"apply": {"hit": [120, 46]}}}
        self.assertEqual(driver.point(state, "apply"), (940, 392))
        driver.attributes = lambda xid: SimpleNamespace(map_state=0)
        with self.assertRaisesRegex(RuntimeError, "未映射"):
            driver.point(state, "apply")

    def test_key_requires_focus_before_input(self):
        driver = Driver.__new__(Driver)
        step = next(s for s in PLAN["scenarios"]["handoff"]["steps"] if s["id"] == "edit")
        with self.assertRaisesRegex(RuntimeError, "notify"):
            driver.send({"focus": "nav.network"}, step)

    def test_notification_must_not_hide_load_button(self):
        driver = Driver.__new__(Driver)
        for objects in ({}, {"load": {"rect": [279, 706, 398, 40], "clip": [279, 706, 398, 23]}}):
            with self.assertRaisesRegex(RuntimeError, "裁切"):
                driver.send({"objects": objects}, {"action": "click", "target": "load"})

    @unittest.skipUnless(can_replay(), "需构建两个 Widgets 样例与插件，并提供独立的 Xvfb 环境")
    def test_two_frameworks_and_layouts_with_real_input(self):
        result = subprocess.run([HERE / "check", "--scenario", "handoff", "--scale", "2",
                                 "--style", "soft", "--dark"], text=True, capture_output=True,
                                cwd=self.root, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for framework in ("qt5", "qt6"):
            for layout in ("modern", "classic"):
                self.assertIn(f"{framework} {layout} handoff", result.stdout)
