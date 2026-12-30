# SPDX-License-Identifier: GPL-3.0-or-later
"""行间键盘焦点、移向鼠标和多来源保留。"""
from copy import deepcopy
from pathlib import Path
import unittest

from tools.visual.state_audit import arrows
from tools.visual.state_audit.coverage import Coverage


def frame(kind, row, action, **extra):
    objects = {"list": dict(rect=[0, 0, 100, 60], states=["focused"])}
    for index in (1, 2):
        key = f"row.t{index:02}"
        states = ["focused"] if key == row else ["normal"]
        objects[key] = dict(rect=[0, (index-1)*30, 100, 30], states=states)
    state = dict(pid=11, page="transfers", active=True, focus="list" if kind == "list" else row,
                 window=dict(xid=13, width=100, height=60, scale=1), objects=objects)
    return dict(state=state, pointerPx=[50, 15], originPx=[0, 0], held=False, xid=13,
                focusXid=13, screenshot=action+".png", input=dict(action=action, dispatched=True, **extra))


def record(kind="list"):
    first = frame(kind, "row.t01", "neutral", target="list")
    second = frame(kind, "row.t02", "key", target=first["state"]["focus"], key="Down")
    last = frame(kind, "row.t02", "hover", target="row.t02", pointPx=[50, 45])
    last["pointerPx"] = [50, 45]
    last["state"]["objects"]["row.t02"]["states"].append("hover")
    return [first, second, last]


def row():
    return dict(framework="gtk3", layout="classic", page="transfers", object="row.t02",
                results={key: dict(status="unreached") for key in ("focused", "pointer")},
                evidence={}, batch="batches/0000")


def audit(frames):
    item = row()
    arrows.review(dict(navigation="arrows", frames=frames), [item])
    return item["arrows"]


class Arrows(unittest.TestCase):
    def test_both_container_and_direct_focus(self):
        for kind in ("list", "direct"):
            hits = audit(record(kind))
            self.assertEqual(hits["focused"], dict(status="observed", frames=[0, 1], image="key.png"))
            self.assertEqual(hits["pointer"], dict(status="observed", frames=[0, 1, 2], image="hover.png"))

    def test_must_not_substitute_mouse_selection_or_wrong_window(self):
        for key, value in (("action", "click"), ("key", "Up"), ("target", "search"), ("dispatched", False)):
            frames = record()
            frames[1]["input"][key] = value
            self.assertNotEqual(audit(frames)["focused"]["status"], "observed")
        for key, value in (("focusXid", 10), ("xid", 11), ("held", True), ("pointerPx", [51, 15])):
            frames = record()
            frames[1][key] = value
            self.assertNotEqual(audit(frames)["focused"]["status"], "observed")
        for key, value in (("focus", "search"), ("page", "files"), ("active", False), ("pid", 12)):
            frames = record()
            frames[1]["state"][key] = value
            self.assertNotEqual(audit(frames)["focused"]["status"], "observed")

    def test_unique_real_row_and_adjacent_source_required(self):
        for target, states in (("row.t01", ["focused"]), ("row.t02", ["selected"]),
                               ("row.t02", ["disabled", "focused"])):
            frames = record()
            frames[1]["state"]["objects"][target]["states"] = states
            self.assertNotEqual(audit(frames)["focused"]["status"], "observed")
        frames = record()
        objects = frames[0]["state"]["objects"]
        objects["row.t04"] = objects.pop("row.t01")
        self.assertNotEqual(audit(frames)["focused"]["status"], "observed")

    def test_passive_frame_only(self):
        frames = record()
        idle = deepcopy(frames[1])
        idle["input"] = dict(action="observe", dispatched=False)
        frames.insert(2, idle)
        self.assertEqual(audit(frames)["pointer"]["frames"], [0, 1, 2, 3])
        idle["state"]["objects"]["row.t02"]["states"].append("hover")
        self.assertNotEqual(audit(frames)["pointer"]["status"], "observed")
        idle["input"]["action"] = "tab"
        with self.assertRaises(ValueError):
            audit(frames)

    def test_no_pointer_credit_for_wrong_point_or_already_hovered(self):
        for key, value in (("pointPx", [51, 15]), ("target", "row.t01"), ("dispatched", False)):
            frames = record()
            frames[2]["input"][key] = value
            self.assertEqual(audit(frames)["pointer"]["status"], "no-feedback" if key != "target" else "not-run")
        frames = record()
        frames[1]["state"]["objects"]["row.t02"]["states"].append("hover")
        self.assertNotEqual(audit(frames)["pointer"]["status"], "observed")
        frames = record()
        frames[2]["input"]["pointPx"] = frames[2]["pointerPx"] = [65, 17]
        self.assertNotEqual(audit(frames)["pointer"]["status"], "observed")

    def test_tab_result_is_not_overwritten(self):
        item = row()
        coverage = Coverage(Path("/report"))
        coverage.exercise(Path("/raw/tab"), [item])
        item["arrows"] = audit(record())
        coverage.exercise(Path("/raw/keys"), [item])
        rows, _, stats = coverage.finish()
        hit = next(r for r in rows if r["framework"] == "gtk3" and r["layout"] == "classic"
                   and r["page"] == "transfers" and r["object"] == "row.t02")["results"]["focused"]
        self.assertEqual(hit["exercise"]["status"], "unreached")
        self.assertEqual(hit["arrows"]["image"], "../raw/keys/batches/0000/key.png")
        self.assertEqual(stats["counts"]["observed"], 2)
        self.assertEqual(stats["replaced"], 0)
        item["arrows"]["focused"] = dict(status="error")
        coverage.exercise(Path("/raw/retry"), [item])
        self.assertEqual(coverage.finish()[2]["counts"]["error"], 1)
