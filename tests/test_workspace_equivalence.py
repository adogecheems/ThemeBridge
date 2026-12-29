# SPDX-License-Identifier: GPL-3.0-or-later
"""在同一批受管实窗上核对设置页业务结构，不比较主题像素。

用统一回放分别写入 build/equivalence/<框架>-<布局>-<场景>，场景取 handoff 和 settings。再运行
THEMEBRIDGE_SETTINGS_RESULTS=build/equivalence python3 -m unittest discover -s tests -p test_workspace_equivalence.py
"""
from copy import deepcopy
import os
from pathlib import Path
import unittest

from tools.visual.workspace.spec import validate

DATA = validate.read_json(validate.ROOT / "data.json")
ROWS = (("notify",), ("auto", "manual"), ("protocol",), ("connections",),
        ("volume",), ("path", "browse"), ("cancel", "apply"))
NAV = ("nav.general", "nav.network", "stacked.general", "stacked.network")
DRAFT = {f"draft{name.capitalize()}": DATA["preferences"][name]
         for name in ("notify", "mode", "protocol", "connections", "volume", "path")}


def check_form(case, state, owner, rtl=False, *, size=None):
    """同一窗口中的相对位置和真实选中状态，允许原生控件的尺寸各异。"""
    classic = state["layout"] == "classic"
    window, objects = state["window"], state["objects"]
    case.assertEqual(state["page"], "preferences")
    case.assertEqual(window["xid"] != owner, classic)
    case.assertEqual("settingsDialog" in objects, classic)
    if classic or size:
        case.assertEqual([window["width"], window["height"]], DATA["window"][size or "small"])
    case.assertFalse("sidebar" in objects, "出现重复的工作区侧栏")
    case.assertNotIn("invalid", objects)
    for name in (*NAV, "group", "footer", *(key for row in ROWS for key in row)):
        case.assertTrue(name in objects, f"当前分组缺少 {name}")
        obj = objects[name]
        x, y, w, h = obj["rect"]
        case.assertTrue(0 <= x < x + w <= window["width"] and 0 <= y < y + h <= window["height"], name)
        case.assertEqual(obj.get("clip", obj["rect"]), obj["rect"], name)
    for name in NAV:
        obj = objects[name]
        case.assertEqual("selected" in obj["states"], name.endswith(state["values"]["section"]), name)
        case.assertIn("icon", obj)
        case.assertIn("text", obj)
        x, y, w, h = obj["icon"]
        tx, ty, tw, th = obj["text"]
        if name.startswith("nav."):
            case.assertTrue(tx + tw <= x if rtl else x + w <= tx, name)
        else:
            case.assertLessEqual(y + h, ty, name)

    def position(key, axis):
        rect = objects[key]["rect"]
        value = rect[axis] + rect[axis + 2] / 2
        return -value if axis == 0 and rtl else value

    def row(keys):
        boxes = [objects[key]["rect"] for key in keys]
        case.assertLess(max(b[1] for b in boxes), min(b[1] + b[3] for b in boxes), keys)
        for first, second in zip(keys, keys[1:]):
            case.assertLess(position(first, 0), position(second, 0), keys)

    row(NAV[2:])
    case.assertLess(position("nav.general", 1), position("nav.network", 1))
    case.assertLess(position("nav.general", 0), position("stacked.general", 0))
    top = max(position(key, 1) for key in NAV[2:])
    for keys in ROWS:
        row(keys)
        region = "footer" if keys == ROWS[-1] else "group"
        x, y, w, h = objects[region]["rect"]
        for name in keys:
            left, upper, width, height = objects[name]["rect"]
            case.assertTrue(x <= left and left + width <= x + w and
                            y <= upper and upper + height <= y + h, f"{name} 超出 {region}")
        case.assertLess(top, min(position(key, 1) for key in keys), keys)
        top = max(position(key, 1) for key in keys)


def check_handoff(case, report):
    case.assertTrue(report["complete"])
    states = {step["step"]: step["state"] for step in report["steps"]}
    owner = states["ready"]["window"]["xid"]
    for name in ("open", "keyboard", "pointer", "tab", "edit"):
        state = states[name]
        check_form(case, state, owner, report["options"]["rtl"])
        values = state["values"]
        case.assertEqual(values["section"], "general" if name in ("open", "keyboard") else "network")
        for key, expected in DRAFT.items():
            case.assertEqual(values[key], not expected if key == "draftNotify" and name == "edit" else expected, key)
    case.assertEqual(states["open"]["focus"], "cancel")
    case.assertEqual(states["cancel"]["window"]["xid"], owner)
    case.assertEqual(states["cancel"]["focus"], "preferences")


def check_settings(case, report):
    states = {step["step"]: step["state"] for step in report["steps"]}
    owner = states["apply"]["window"]["xid"]
    size = "small" if states["ready"]["layout"] == "classic" else "wide"
    case.assertEqual(states["ready"]["focus"], "cancel")
    for name, state in states.items():
        if name == "apply":
            continue
        if name in ("window-wide", "window-small"):
            size = name.removeprefix("window-")
        check_form(case, state, owner, report["options"]["rtl"], size=size)
        case.assertEqual(state["values"]["section"], "network" if name in ("network", "modify") else "general")
        case.assertEqual(state["values"]["draftNotify"], name != "modify")
    case.assertFalse(states["apply"]["values"]["notify"])
    case.assertEqual(states["apply"]["focus"], "preferences")


class Equivalence(unittest.TestCase):
    def fixture(self):
        objects = {"group": {"rect": [100, 80, 400, 500]}, "footer": {"rect": [0, 600, 540, 120]},
                   "settingsDialog": {"rect": [0, 0, 540, 720]}}
        for index, name in enumerate(NAV):
            stacked = index >= 2
            x, y = (100 * (index - 1), 0) if stacked else (0, 40 * index)
            objects[name] = dict(rect=[x, y, 80, 40], icon=[x, y, 16, 16],
                                 text=[x, y + 16, 40, 16] if stacked else [x + 16, y, 40, 16],
                                 states=["selected"] if index % 2 == 0 else [])
        for index, keys in enumerate(ROWS):
            for column, key in enumerate(keys):
                objects[key] = dict(rect=[120 + 150 * column, 90 + 90 * index, 100, 32])
        return dict(page="preferences", layout="classic", values={"section": "general"}, objects=objects,
                    window=dict(xid=2, width=540, height=720))

    def test_detects_split_or_clipped_form_and_wrong_window(self):
        state = self.fixture()
        check_form(self, state, 1)
        for key in ("notify", "protocol", "connections", "browse", "cancel"):
            broken = deepcopy(state)
            del broken["objects"][key]
            with self.subTest(key=key), self.assertRaises(AssertionError):
                check_form(self, broken, 1)
        for edit in (lambda obj: obj["manual"].update(rect=[270, 220, 100, 32]),
                     lambda obj: obj["path"].update(clip=[0, 0, 1, 1]),
                     lambda obj: obj["nav.network"].update(states=["selected"]),
                     lambda obj: obj["footer"].update(rect=[0, 650, 540, 70]),
                     lambda obj: obj["stacked.general"].update(text=[120, 0, 40, 16])):
            broken = deepcopy(state)
            edit(broken["objects"])
            with self.assertRaises(AssertionError):
                check_form(self, broken, 1)
        with self.assertRaises(AssertionError):
            check_form(self, state, 2)

    @unittest.skipUnless(os.getenv("THEMEBRIDGE_SETTINGS_RESULTS"), "需提供七端两布局 handoff 和 settings 证据目录")
    def test_all_settings_windows(self):
        from tools.visual.workspace.replay.audit import audit
        root = Path(os.environ["THEMEBRIDGE_SETTINGS_RESULTS"])
        for framework in sorted(validate.FRAMEWORKS):
            for layout in sorted(validate.LAYOUTS):
                for scenario, check in (("handoff", check_handoff), ("settings", check_settings)):
                    with self.subTest(framework=framework, layout=layout, scenario=scenario):
                        report = audit(root / f"{framework}-{layout}-{scenario}")
                        self.assertEqual(report["options"]["scenario"], scenario)
                        self.assertEqual(report["options"]["framework"], framework)
                        self.assertEqual(report["options"]["layout"], layout)
                        check(self, report)
