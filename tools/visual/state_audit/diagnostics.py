# SPDX-License-Identifier: GPL-3.0-or-later
"""在已复核的补测批次中定位缺项。定位帧不提供通过证据。"""
from ..workspace.exercise.evidence import flags, visible


def same_window(a, b):
    return (a["xid"] == b["xid"] and a["state"]["page"] == b["state"]["page"]
            and a["state"]["pid"] == b["state"]["pid"])


def diagnosis(reason, *indices):
    return dict(reason=reason, frames=list(indices))


def inactive(frames, key):
    for i, frame in enumerate(frames[1:], 1):
        old, state = frames[i-1]["state"], frame["state"]
        if frame["input"]["action"] != "deactivate" or not visible(old, key):
            continue
        if not same_window(frames[i-1], frame) or not visible(state, key):
            return diagnosis("移交焦点时窗口、页面或对象已改变", i-1, i)
        if not old["active"] or state["active"] or frame["focusXid"] == frame["xid"]:
            return diagnosis("未确认原窗口从活动变为失活", i-1, i)
        if "inactive" not in flags(state, key):
            return diagnosis("窗口已失活，原对象未报告失活", i-1, i)


def keyboard(frames, key, flag):
    tabs = [i for i, f in enumerate(frames) if f["input"]["action"] == "tab"]
    if not tabs:
        return
    stops = [i for i in tabs if frames[i]["state"]["focus"] == key]
    if not stops:
        passed = [i for i in tabs if key in frames[i]["input"]["tabs"]]
        if passed:
            return diagnosis("Tab 路径经过目标，未停留取帧", passed[0])
        for i, f in enumerate(frames):
            state = f["state"]
            if visible(state, key) and "focused" in flags(state, key) and state["focus"] != key:
                return diagnosis("Tab 未停在目标，焦点标记与窗口焦点标识不同", i)
        for i in tabs:
            if visible(frames[i]["state"], key):
                return diagnosis("Tab 遍历时目标可见，未停在目标", i)
        return
    i = stops[-1]
    if flag == "focused":
        return diagnosis("Tab 停在目标，焦点标记或前后变化不足", i-1, i)
    if i+1 == len(frames):
        return diagnosis("Tab 到达后未紧接同一对象的悬停", i)
    event = frames[i+1]["input"]
    if event["action"] != "hover" or event.get("target") != key:
        return diagnosis("Tab 到达后未紧接同一对象的悬停", i, i+1)
    if "hover" in flags(frames[i]["state"], key):
        return diagnosis("Tab 到达时已经悬停", i, i+1)
    return feedback(frames, i+1, key, "hover")


def feedback(frames, i, key, expected):
    before, current = frames[i-1:i+1]
    if not same_window(before, current) or not visible(current["state"], key):
        return diagnosis("动作后窗口、页面或对象已改变", i-1, i)
    if expected in flags(current["state"], key):
        return
    if i+1 < len(frames):
        after = frames[i+1]
        if (after["input"]["action"] == "observe" and same_window(current, after)
                and after["held"] == current["held"] and after["pointerPx"] == current["pointerPx"]
                and visible(after["state"], key) and expected in flags(after["state"], key)):
            return diagnosis("后续被动观察帧才出现标记", i-1, i, i+1)
    if current["state"]["seq"] == before["state"]["seq"]:
        return diagnosis("动作后快照序号未变", i-1, i)
    return diagnosis("新快照未出现所需标记", i-1, i)


def selection(frames, key, flag):
    action, expected = {"selected": ("click", "selected"), "selected-hover": ("hover", "hover"),
                        "selected-pressed": ("press", "pressed")}[flag]
    displaced = None
    for i in range(len(frames)-1, 0, -1):
        current = frames[i]
        event = current["input"]
        old, state = frames[i-1]["state"], current["state"]
        if event["action"] == action and event.get("target") == key:
            if not same_window(frames[i-1], current) or not visible(state, key):
                return diagnosis("动作后窗口、页面或对象已改变", i-1, i)
            if flag != "selected":
                if "selected" not in flags(old, key):
                    return diagnosis("叠加操作前未选中", i-1, i)
                if "selected" not in flags(state, key):
                    return diagnosis("叠加操作后未保持选中", i-1, i)
                if expected in flags(old, key):
                    return diagnosis("叠加操作前已有对应标记", i-1, i)
            return feedback(frames, i, key, expected)
        if (not displaced and event["action"] == "tab" and same_window(frames[i-1], current)
                and visible(old, key) and not visible(state, key) and key.startswith("row.")
                and "scroll" in old["values"] and "scroll" in state["values"]
                and old["values"]["scroll"] != state["values"]["scroll"]):
            displaced = diagnosis("Tab 后滚动位置改变且行不可见，未执行对应动作", i-1, i)
    return displaced


def review_gaps(frames, row):
    key = row["object"]
    for flag in row["missing"]:
        result = row["results"][flag]
        if result["status"] in ("observed", "disabled", "invisible", "clipped", "error"):
            continue
        detail = None
        if flag == "inactive":
            detail = inactive(frames, key)
        elif flag == "loading" and (key.startswith("progress.") or key == "battery"):
            for i, f in enumerate(frames):
                state = f["state"]
                if state["active"] and visible(state, key) and "loading" not in flags(state, key):
                    detail = diagnosis("定值进度或电量可见，未报告加载", i)
                    break
        elif flag in ("focused", "pointer"):
            detail = keyboard(frames, key, flag)
        elif flag in ("selected", "selected-hover", "selected-pressed"):
            detail = selection(frames, key, flag)
        if detail:
            result["diagnosis"] = detail
