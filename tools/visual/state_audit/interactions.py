# SPDX-License-Identifier: GPL-3.0-or-later
"""在已逐帧核验的连续操作中，核实方向键移焦和弹层关闭前后的实际对象。"""
from ..workspace.exercise.evidence import contains, flags, visible


# 场景、打开步骤和关闭步骤共同限定触发控件。同名关闭步骤不能跨场景套用。
POPUPS = {
    ("form-fields", "browse", "close"): ("preferences", "browse", "pathDialog"),
    ("form-draft", "unchanged", "escape"): ("transfers", "preferences", "settingsDialog"),
    ("dialogs", "color", "cancel-color"): ("controls", "colorButton", "colorDialog"),
    ("dialogs", "font", "cancel-font"): ("controls", "fontButton", "fontDialog"),
    ("dialogs", "menu", "close"): ("controls", "menuButton", "menuPopup"),
    ("menus", "child", "parent"): ("controls", "submenuTrigger", "submenu"),
    ("menus", "info", "close"): ("controls", "infoTrigger", "popover"),
    ("panels", "open-drawer", "close-drawer"): ("transfers", "drawerButton", "drawer"),
    ("panels", "menu", "close"): ("transfers", "overflow", "menu"),
}

# 专项用真实的取消或继续编辑按钮。只接受该窗口内指定目标的点击。
CANCEL_BUTTONS = {
    ("file-interactions", "choose", "cancel"): ("files", "choose", "chooser", "chooserCancel"),
    ("editorcheck", "prompt", "keep"): ("editor", "close", "unsaved", "keep"),
}

NAVIGATION = {
    "down": ("Down", "nav.general", "nav.network"),
    "left": ("Left", "stacked.network", "stacked.general"),
}


def transition(before, after):
    old, new, event = before["state"], after["state"], after["input"]
    return (old["active"] and new["active"] and event.get("dispatched") is True
            and old["seq"] <= event["beforeSeq"] < new["seq"]
            and before["xid"] == old["window"].get("xid") == event.get("beforeXid")
            and after["xid"] == new["window"].get("xid")
            and before["xid"] > 0 and after["xid"] > 0
            and type(old.get("pid")) is int and old["pid"] > 0 and old["pid"] == new.get("pid")
            and before["scenario"] == after["scenario"]
            and old["framework"] == new["framework"] and old["layout"] == new["layout"])


def navigation(before, after, name):
    route = NAVIGATION.get(after.get("step"))
    if not route or after.get("scenario") != "form-draft":
        return False
    key, source, target = route
    old, new, event = before["state"], after["state"], after["input"]
    if not (name == target and event["action"] == "key" and event.get("keys") == key
            and event.get("target") == source and transition(before, after)
            and before["xid"] == after["xid"] and old["page"] == new["page"] == "preferences"):
        return False
    for state, selected, other in ((old, source, target), (new, target, source)):
        if not (state["focus"] == selected and state["values"].get("section") == selected.split(".")[1]
                and visible(state, selected) and visible(state, other)
                and {"selected", "focused"} <= flags(state, selected)
                and not {"selected", "focused", "disabled"} & flags(state, other)
                and "disabled" not in flags(state, selected)):
            return False
    return True


def draft_selection(before, after, name):
    """编辑专项从插入点用 Shift+Home 选中刚输入的草稿，拒绝只带选区标记的快照。"""
    old, new, event = before["state"], after["state"], after["input"]
    if not (after.get("scenario") == "editorcheck" and name == "body" and event["action"] == "chord"
            and before["step"] == "draft" and after["step"] == "select"
            and old["page"] == new["page"] == "editor" and event.get("keys") == ["Shift_L", "Home"]
            and transition(before, after)):
        return False
    initial, final = old["values"], new["values"]
    return (initial.get("selection") == [5, 5] and final.get("selection") == [0, 5]
            and initial.get("text") == final.get("text") and final.get("text", "").startswith("draft")
            and initial.get("dirty") is final.get("dirty") is True)


def popup(frames, index):
    """核对连续的点击、弹层、取消方式及返回原窗口。回焦另查原触发控件。"""
    if index < 2:
        return None
    base, opened, closed = frames[index-2:index+1]
    route = (closed["scenario"], opened["step"], closed["step"])
    old, shown, new = base["state"], opened["state"], closed["state"]
    click, key = opened["input"], closed["input"]
    if route in CANCEL_BUTTONS:
        page, source, name, target = CANCEL_BUTTONS[route]
        cancel = key.get("pointPx", [])
        if not (key["action"] == "click" and key.get("target") == target and visible(shown, target)
                and "disabled" not in flags(shown, target) and len(cancel) == 2 and contains(opened, target, cancel)
                and target not in old["objects"] and target not in new["objects"]):
            return None
    elif route in POPUPS:
        page, source, name = POPUPS[route]
        if not (key["action"] == "key" and key.get("keys") == "Escape" and key.get("target") is None):
            return None
    else:
        return None
    point = click.get("pointPx", [])
    if not (click["action"] == "click" and click.get("target") == source
            and transition(base, opened) and transition(opened, closed)
            and old["page"] == new["page"] == page and base["xid"] == closed["xid"]
            and visible(old, source) and "disabled" not in flags(old, source)
            and len(point) == 2 and contains(base, source, point) and visible(new, source)
            and name not in old["objects"] and visible(shown, name) and name not in new["objects"]):
        return None
    if name == "settingsDialog":
        if old["layout"] != "classic" or shown["page"] != "preferences" or opened["xid"] == base["xid"]:
            return None
    elif shown["page"] != page:
        return None
    states = ["dismiss"]
    if (new["focus"] == source and "focused" in flags(new, source) and "disabled" not in flags(new, source)
            and shown["focus"] != source and "focused" not in flags(shown, source)):
        states.append("refocus")
    return name, states


def review_tab(frames, row):
    """补测原判据以对象在 Tab 帧内可见为准，另查 Tab 路径和实际停留对象。"""
    result = row["results"].get("focused")
    if not result or result["status"] != "no-feedback":
        return
    name = row["object"]
    tabs = [i for i, f in enumerate(frames) if f["input"]["action"] == "tab" and f["input"].get("dispatched")]
    if not any(visible(frames[i]["state"], name) for i in tabs):
        return
    stops = [i for i in tabs if frames[i]["input"]["target"] == name and frames[i]["state"]["focus"] == name]
    passed = [i for i in tabs if name in frames[i]["input"]["tabs"]]
    result.update(rawStatus=result["status"], tabFrames=stops or passed or tabs)
    if stops:
        result["review"] = "Tab 结束时焦点标识为目标，控件状态或前后变化不足"
    elif passed:
        result.update(status="transit", review="Tab 路径经过目标，未在目标停留取帧")
    else:
        result.update(status="unreached", review="记录的 Tab 路径未到达目标")
