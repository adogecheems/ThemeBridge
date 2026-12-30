# SPDX-License-Identifier: GPL-3.0-or-later
"""用独立输入程序复测弹层和临时对象。样例、取证、判据均由受测工作树提供。"""
import argparse
from hashlib import sha256
from math import ceil, floor
import os
import re
from pathlib import Path
import signal
import subprocess
import sys
import time

# 从另一棵树调用时，明确从当前受测仓库加载完整的原采集环境。
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path.cwd()))

from tools.visual.workspace import matrix
from tools.visual.workspace.exercise import report
from tools.visual.workspace.exercise.__main__ import load_plan
from tools.visual.workspace.exercise.actions import Exercise, POPUPS
from tools.visual.workspace.exercise.capture import Unavailable, outside
from tools.visual.workspace.exercise.evidence import flags, visible
from tools.visual.workspace.replay.display import hit_point
from tools.visual.workspace.replay.session import ROOT, private_desktop, write
from tools.visual.workspace.spec.validate import read_json, require

SCRIPT = Path(__file__).resolve()
TRIGGERS = {name: popup for popup, (_, name) in POPUPS.items()}
TRIGGERS.update(submenuTrigger="submenu", infoTrigger="popover")


def exit_point(rect, window):
    """优先在控件外、原窗中线内侧移出。阴影和圆角可能直接命中下层窗口。"""
    x, y, w, h = rect
    width, height = window["width"], window["height"]
    cx, cy = width // 2, height // 2
    # 弹层阴影会覆盖整条边。选距四边最远的候选点，仍由原采集器回读实际命中窗口。
    points = ((cx, floor(y)-3), (cx, ceil(y+h)+2), (floor(x)-3, cy), (ceil(x+w)+2, cy),
              (cx, 2), (cx, height-3), (2, cy), (width-3, cy))

    def inset(point):
        px, py = point
        return min(px, width-1-px, py, height-1-py)

    for px, py in sorted(points, key=inset, reverse=True):
        if (0 <= px < width and 0 <= py < height and not (x <= px < x+w and y <= py < y+h)):
            return [px, py]
    return outside(rect, window)


def adjacent(state, name):
    """先移至同一列表的另一行，跨入列表和行间移动均有独立的真实坐标。"""
    window = state["window"]
    target = state["objects"][name]
    x, y, w, h = target["rect"]
    nearby = []
    for key, obj in state["objects"].items():
        if key != name and key.startswith("row.") and visible(state, key):
            px, py = hit_point(obj, window)
            # 相邻行的名称可能弹出提示并遮住待测行。只改变移开位置，目标命中仍用原始坐标。
            progress = "progress." + key.removeprefix("row.")
            if visible(state, progress):
                proposed = hit_point(state["objects"][progress], window)
                if all(a <= int(proposed[0]) < a+width and b <= int(proposed[1]) < b+height
                       for a, b, width, height in (obj["rect"], obj.get("clip", obj["rect"]))):
                    px, py = proposed
            if not (x <= int(px) < x+w and y <= int(py) < y+h):
                nearby.append((abs(py-y-h/2), key, px, py))
    if nearby:
        return list(min(nearby)[2:])
    return exit_point(target["rect"], window)


def opened(before, after, name):
    popup = TRIGGERS.get(name)
    if (popup and visible(before, name) and not visible(before, popup)
            and after["active"] and visible(after, popup)):
        return popup


def owner_restored(current, owner, name, popup):
    return (current["active"] and current["window"]["xid"] == owner["window"]["xid"]
            and current["page"] == owner["page"] and visible(current, name)
            and popup not in current["objects"])


class _DialogFocusVisible(Exception):
    """结束本次整窗 Tab 遍历，仍须实际关闭弹窗并核对回焦。"""


def dialog_focus_visible(frames, name, xid, page):
    """仅整窗有标识时，真实 Tab 后焦点可见性变化可结束遍历，不能证明对象切换。"""
    if len(frames) < 2:
        return False
    before, after = frames[-2:]
    event = after["input"]
    if (event["action"] != "tab" or not event.get("dispatched") or event.get("tabs") != [name]
            or event.get("target") != name or event["beforeSeq"] != before["state"]["seq"]
            or after["state"]["seq"] <= event["beforeSeq"]
            or before["state"]["values"] != after["state"]["values"] or after["state"]["values"].get("loading")):
        return False
    for frame, expected in ((before, False), (after, True)):
        state = frame["state"]
        if (frame["focusXid"] != xid or state["window"]["xid"] != xid or state["page"] != page
                or set(state["objects"]) != {name} or not enabled(state, name)
                or state["focus"] != name or "focused" not in flags(state, name)
                or state["objects"][name].get("focusVisible") is not expected):
            return False
    old, new = (frame["state"]["objects"][name] for frame in (before, after))
    return old["rect"] == new["rect"] and old.get("type") == new.get("type")


def menu_chain(frames, owner, target):
    """沿同一父菜单回溯真实的打开操作。不能把任意主窗口视为上一层。"""
    if target != "submenuTrigger" or not visible(owner, "menuPopup"):
        return None
    for index in range(len(frames)-1, 0, -1):
        frame = frames[index]
        state, event = frame["state"], frame["input"]
        if visible(state, "submenu"):
            continue
        if (not state["active"] or state["window"]["xid"] != owner["window"]["xid"]
                or state["page"] != owner["page"] or not visible(state, "menuPopup")):
            return None
        if event["action"] == "click":
            origin = frames[index-1]["state"]
            if (event.get("dispatched") and event.get("target") == "menuButton"
                    and event.get("reveals") == "menuPopup" and event["beforeSeq"] == origin["seq"]
                    and origin["active"] and origin["page"] == owner["page"]
                    and enabled(origin, "menuButton") and "menuPopup" not in origin["objects"]):
                return origin
            return None
    return None


def chain_closed(current, origin):
    return (origin is not None and owner_restored(current, origin, "menuButton", "menuPopup")
            and "submenu" not in current["objects"] and "submenuTrigger" not in current["objects"]
            and current["focus"] == "menuButton" and "focused" in flags(current, "menuButton"))


def enabled(state, name):
    return state["active"] and visible(state, name) and "disabled" not in flags(state, name)


def focused_row(state, name):
    """容器持有焦点时还必须能在可见子项中找到唯一的焦点标记。"""
    return (state["active"] and state["focus"] in (name, "list") and visible(state, name)
            and "disabled" not in flags(state, name)
            and [k for k in state["objects"] if k.startswith("row.") and "focused" in flags(state, k)] == [name])


def inside_list(state, name):
    """从目标以外的可见行开始，避免首次跨进列表时尚未触发逐行悬停。"""
    window = state["window"]
    candidates = []
    for key, obj in state["objects"].items():
        if key.startswith("row.") and key != name and visible(state, key):
            x, y = hit_point(obj, window)
            candidates.append((y, x))
    if not candidates:
        raise Unavailable("列表中没有其他可见行")
    # 滚动后位于末行的指针可能提前落在新目标上。优先用第一行。
    y, x = min(candidates)
    return [x, y]


def wheel_steps(state, name):
    """只使用当前可见行选择滚动方向和轮数，不用行号伪造屏幕坐标。"""
    numbers = sorted(int(k[5:]) for k in state["objects"]
                     if re.fullmatch(r"row[.]t[0-9]{2}", k) and visible(state, k))
    if not numbers:
        raise Unavailable("没有可见行可供判断滚动方向")
    target = int(name[-2:])
    if numbers[0] <= target <= numbers[-1]:
        return 0
    distance = max(numbers[0]-target, target-numbers[-1])
    ticks = 1 if distance < 4 else 2 if distance < 10 else 4
    return ticks if target > numbers[-1] else -ticks


def scroll_position(state):
    values = state["values"]
    return (values.get("scrollRaw", values.get("scroll")),
            tuple(sorted((k, tuple(o["rect"])) for k, o in state["objects"].items()
                         if k.startswith("row.") and visible(state, k))))


def stopped(previous=None):
    last = since = None

    def still(state):
        nonlocal last, since
        now = time.monotonic()
        current = scroll_position(state)
        if current != last or state["values"].get("scrollMoving") or current == previous:
            last, since = current, now
        return now-since >= .12

    return still


def search_ready(expected, clear):
    """筛选值可能早于列表代理更新。清空时必须能回到可见的真实传输行。"""
    stable = stopped()

    def ready(state):
        settled = stable(state)
        if not settled or not expected(state):
            return False
        return not clear or (not state["values"].get("filter") and visible(state, "list")
                             and any(k.startswith("row.") and visible(state, k) for k in state["objects"]))

    return ready


def drawer_ready():
    """在原超时内等待抽屉的可见位置连续稳定，避免只看到进入动画的起点。"""
    previous = since = None

    def ready(state):
        nonlocal previous, since
        if not state["active"] or not visible(state, "drawer"):
            previous = since = None
            return False
        item = state["objects"]["drawer"]
        position = (state["window"]["xid"], state["page"], item["rect"], item.get("clip"))
        now = time.monotonic()
        if position != previous:
            previous, since = position, now
            return False
        return now - since >= .1

    return ready


def arrow_plan(targets):
    return bool(targets) and all(
        re.fullmatch(r"row[.]t[0-9]{2}", t["object"]) and set(t["states"]) == {"focused", "pointer"}
        for t in targets)


class Followup(Exercise):
    """对真实按下动作作出响应，不向已变化的顶层发送原窗口坐标。"""

    down = None
    moving = False
    dialog_tab = None

    def check_press(self, state):
        owner, target = self.down
        popup = opened(owner, state, target)
        if popup:
            self.moving = False
            # 原位释放。若 Escape 连同父菜单一起关闭，须回到本次打开入口且入口持焦。
            origin = menu_chain(getattr(self, "frames", ()), owner, target)

            def restored(current):
                return owner_restored(current, owner, target, popup) or chain_closed(current, origin)

            state = super().act("release", target, timeout=3, predicate=lambda s:
                                restored(s) or (s["active"] and visible(s, popup)))
            if state["active"] and visible(state, popup):
                state = super().act("escape", popup, timeout=3, predicate=restored)
            require(restored(state), "弹层关闭后未回到原窗口和控件", target)
            raise Unavailable("按下即打开弹层，原位释放并核实关闭，未向弹层发送原控件移出操作")
        require(state["window"]["xid"] == owner["window"]["xid"] and state["page"] == owner["page"],
                "按下后出现未登记的窗口或页面", target)
        require(visible(state, target), "移出操作前目标消失", target)

    def current(self):
        state = super().current()
        # 原采集器在下一次 Tab 前读取最新状态。保留完整取证帧，避免反复穿过同一对象的内部控件。
        if self.dialog_tab and dialog_focus_visible(self.frames, *self.dialog_tab):
            raise _DialogFocusVisible
        # 嵌套菜单会在按下帧和实际移出之间延迟弹出。只检查即将使用的最后一次快照。
        if self.moving:
            self.check_press(state)
        return state

    def act(self, action, target=None, **kwargs):
        if action == "click" and target and target.startswith("file."):
            # 文件选中后还要在同一位置单独按住。避免第二次按下被解释为打开文件的双击。
            kwargs["minimum"] = max(.8, kwargs.get("minimum", 0))
            kwargs["timeout"] = max(kwargs["minimum"] + .2, kwargs.get("timeout", 0))
        if action == "key" and target == "search" and kwargs.get("predicate"):
            clear = kwargs.get("key") == "BackSpace"
            ready = search_ready(kwargs["predicate"], clear)
            kwargs.update(predicate=ready, minimum=.35, timeout=4)
            state = super().act(action, target, **kwargs)
            if clear and not ready(state):
                raise Unavailable("筛选值已清空但尚未确认可见的任务行")
            return state
        if action == "press":
            owner = self.current()
            self.down = owner, target
            expected = kwargs.pop("predicate", None)
            result = super().act(action, target, **kwargs, predicate=lambda s:
                                 opened(owner, s, target) or (expected(s) if expected else s["seq"] > owner["seq"]))
            self.check_press(result)
            return result
        if action in ("outside", "drag"):
            require(self.down and self.down[1] == target and self.display.held, "未按下对应控件", target)
            owner = self.down[0]
            if action == "outside":
                kwargs["point"] = exit_point(owner["objects"][target]["rect"], owner["window"])
            self.moving = True
            try:
                return super().act(action, target, **kwargs)
            finally:
                self.moving = False
        if action == "neutral":
            state = self.current()
            if not visible(state, target):
                raise Unavailable("移开前原控件已不可见")
            kwargs["point"] = (adjacent(state, target) if target.startswith("row.")
                               else exit_point(state["objects"][target]["rect"], state["window"]))
        return super().act(action, target, **kwargs)

    def pointer(self, name, wanted):
        # Tab 遍历可能将长表滚回开头。必须重新定位目标，禁止沿用滚动前的行坐标。
        if name.startswith("row."):
            state = self.reveal(name)
            if not visible(state, name):
                raise Unavailable("键盘遍历后重新滚动仍未找到原行")
            if wanted & {"hover", "selected-hover"} and "hover" not in flags(state, name):
                self.act("neutral", name, predicate=lambda s: "hover" not in flags(s, name))
        return super().pointer(name, wanted)

    def popup(self, name):
        # 关闭与回焦要求点击和 Escape 连续，Tab 遍历只用于独立焦点计划。
        targets = self.report["request"]["batch"]["targets"]
        if (name not in POPUPS or len(targets) != 1
                or targets[0]["object"] != name or targets[0]["states"] != ["focused"]):
            return super().popup(name)
        if name == "unsaved":
            self.unsaved()
        action, trigger = POPUPS[name]
        # 抽屉入口由 reveal 在收窄后定位，右键菜单沿用清单中的真实行。
        owner = self.reveal(trigger)
        if name == "unsaved" and not owner["values"].get("dirty"):
            raise Unavailable("未确认编辑区已有修改，未触发关闭")
        if not enabled(owner, trigger) or name in owner["objects"]:
            raise Unavailable("弹层入口不可用或弹层已经打开")
        ready = drawer_ready() if name == "drawer" else lambda s: s["active"] and visible(s, name)
        state = self.act(action, trigger, reveals=name, timeout=3,
                         minimum=.45 if name == "drawer" else .065, predicate=ready)
        if not ready(state):
            raise Unavailable("打开后未确认活动弹层，未发送 Tab")
        opened_window = state["window"]["xid"], state["page"]
        if opened_window[0] != owner["window"]["xid"] and set(state["objects"]) == {name}:
            self.dialog_tab = (name, *opened_window)
        internal = False
        try:
            self.keyboard({name: {"focused"}})
        except _DialogFocusVisible:
            internal = True
        finally:
            self.dialog_tab = None

        def restored(current):
            return (owner_restored(current, owner, trigger, name)
                    and (not internal or current["focus"] == trigger and "focused" in flags(current, trigger)))

        state = self.current()
        if internal:
            require(visible(state, name), "发送 Escape 前弹窗已消失", name)
        if visible(state, name):
            require(state["active"] and (state["window"]["xid"], state["page"]) == opened_window,
                    "键盘遍历后弹层窗口或页面已改变", name)
            state = self.act("escape", name, timeout=2, predicate=restored)
        require(restored(state), "弹层遍历后未返回原窗口和入口", name)
        if internal:
            require(self.frames[-1]["focusXid"] == owner["window"]["xid"], "焦点未回到原窗口", name)

    def inactive(self):
        # 临时菜单失活即可能销毁。只允许在前一帧确认过所属窗口后观察该行为。
        state = self.frames[-1]["state"]
        popup = next((key for key in POPUPS if visible(state, key)), None)
        if not popup or self.display.tip_owner:
            return super().inactive()
        source = POPUPS[popup][1]
        owner = next((frame["state"] for frame in reversed(self.frames[:-1])
                      if frame["state"]["window"]["xid"] != state["window"]["xid"]
                      and visible(frame["state"], source) and not visible(frame["state"], popup)), None)
        if not owner:
            return super().inactive()
        self.display.tip_owner = owner["window"]
        try:
            super().inactive()
        finally:
            self.display.tip_owner = None
        if not visible(self.frames[-1]["state"], popup):
            require(owner_restored(self.frames[-1]["state"], owner, source, popup), "失活后弹层丢失原窗口")
            raise Unavailable("移交焦点后弹层关闭，未观察到弹层内控件的失活状态")

    def transfer_action(self, name):
        """可见的按钮仍可能禁用，沿用连续操作场景的选择、暂停和移动路径。"""
        state = self.reveal("row.t01")
        if not enabled(state, "row.t01"):
            raise Unavailable("初始传输行当前无法选择")
        if state["values"].get("selected") != ["t01"]:
            state = self.act("click", "row.t01", timeout=3,
                             predicate=lambda s: s["values"].get("selected") == ["t01"])
        if state["values"].get("selected") != ["t01"]:
            raise Unavailable("未确认目标传输行单独选中")
        if enabled(state, name):
            return state
        if name == "undo":
            menu = self.reveal("moveWork")
            if not enabled(menu, "moveWork"):
                raise Unavailable("没有可用的移动操作")
            state = self.act("click", "moveWork", reveals=name, timeout=3,
                             predicate=lambda s: s["values"].get("category") == "work" and enabled(s, name))
            if state["values"].get("category") != "work":
                raise Unavailable("操作后未确认传输移入目标分类")
        elif name == "resume" and enabled(state, "pause"):
            # 暂停可能重排正在绘制的长表。只有选中行仍在且布局稳定后再采集。
            stable = stopped()
            state = self.act("click", "pause", reveals=name, minimum=.35, timeout=3,
                             predicate=lambda s: s["values"].get("transferStatus") == "paused"
                             and s["values"].get("selected") == ["t01"] and enabled(s, name) and stable(s))
            if state["values"].get("transferStatus") != "paused" or state["values"].get("selected") != ["t01"]:
                raise Unavailable("操作后未确认传输已暂停")
        if not enabled(state, name):
            raise Unavailable("选择传输行并执行前置操作后按钮不可用")
        return state

    def narrow_control(self, name, owner):
        """等待收窄后的实际入口。返回按钮只在原窗口进入选中行详情后可用。"""
        def same(state):
            return (state["active"] and state["page"] == "transfers" and state["layout"] == "modern"
                    and state["window"]["xid"] == owner["window"]["xid"] and state["values"].get("narrow"))

        def ready(state):
            return same(state) and (visible(state, "drawerButton") if name == "drawerButton"
                                    else visible(state, "row.t01") or visible(state, "back"))

        state = self.act("small", predicate=ready)
        if not ready(state):
            raise Unavailable("窗口收窄后未确认导航入口或第一行")
        if name == "drawerButton":
            return state

        def detail(s):
            return (same(s) and visible(s, "back") and visible(s, "details") and "list" not in s["objects"]
                    and s["values"].get("selected") == ["t01"])

        if visible(state, "back"):
            if not detail(state):
                raise Unavailable("收窄后无法确认当前详情的选区")
            return state
        # 与连续回放的行激活一致，避免只选中第一行就尝试按返回。
        gesture = "double-click" if state["framework"] in ("gtk4", "libadwaita", "qt5", "qt6") else "click"
        state = self.act(gesture, "row.t01", predicate=detail, reveals="back")
        if not detail(state):
            raise Unavailable("行激活后未确认首行详情及返回按钮")
        return state

    def reveal(self, name):
        state = self.current()
        if name in ("pause", "resume", "undo") and not enabled(state, name):
            return self.transfer_action(name)
        if visible(state, name):
            return state
        if name in ("drawerButton", "back") and state["layout"] == "modern" and state["page"] == "transfers":
            return self.narrow_control(name, state)
        if re.fullmatch(r"(?:row|progress)[.]t[0-9]{2}", name) and visible(state, "list"):
            # 再次到达同一位置时停止，避免反复滚动。长表按可见内容前进。
            visited = set()
            for _ in range(48):
                if visible(state, name) or not visible(state, "list"):
                    break
                position = scroll_position(state)
                ticks = wheel_steps(state, name)
                if not ticks or position in visited:
                    break
                visited.add(position)
                state = self.act("scroll", "list", ticks=ticks, minimum=.5, timeout=3, predicate=stopped(position))
            return state
        if name in ("submenuTrigger", "infoTrigger", "submenu", "popover"):
            if visible(state, "menuButton") and not visible(state, "menuPopup"):
                state = self.act("click", "menuButton", reveals="menuPopup", timeout=3,
                                 predicate=lambda s: visible(s, "menuPopup"))
            source = {"submenu": "submenuTrigger", "popover": "infoTrigger"}.get(name)
            if source and visible(state, source) and not visible(state, name):
                state = self.act("hover" if name == "submenu" else "click", source, reveals=name, timeout=2,
                                 predicate=lambda s: visible(s, name))
            return state
        return super().reveal(name)

    def arrow_rows(self, targets):
        """焦点和鼠标交接专用计划。保留每次真实方向键，独立于 Tab 结果。"""
        self.ready()
        self.report["navigation"] = "arrows"
        for item in targets:
            name = item["object"]
            self.report["current"] = name
            index = int(name[5:])
            origin = f"row.t{index-1:02}" if index > 1 else "row.t02"
            key = "Down" if index > 1 else "Up"
            try:
                state = self.current()
                if not focused_row(state, origin):
                    state = self.reveal(origin)
                    if not visible(state, origin) or "disabled" in flags(state, origin):
                        raise Unavailable("相邻行当前不可操作")
                    state = self.act("click", origin, predicate=lambda s: focused_row(s, origin))
                if not visible(state, "list") or not focused_row(state, origin):
                    raise Unavailable("相邻行没有唯一的行焦点")
                state = super().act("neutral", "list", point=inside_list(state, name),
                                    predicate=lambda s: "hover" not in flags(s, name))
                if not focused_row(state, origin) or not visible(state, state["focus"]):
                    raise Unavailable("移开鼠标后焦点已变")
                state = self.act("key", state["focus"], key=key, predicate=lambda s: focused_row(s, name),
                                 timeout=1.2)
                if not focused_row(state, name):
                    raise Unavailable("方向键后未到达目标行")
                if "pointer" in item["states"] and "hover" not in flags(state, name):
                    self.act("hover", name, predicate=lambda s: "hover" in flags(s, name))
            except Unavailable as error:
                self.report["issues"][name] = str(error)
                self.report.pop("pending", None)
        self.report.pop("current", None)

    def transfer_keys(self, name, wanted):
        """从真实的可用状态开始 Tab 遍历，避免在尚未选择传输行时跳过按钮。"""
        self.ready()
        try:
            state = self.reveal(name)
            if not enabled(state, name):
                raise Unavailable("遍历前未确认按钮可用")
            if "hover" in flags(state, name):
                self.act("neutral", name, predicate=lambda s: "hover" not in flags(s, name))
            self.keyboard({name: wanted})
        except Unavailable as error:
            self.report["issues"][name] = str(error)
            self.report.pop("pending", None)

    def replace_button(self, wanted):
        """单独操作替换按钮。找到正文中已有的字符后再遍历，保留未匹配时的禁用帧。"""
        self.ready()
        try:
            state = self.current()
            if not enabled(state, "replace"):
                values = state["values"]
                body = values.get("text", "")
                if (state["page"] != "editor" or not visible(state, "replace")
                        or not enabled(state, "find") or values.get("findText") != "" or "f" not in body):
                    raise Unavailable("当前正文或查找框不适合补测替换按钮")
                owner = state["window"]["xid"]

                def matches(current):
                    return (current["window"]["xid"] == owner and current["page"] == "editor"
                            and current["values"].get("text") == body
                            and current["values"].get("findText") == "f" and enabled(current, "replace"))

                state = self.act("click", "find", predicate=lambda s: s["focus"] == "find")
                if (state["window"]["xid"] != owner or state["focus"] != "find"
                        or state["values"].get("findText") != ""):
                    raise Unavailable("未能聚焦原窗口的空查找框")
                state = self.act("key", "find", key="f", reveals="replace", predicate=matches)
                if not matches(state):
                    raise Unavailable("输入后未确认匹配项及可用的替换按钮")
            if wanted & {"focused", "pointer"}:
                self.keyboard({"replace": wanted})
            if wanted & {"hover", "pressed", "release-outside"}:
                self.pointer("replace", wanted)
        except Unavailable as error:
            self.report["issues"]["replace"] = str(error)
            self.report.pop("pending", None)
        if self.display.held:
            raise RuntimeError("鼠标未释放")

    def run_batch(self, targets):
        self.report["controller"] = read_json(self.output.parent.parent/"controller.json")
        if arrow_plan(targets):
            return self.arrow_rows(targets)
        if len(targets) == 1:
            key = targets[0]["object"]
            wanted = set(targets[0]["states"])
            if key == "replace" and wanted and wanted <= {
                    "normal", "hover", "pressed", "release-outside", "focused", "pointer"}:
                return self.replace_button(wanted)
            if key in ("pause", "resume", "undo") and wanted and wanted <= {"focused", "pointer"}:
                return self.transfer_keys(key, wanted)
        # 菜单出现后先测子操作，避免先移交焦点导致菜单关闭。单独失活另保留真实记录。
        menu_items = {"moveWork", "infoTrigger", "submenuTrigger"}
        first = [dict(item, states=[f for f in item["states"] if f != "inactive"])
                 if item["object"] in menu_items else item for item in targets]
        super().run_batch([item for item in first if item["states"]])
        for item in targets:
            name = item["object"]
            if name in menu_items and "inactive" in item["states"]:
                try:
                    state = self.reveal(name)
                    if visible(state, name):
                        self.inactive()
                except Unavailable as error:
                    self.report["issues"][name] = str(error)
                    self.report.pop("pending", None)


def controller(plan_digest):
    return dict(version=1, script=SCRIPT.name, sha256=sha256(SCRIPT.read_bytes()).hexdigest(),
                planSha256=plan_digest)


def child(folder):
    # 仅在本批子进程选择输入驱动。沿用受测版本的启动器、采集器、状态审核和失败清理。
    from tools.visual.workspace.exercise import worker
    require(os.environ.get("GSETTINGS_BACKEND") == "keyfile"
            and os.environ.get("DBUS_SYSTEM_BUS_ADDRESS") == "disabled:"
            and Path(os.environ["HOME"]).name.startswith("tb-workspace-"), "需要隔离显示")
    root = folder.parent.parent
    spec, digest = load_plan(root)
    require(read_json(root/"controller.json") == controller(digest), "输入驱动变化")
    index = int(folder.name)
    require(folder == root/f"batches/{index:04d}" and 0 <= index < len(spec["batches"]), "批号错误")
    request = report.batch_request(spec["batches"][index], spec, read_json(root/"build.json"))
    require(request == read_json(folder/"request.json"), "批次与计划不符")
    worker.Exercise = Followup
    return worker.main(folder)


def execute(folder, request):
    folder.mkdir(parents=True)
    write(folder/"request.json", request)
    with private_desktop() as (env, prefix), (folder/"session.log").open("wb") as log:
        cmd = [*prefix, sys.executable, "-I", "-B", SCRIPT, "--child", folder]
        with subprocess.Popen(cmd, env=env, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                              start_new_session=True) as proc:
            try:
                return proc.wait(timeout=120+30*len(request["batch"]["targets"]))
            except subprocess.TimeoutExpired:
                return -1
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGTERM)
                    try:
                        proc.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait()


def run(root, audit, minimum):
    spec, digest = load_plan(root)
    marker = root/"controller.json"
    stamp = root/"build.json"
    identity = controller(digest)
    if not marker.exists() and not audit:
        require(not stamp.exists() and not (root/"batches").exists(), "须使用未运行的新计划")
        with (root/SCRIPT.name).open("xb") as archive:
            archive.write(SCRIPT.read_bytes())
        write(marker, identity)
        write(stamp, matrix.identity(spec["batches"]))
    require(read_json(marker) == identity, "计划或输入程序已变，请用原输入程序复查")
    archived = root/SCRIPT.name
    require(not archived.is_symlink() and sha256(archived.read_bytes()).hexdigest() == identity["sha256"],
            "归档输入程序与采集记录不符")
    original = read_json(stamp)
    if not audit:
        require(matrix.identity(spec["batches"]) == original, "续跑时受测构建变化")
    for i, batch in enumerate(spec["batches"]):
        folder = root/f"batches/{i:04d}"
        if not folder.exists() and not audit:
            available = next(int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()
                             if line.startswith("MemAvailable:"))
            if available < minimum*1024:
                print("内存不足，保留下次继续的计划")
                break
            print(f'第 {i+1}/{len(spec["batches"])} 批', batch["framework"], batch["layout"], batch["page"], flush=True)
            status = execute(folder, report.batch_request(batch, spec, original))
            if status:
                print("采集未完成，保留现场", folder, status, flush=True)
        if (folder/"result.json").exists():
            data = read_json(folder/"result.json")
            if data.get("complete"):
                require(data.get("controller") == identity, "批次与输入程序不符", folder.name)
    if not audit:
        require(matrix.identity(spec["batches"]) == original and controller(digest) == identity,
                "采集中受测构建或输入程序变化")
    summary = report.summarize(root, spec, original)
    print("复查", summary["audited"], "总计", summary["batches"], summary["counts"])
    if summary["errors"]:
        return 1
    return 0 if summary["counts"].get("observed", 0) == summary["states"] else 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--audit", action="store_true")
    group.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--min-memory-mib", type=int, default=0)
    args = parser.parse_args()
    root = args.plan.resolve()
    require((ROOT/"build").resolve() in root.parents and args.min_memory_mib >= 0, "目录或内存门槛无效")
    return child(root) if args.child else run(root, args.audit, args.min_memory_mib)


if __name__ == "__main__":
    sys.exit(main())
