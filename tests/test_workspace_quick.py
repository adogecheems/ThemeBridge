# SPDX-License-Identifier: GPL-3.0-or-later
"""Qt Quick 与 Kirigami 工作区的启动失败及隔离窗口回放测试。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from themebridge.engines import REGISTRY
from tools.visual.workspace.quick.interactions import leading_rows
from tools.visual.workspace.scroll import wait_scroll
from tools.visual.workspace.spec import validate

ROOT = Path(__file__).resolve().parents[1]
QUICK = ROOT / "tools/visual/workspace/quick"
BUNDLE = ROOT / "build/bundle"
HOST = ROOT / "build/workspace/quick/host"


class StartupTests(unittest.TestCase):
    def test_invalid_data_never_starts_a_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            data, state = path / "data.json", path / "state.json"
            original = validate.read_json(QUICK.parent / "spec/data.json")
            for key, message in (("quick", "重复"), ("kirigami", "图像样本")):
                if key == "quick":
                    original["transfers"].append(original["transfers"][0])
                else:
                    original["transfers"].pop()
                    original["editor"]["image"] = []
                data.write_text(json.dumps(original))
                result = subprocess.run([QUICK / "run", "--framework", key, "--layout", "classic",
                                         "--page", "files", "--data", data, "--state", state],
                                        cwd=path, env={"PATH": os.environ["PATH"]},
                                        capture_output=True, timeout=20)
                self.assertNotEqual(result.returncode, 0)
                error = validate.read_json(state)
                validate.validate_state(error, validate.load_manifest())
                self.assertEqual(error["status"], "error")
                self.assertIn(message, error["message"])
                self.assertEqual(validate.read_json(data), original)

    def test_worker_rejects_non_isolated_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run(["python3", "-m", "tools.visual.workspace.quick.check",
                                     "--output", tmp], cwd=ROOT, env={"PATH": os.environ["PATH"], "HOME": tmp},
                                    capture_output=True, text=True, timeout=20)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("隔离环境", result.stderr)
            self.assertFalse(list(Path(tmp).glob("*.json")))


class InteractionTests(unittest.TestCase):
    def test_sort_requires_two_distinct_rows_in_a_new_order(self):
        def snapshot(*rows):
            return {"objects": {"row." + name: {"rect": [0, y, 40, 20]} for name, y in rows},
                    "values": {"selected": ["t01", "t03"]}}

        old = snapshot(("t03", 30), ("t01", 10))
        before = leading_rows(old)
        self.assertEqual(before, ("t01", "t03"))
        self.assertIsNone(leading_rows(old, before))
        self.assertIsNone(leading_rows(snapshot(("t10", 10)), before))
        self.assertIsNone(leading_rows(snapshot(("t10", 10), ("t12", 10)), before))
        changed = snapshot(("t12", 30), ("t10", 10))
        self.assertEqual(leading_rows(changed, before), ("t10", "t12"))

    def test_delayed_wheel_and_inertia_do_not_commit_an_intermediate_position(self):
        steps = validate.load_manifest()["scenarios"]["handoff"]["steps"]
        step = next(s for s in steps if s["action"] == "scroll")
        first = dict(status="ready", active=True, page="transfers", seq=1, objects={"list": {}},
                     values=dict(scroll=24, selected=["t01", "t03"]))
        moving = first | dict(seq=2, values=first["values"] | dict(scroll=72, scrollMoving=True))
        final = first | dict(seq=3, values=first["values"] | dict(scroll=72))
        read = Mock(side_effect=[first, first, moving, moving, final, final, final])

        def wait(poll, *, timeout):
            self.assertEqual(timeout, 10)
            for _ in range(6):
                self.assertIsNone(poll())
            return poll()

        with patch("tools.visual.workspace.scroll.time") as clock:
            clock.monotonic.side_effect = [0, 0, .30, .42, 1.10, 1.20, 1.74, 1.76]
            self.assertIs(wait_scroll(SimpleNamespace(wait=wait), read, step, {}, timeout=10), final)


class WindowTests(unittest.TestCase):
    def verify(self, framework, layout):
        if not HOST.is_file():
            self.skipTest("请先在 quick 目录执行 build")
        if not all((BUNDLE / name).is_file() for name in REGISTRY[framework].files):
            self.skipTest(f"缺少 {framework} 对应的主题构建")
        if not all(shutil.which(cmd) for cmd in ("Xvfb", "xauth", "xvfb-run", "dbus-run-session")):
            self.skipTest("缺少隔离显示或会话总线")
        spec = validate.load_manifest()
        with tempfile.TemporaryDirectory(dir=ROOT / "build") as temp:
            dest = Path(temp)
            result = subprocess.run([QUICK / "check", "--framework", framework, "--layout", layout,
                                     "--extra", "--output", dest], capture_output=True, text=True, cwd=ROOT, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            first = validate.read_json(dest / "start.json")
            self.assertEqual(first["framework"], framework)
            self.assertEqual(first["layout"], layout)
            self.assertEqual(first["load"].get("kirigamiLoaded"), True if framework == "kirigami" else None)
            self.assertTrue(first["load"]["quickLoaded"])
            self.assertTrue(first["load"]["qtVersion"].startswith("6."))
            previous = first["seq"]
            history = {}
            for step in spec["scenarios"]["handoff"]["steps"]:
                current = validate.read_json(dest / (step["id"] + ".json"))
                self.assertEqual(current["pid"], first["pid"])
                self.assertGreaterEqual(current["seq"], previous)
                self.assertTrue(validate.matches(current, step["expect"], history, step["sample"]))
                history[step["id"]] = current
                previous = current["seq"]
            self.assertEqual(first["window"]["xid"] != history["open"]["window"]["xid"], layout == "classic")
            self.assertEqual(first["window"]["xid"], history["cancel"]["window"]["xid"])
            self.assertEqual(history["first"]["focus"], "row.t01")
            self.assertEqual(history["multi"]["focus"], "row.t03")
            if "row.t03" not in history["scroll"]["objects"]:
                self.assertFalse((history["scroll"]["focus"] or "").startswith("row."))
            for key in ("icon", "text", "baseline", "clip", "hit"):
                self.assertIn(key, history["keyboard"]["objects"]["nav.general"])

    def test_quick_modern(self):
        self.verify("quick", "modern")

    def test_quick_classic(self):
        self.verify("quick", "classic")

    def test_kirigami_modern(self):
        self.verify("kirigami", "modern")

    def test_kirigami_classic(self):
        self.verify("kirigami", "classic")
