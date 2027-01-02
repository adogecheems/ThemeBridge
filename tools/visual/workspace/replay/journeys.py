# SPDX-License-Identifier: GPL-3.0-or-later
"""以用户操作后的业务状态与实测坐标验证复杂工作流。"""
import math
import time

from .display import hit_point


PAGES = {"columns": "transfers", "panels": "transfers", "device-actions": "devices",
         "form-draft": "transfers", "form-fields": "transfers", "dialogs": "controls",
         "menus": "controls", "calendar": "controls", "form-protocol": "transfers"}


def scenario(name, layout, framework):
    page = PAGES[name]
    steps = []

    def add(label, target=None, action="click", *, sample=(), values=None, focus=None, absent=(),
            states=None, on=None, **details):
        expect = dict(page=on or page)
        if focus:
            expect["focus"] = focus
        if absent:
            expect["absent"] = list(absent)
        if states:
            expect["states"] = states
        if values:
            expect["values"] = values
        steps.append(dict(id=label, action=action, target=target, expect=expect, sample=list(sample), **details))

    def key(label, key, **kwargs):
        add(label, action="key", key=key, **kwargs)

    def resize(size, **kwargs):
        add(size, action="resize", size=size, **kwargs)

    if name == "columns":
        add("select", "row.t01", values=dict(selected=["t01"]), sample=["columnGrip", "sortName"])
        add("drag", "columnGrip", "drag", vector=[-52, 0], sample=["columnGrip", "sortName"],
            settleMs=550, observe="narrower", values=dict(selected=["t01"]))
        # 两次独立按表头，避开系统双击间隔。
        add("sort", "sortName", observe="reordered", values=dict(selected=["t01"]), settleMs=650)
        add("reverse", "sortName", observe="reversed", values=dict(selected=["t01"]))
        add("query", "search", focus="search")
        add("none", "search", "type", text="zzz", values=dict(filter="zzz"), sample=["emptyResult"])
        add("clear", "search", "clear", values=dict(filter=""), absent=["emptyResult"], sample=["list"])
    elif name == "panels" and layout == "modern":
        resize("small", sample=["drawerButton", "row.t01"], values=dict(narrow=True), absent=["sidebar"])
        add("open-drawer", "drawerButton", sample=["drawer", "category.personal"])
        key("close-drawer", "Escape", absent=["drawer"], sample=["drawerButton"])
        add("reopen", "drawerButton", sample=["drawer", "category.personal"])
        add("category", "category.personal", sample=["row.t01", "row.t03"], absent=["row.t02", "drawer"])
        add("query", "search", focus="search")
        add("search", "search", "type", text="sync", values=dict(filter="sync"), sample=["row.t01"])
        add("details", "row.t01", "activate", sample=["back", "details"], absent=["list"])
        add("history", "history", values=dict(detail="history"))
        add("return", "back", sample=["row.t01", "list"], absent=["back"], observe="list-position",
            values=dict(narrow=True, selected=["t01"], filter="sync", scroll={"same": "search"}))
        resize("wide", sample=["sidebar", "details", "list"], absent=["drawerButton"],
               values=dict(narrow=False, selected=["t01"], filter="sync", detail="history"))
    elif name == "panels":
        add("select", "row.t01", values=dict(selected=["t01"]))
        add("history", "history", values=dict(detail="history"), sample=["splitter", "details", "sidebar"])
        add("drag", "splitter", "drag", vector=[0, -48], sample=["splitter", "list", "details"],
            settleMs=550, observe="lower-panel", values=dict(detail="history", selected=["t01"]))
        add("collapse", "collapse", absent=["sidebar"], values=dict(detail="history", selected=["t01"]))
        add("expand", "collapse", sample=["sidebar"], values=dict(detail="history", selected=["t01"]))
        resize("small", sample=["toolbar", "statusbar", "overflow"], values=dict(narrow=True))
        add("menu", "overflow", sample=["menu"])
        key("close", "Escape", sample=["overflow"], absent=["menu"])
        resize("wide", sample=["sidebar", "menubar", "details"], values=dict(narrow=False, selected=["t01"]))
    elif name == "device-actions":
        add("phone", "device.phone", values=dict(device="phone", deviceStatus="paired"))
        add("expand", "expand", values=dict(expanded=True, share=True), sample=["send", "share"])
        add("disable", "share", values=dict(expanded=True, share=False), states={"send": ["disabled"]})
        add("enable", "share", values=dict(expanded=True, share=True), sample=["send"])
        add("send", "send", values=dict(expanded=True, share=True), observe="sent")
        add("fold", "expand", values=dict(expanded=False), absent=["send", "share"])
    elif name == "dialogs":
        add("linked", "linkedRight", states={"linkedRight": ["selected"]}, values=dict(activations=0))
        for prefix in ("color", "font"):
            dialog = prefix + "Dialog"
            button = prefix + "Button"
            add(prefix, button, sample=[dialog])
            key("cancel-" + prefix, "Escape", absent=[dialog], sample=[button], focus=button, observe="unchanged")
        add("menu", "menuButton", sample=["menuPopup"])
        key("close", "Escape", absent=["menuPopup"], sample=["menuButton"], focus="menuButton",
            values=dict(activations=0))
    elif name == "calendar":
        add("text", "readonly", focus="readonly", states={"readonly": ["readonly"]})
        add("select", "readonly", "select-all", states={"readonly": ["readonly", "selection"]})
        add("type", "readonly", "type", text="z", values=dict(readonlyText={"same": "ready"}))
        add("date", "calendar", "day", observe="date")
    elif name == "menus":
        add("menu", "menuButton", sample=["menuPopup", "submenuTrigger"])
        add("child", "submenuTrigger", sample=["submenu"])
        # GTK 3 的原生菜单收到 Escape 时会关闭整条菜单链。
        if framework != "gtk3":
            key("parent", "Escape", sample=["menuPopup"], absent=["submenu"])
        key("dismiss", "Escape", absent=["menuPopup", "submenu"], sample=["menuButton"], focus="menuButton")
        # GTK 4 两端的信息按钮独立放在工具栏中。其他端的菜单项随弹层关闭而消失。
        owner = "infoTrigger" if framework in ("gtk4", "libadwaita") else "menuButton"
        if owner == "menuButton":
            add("reopen", owner, sample=["menuPopup", "infoTrigger"])
        add("info", "infoTrigger", sample=["popover"])
        key("close", "Escape", absent=["popover", "menuPopup"], sample=[owner], focus=owner)
        tip = {"gtk3": "menuButton", "gtk4": "infoTrigger", "libadwaita": "infoTrigger"}.get(framework, "action")
        add("tooltip", tip, "hover", sample=["tooltip"])
        add("leave", "readonly", "leave-tooltip", absent=["tooltip"], sample=["readonly"], values=dict(activations=0))
    elif name.startswith("form-"):
        def open_form(label, **values):
            add(label, "preferences", sample=["nav.general", "stacked.general", "notify", "protocol",
                                             "connections", "volume", "browse", "path", "cancel", "apply"],
                values=dict(section="general", **values), on="preferences", focus="cancel")

        def done(label, target, notify):
            add(label, target, values=dict(notify=notify), focus="preferences", sample=["preferences"])

        open_form("open", draftNotify=True, draftMode="auto", draftProtocol="HTTPS",
                  draftConnections=4, draftVolume=60, draftPath="Downloads")
        if name == "form-protocol":
            add("protocol", "protocol", sample=["protocolMenu"], on="preferences")
            key("last", "End", sample=["protocolMenu"], on="preferences")
            key("select", "Return", values=dict(draftProtocol="SFTP"), on="preferences", absent=["protocolMenu"])
            done("apply", "apply", True)
            open_form("saved", draftProtocol="SFTP")
            done("dismiss", "cancel", True)
        elif name == "form-draft":
            add("keyboard", "nav.general", "tab-to", focus="nav.general", on="preferences")
            key("down", "Down", target="nav.general", focus="nav.network", on="preferences",
                values=dict(section="network"))
            key("tab", "Tab", target="nav.network", focus="notify", on="preferences")
            key("toggle", "space", target="notify", values=dict(draftNotify=False), on="preferences")
            add("mode", "manual", values=dict(draftMode="manual"), on="preferences")
            add("general", "stacked.general", on="preferences",
                values=dict(section="general", draftNotify=False, draftMode="manual"))
            add("network", "stacked.network", values=dict(section="network"), on="preferences")
            key("left", "Left", target="stacked.network", focus="stacked.general", on="preferences",
                values=dict(section="general"))
            add("path", "path", focus="path", on="preferences")
            add("clear", "path", "clear", values=dict(draftPath=""), on="preferences")
            add("invalid", "apply", focus="path", sample=["invalid"], on="preferences")
            add("fix", "path", "type", text="cache", values=dict(draftPath="cache"), on="preferences")
            add("retain", "nav.network", on="preferences",
                values=dict(section="network", draftPath="cache", draftMode="manual", draftNotify=False))
            done("apply", "apply", False)
            open_form("reopen", draftNotify=False, draftPath="cache", draftMode="manual")
            add("change", "notify", values=dict(draftNotify=True), on="preferences")
            done("cancel", "cancel", False)
            open_form("unchanged", draftNotify=False, draftPath="cache", draftMode="manual")
            key("escape", "Escape", focus="preferences", values=dict(notify=False))
        else:
            add("connections", "connections", "tab-to", focus="connections", on="preferences")
            key("increase", "Up", target="connections", on="preferences", values=dict(draftConnections=5))
            add("volume", "volume", "tab-to", focus="volume", on="preferences")
            key("louder", "Right", target="volume", on="preferences", values=dict(draftVolume={"gt": 60}))
            add("browse", "browse", sample=["pathDialog"], on="preferences")
            key("close", "Escape", on="preferences", absent=["pathDialog"], sample=["browse"],
                values=dict(draftConnections=5, draftVolume={"same": "louder"}, draftPath="Downloads"))
            done("cancel", "cancel", True)
            open_form("rollback", draftConnections=4, draftVolume=60, draftPath="Downloads")
            done("dismiss", "cancel", True)
    return dict(start=page, before={"page": page}, steps=steps)


# 独立的 zh_CN.UTF-8 升序参照。按记录标识核对可见片段，允许滚动跟随选中行。
NAME_ORDER = tuple("row." + key for key in (
    "t02 t04 t11 t16 t21 t26 t31 t36 t41 t46 t06 t10 t12 t13 t14 t15 "
    "t17 t18 t19 t20 t22 t23 t24 t25 t27 t28 t29 t30 t32 t33 t34 t35 "
    "t37 t38 t39 t40 t42 t43 t44 t45 t47 t48 t05 t07 t08 t09 t01 t03"
).split())


def visible_rows(state):
    rows = []
    for key, item in state["objects"].items():
        if key.startswith("row."):
            try:
                x, y = hit_point(item, state["window"])
            except ValueError:
                continue
            rows.append((y, key))
    return [k for _, k in sorted(rows)]


def observed(condition, state, history, vector=None):
    """比较动作前后相同业务对象，不能仅凭坐标变化、已发事件或颜色相似判断成功。"""
    values = state["values"]
    if condition == "list-position":
        # 纵向滚动值相同也可能看不到名称列。核对同一条记录在列表内的横纵位置。
        def position(snapshot):
            objects = snapshot["objects"]
            row, view = objects["row.t01"]["rect"], objects["list"]["rect"]
            return row[0] - view[0], row[1] - view[1]

        return all(math.isclose(a, b, abs_tol=1e-6)
                   for a, b in zip(position(history["search"]), position(state)))
    if condition == "narrower":
        start = history["select"]["objects"]["sortName"]["rect"][2]
        end = state["objects"]["sortName"]["rect"][2]
        return bool(vector and vector[0] < 0 and math.isclose(end - start, vector[0], abs_tol=1e-6))
    if condition in ("reordered", "reversed"):
        previous = history["drag" if condition == "reordered" else "sort"]
        a, b = visible_rows(previous), visible_rows(state)
        order = NAME_ORDER if condition == "reordered" else NAME_ORDER[::-1]
        if min(len(a), len(b)) < 2 or a == b or b[0] not in order:
            return False
        start = order.index(b[0])
        return tuple(b) == order[start:start + len(b)]
    if condition == "lower-panel":
        before = history["history"]["objects"]
        after = state["objects"]
        return (after["splitter"]["rect"][1] < before["splitter"]["rect"][1]
                and after["details"]["rect"][3] > before["details"]["rect"][3])
    if condition == "date":
        old = history["ready"]["values"]["date"]
        return values.get("date", "")[:7] == old[:7] and values["date"] != old
    if condition == "sent":
        return (history["enable"]["values"].get("sent") in (False, 0)
                and values.get("sent") in (True, 1))
    if condition == "unchanged":
        before = history["ready"]["values"]
        names = ("date", "color", "font" if "font" in before else "family")
        return all(k in values and k in before and values[k] == before[k] for k in names)
    raise ValueError(f"未知业务断言 {condition}")


def physical_drag(state, target, vector):
    """缩列向量描述宽度增减。用按下前表头边缘的实际抓手方向还原物理轨迹。"""
    if target != "columnGrip":
        return vector
    objects = state["objects"]
    if "sortName" not in objects:
        raise ValueError("缺少名称表头，无法核验列宽方向")
    left, top, width, height = objects["sortName"]["rect"]
    x, y = hit_point(objects[target], state["window"])
    if width <= 0 or not top <= y < top + height or x == left + width / 2:
        raise ValueError("抓手未落在名称表头的可辨识列边缘")
    # 部分视图在从右向左窗口中仍从左侧排列表头，因此按实测边缘转换。
    return [-vector[0], vector[1]] if x < left + width / 2 else vector


def drag(display, state, target, vector):
    window = state["window"]
    item = state["objects"][target]
    point = hit_point(item, window)
    vector = physical_drag(state, target, vector)
    path = [display.move_to(item, window)]
    origin = list(display.origin)
    time.sleep(.08)
    display.mouse(1, True)
    try:
        time.sleep(.10)
        for i in range(1, 9):
            xy = [v + d * i / 8 for v, d in zip(point, vector)]
            path.append(display.move_to(dict(rect=[0, 0, window["width"], window["height"]], hit=xy), window))
            time.sleep(.045)
    finally:
        display.mouse(1, False)
    return dict(pathPx=path, originPx=origin)


def check_drag(step, event, previous):
    target, window = previous["objects"][step["target"]], previous["window"]
    point = hit_point(target, window)
    scale = window["scale"]
    start = event["originPx"]
    vector = physical_drag(previous, step["target"], step["vector"])
    expected = [[offset + math.floor((v + d*i/8) * scale) for v, d, offset in
                 zip(point, vector, start)] for i in range(9)]
    if event["pathPx"] != expected or len(start) != 2:
        raise ValueError("列宽或分隔条拖动没有经过预期命中点")


def check_action(step, event, previous, frames, sizes):
    """对照原图对应的窗口位置和可命中范围，拒绝来自别的窗口或记录的输入。"""
    action, key = step["action"], step["target"]
    if event.get("beforeXid") != previous["xid"]:
        raise ValueError("输入前窗口已改变")
    if action == "leave-tooltip":
        if "tooltip" not in previous["state"]["objects"] or event.get("owner") != frames["close"]["xid"]:
            raise ValueError("提示窗口或所属窗口不符")
        previous = frames["close"]
    state = previous["state"]
    if key:
        obj = state["objects"][key]
        if "disabled" in obj["states"]:
            raise ValueError("目标控件已禁用")
        point = hit_point(obj, state["window"])
        if key == "expand" and state["framework"] == "libadwaita":
            hit_point(dict(rect=obj["headerRect"], hit=point), state["window"])
    if action == "drag":
        if event.get("originPx") != previous["originPx"]:
            raise ValueError("拖动起点不属于上一步窗口")
    elif action in ("click", "hover", "activate", "day", "leave-tooltip"):
        if action == "day":
            x, y, w, h = obj["rect"]
            point = hit_point(dict(obj, hit=[x + w * .24, y + h * .60]), state["window"])
        if action == "activate":
            double = state["framework"] in ("gtk4", "libadwaita", "qt5", "qt6")
            if event.get("gesture") != ("double-click" if double else "click"):
                raise ValueError("实际行激活方式不符")
        pixels = [v + math.floor(p * state["window"]["scale"]) for v, p in zip(previous["originPx"], point)]
        if len(pixels) != 2 or event.get("pointPx") != pixels:
            raise ValueError("输入位置没有命中上一步的可见目标")
    elif action in ("type", "key"):
        if (key and state["focus"] != key or event.get("keys") != step.get("text", step.get("key"))):
            raise ValueError("输入焦点或按键与计划不符")
    elif action == "resize" and event.get("size") != sizes[step["size"]]:
        raise ValueError("请求的窗口尺寸不符")
