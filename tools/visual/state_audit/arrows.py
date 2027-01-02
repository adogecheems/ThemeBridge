# SPDX-License-Identifier: GPL-3.0-or-later
"""独立审核方向键移到长列表相邻行与后续鼠标接手。只读已通过原始审核的记录。"""
import re

from ..workspace.exercise.evidence import contains, flags, visible
from ..workspace.spec.validate import require
from .diagnostics import same_window


def requested(batch):
    return (batch["page"] == "transfers" and bool(batch["targets"])
            and all(re.fullmatch(r"row[.]t[0-9]{2}", item["object"])
                    and set(item["states"]) == {"focused", "pointer"} for item in batch["targets"]))


def focused(frame, name):
    state = frame["state"]
    if (not state["active"] or frame["held"] or frame["xid"] != frame["focusXid"]
            or state["page"] != "transfers" or state["focus"] not in ("list", name)
            or not visible(state, name) or not visible(state, state["focus"])
            or "disabled" in flags(state, name)):
        return False
    # 选中、容器本身持有焦点或同时标记多行都不能作证。
    return [k for k in state["objects"] if k.startswith("row.") and "focused" in flags(state, k)] == [name]


def intended(before, after, name):
    event = after["input"]
    if (event["action"] != "key" or event.get("dispatched") is not True
            or event.get("key") not in ("Up", "Down") or event.get("target") != before["state"]["focus"]):
        return False
    index = int(name[5:]) + (1 if event["key"] == "Up" else -1)
    return focused(before, f"row.t{index:02}")


def handoff(before, after, name):
    event = after["input"]
    return (event["action"] == "hover" and event.get("dispatched") is True and event.get("target") == name
            and same_window(before, after) and not after["held"] and after["state"]["active"]
            and after["xid"] == after["focusXid"] and visible(after["state"], name)
            and "hover" not in flags(before["state"], name) and "hover" in flags(after["state"], name)
            and "disabled" not in flags(after["state"], name)
            and after["pointerPx"] == event.get("pointPx") != before["pointerPx"]
            and contains(before, name, after["pointerPx"]) and contains(after, name, after["pointerPx"]))


def review(data, rows):
    require(data.get("navigation") == "arrows", "方向键补测缺少批次标识")
    frames = data["frames"]
    require(not any(f["input"]["action"] == "tab" for f in frames), "方向键批次混入 Tab")
    for row in rows:
        name = row["object"]
        # 不改原报告的 Tab 判定、缺项和重试顺序。新来源有独立帧号和证据。
        hits = row["arrows"] = {k: dict(status="not-run", frames=[]) for k in row["results"]}
        for i, after in enumerate(frames[1:], 1):
            before = frames[i-1]
            if not intended(before, after, name):
                continue
            if (not same_window(before, after) or before["pointerPx"] != after["pointerPx"]
                    or not focused(after, name)):
                if hits["focused"]["status"] == "not-run":
                    hits["focused"] = dict(status="no-feedback", frames=[i-1, i])
                continue
            hits["focused"] = dict(status="observed", frames=[i-1, i], image=after["screenshot"])
            # 只跨过没有派发输入、唯一行焦点及鼠标均未变化的观察帧。
            j = i + 1
            while j < len(frames):
                frame = frames[j]
                if frame["input"]["action"] != "observe":
                    break
                if (frame["input"].get("dispatched") is not False or not same_window(after, frame)
                        or not focused(frame, name) or frame["pointerPx"] != after["pointerPx"]
                        or "hover" in flags(frame["state"], name)):
                    break
                j += 1
            if j < len(frames) and handoff(frames[j-1], frames[j], name) and "hover" not in flags(after["state"], name):
                hits["pointer"] = dict(status="observed", frames=list(range(i-1, j+1)), image=frames[j]["screenshot"])
                break
            if j < len(frames) and frames[j]["input"].get("target") == name and frames[j]["input"]["action"] == "hover":
                hits["pointer"] = dict(status="no-feedback", frames=list(range(i-1, j+1)))
