# SPDX-License-Identifier: GPL-3.0-or-later
"""在原回放的私有 Xvfb 中记录应用真实状态和事件。"""
import ctypes as c
from hashlib import sha256
import time

from ..replay.display import Display
from ..replay.launch import mapped_files, verify_load
from ..replay.worker import Driver, timestamp
from .evidence import TARGETED, flags, visible


class Unavailable(Exception):
    """目标当前不可操作，保留已观察到的其他状态。"""


class Screen(Display):
    sink = None
    buttons = None
    tip_owner = None

    def mouse(self, number, down):
        super().mouse(number, down)
        if self.buttons is not None:
            pointer, held = self.position()
            if number != 1 or held != down:
                raise RuntimeError("双击按键回读不符")
            self.buttons.append(dict(atNs=time.monotonic_ns(), held=held, pointerPx=pointer))

    def focus(self):
        focused, revert = c.c_ulong(), c.c_int()
        self.x.XGetInputFocus(self.display, c.byref(focused), c.byref(revert))
        return focused.value

    def park(self):
        # 无窗口管理器时用真实的第二个 X 窗口接收顶层焦点。应用自己报告失活状态。
        self.x.XCreateSimpleWindow.restype = c.c_ulong
        self.sink = self.x.XCreateSimpleWindow(self.display, self.root, self.screen.width-2,
                                               self.screen.height-2, 1, 1, 0, 0, 0)
        self.x.XMapWindow(self.display, self.sink)
        self.x.XSetInputFocus(self.display, self.sink, 1, 0)
        self.x.XSync(self.display, False)
        if self.focus() != self.sink:
            raise RuntimeError("未能让第二个窗口接收焦点")
        return self.sink

    def restore(self):
        self.x.XDestroyWindow(self.display, self.sink)
        self.sink = None
        self.sync()

    def sync(self, window=None):
        if not self.sink:
            return super().sync(window)
        windows = self.windows()
        if self.tip_owner and window == self.tip_owner and self.xid != window["xid"]:
            # 独立提示失活时可能立刻关闭。只允许回到触发它的同一实际窗口。
            owner = windows.get(window["xid"])
            if owner and [owner.width, owner.height] == [window[k]*self.scale for k in ("width", "height")]:
                self.xid = window["xid"]
                self.size = [owner.width, owner.height]
                self.origin = [owner.x, owner.y]
        frame = windows.get(self.xid)
        return bool(window and window["xid"] == self.xid and frame and self.focus() == self.sink
                    and self.size == [frame.width, frame.height] and self.origin == [frame.x, frame.y])

    def position(self):
        root, child, mask = c.c_ulong(), c.c_ulong(), c.c_uint()
        rx, ry, wx, wy = (c.c_int() for _ in range(4))
        if not self.x.XQueryPointer(self.display, self.root, c.byref(root), c.byref(child),
                                    c.byref(rx), c.byref(ry), c.byref(wx), c.byref(wy), c.byref(mask)):
            raise RuntimeError("读不到指针位置")
        return [rx.value, ry.value], bool(mask.value & 256)

    def move_local(self, point, window):
        return self.move_to(dict(rect=[0, 0, window["width"], window["height"]], hit=point), window)


def outside(rect, window):
    x, y, w, h = rect
    for px in (1, window["width"]-2):
        for py in (1, window["height"]-2):
            if not (x <= px < x+w and y <= py < y+h):
                return [px, py]
    raise Unavailable("控件占满窗口，无法在窗内移出")


class Recorder(Driver):
    def __init__(self, *args):
        super().__init__(*args)
        self.images = {}
        self.frames = self.report["frames"]

    def wait(self, predicate, *, minimum=.065, timeout=.6, required=False):
        start = time.monotonic()
        while True:
            state = self.read()
            elapsed = time.monotonic() - start
            if state and elapsed >= minimum and predicate(state):
                return state
            if elapsed > timeout:
                if state and not required:
                    return state
                raise RuntimeError("实窗或目标状态等待超时")
            time.sleep(.016)

    def capture(self, event, state):
        screen = self.display
        theme = self.report["environment"]["theme"]
        # 补测没有指定过渡时点。原图两侧快照不一致时只记录重新实测的稳定状态。
        for _ in range(3):
            load = verify_load(self.options, theme, state, mapped_files(self.process.pid))
            pointer, held = screen.position()
            focus = screen.focus()
            when = timestamp()
            surface = screen.capture_frame()
            current = self.read()
            if current == state:
                break
            state = current or self.wait(lambda s: True, minimum=0, timeout=2)
        else:
            raise RuntimeError("取图时状态持续变化")
        pixels = sha256(surface.get_data()).hexdigest()
        key = (tuple(screen.size), pixels)
        if key not in self.images:
            tmp = self.output/"capture.tmp"
            surface.write_to_png(str(tmp))
            digest = sha256(tmp.read_bytes()).hexdigest()
            tmp.replace(self.output / (digest + ".png"))
            self.images[key] = digest
        digest = self.images[key]
        self.frames.append(dict(input=event, state=state, timestamp=when,
                                requestNs=screen.request_ns, xid=screen.xid, focusXid=focus, load=load,
                                held=held, pointerPx=pointer, originPx=screen.origin, sizePx=screen.size,
                                screenshot=digest+".png", sha256=digest))
        return state

    def ready(self):
        state = self.wait(lambda s: s["active"] and s["page"] == self.options["page"], minimum=.18,
                          timeout=20, required=True)
        now = time.monotonic_ns()
        self.capture(dict(action="ready", startedNs=now, completedNs=now, timestamp=timestamp()), state)

    def current(self):
        state = self.wait(lambda s: True, minimum=0, timeout=2)
        old = self.frames[-1]["state"]
        if old != state:
            now = time.monotonic_ns()
            state = self.capture(dict(action="observe", beforeSeq=old["seq"], dispatched=False,
                              startedNs=now, completedNs=now, timestamp=timestamp()), state)
        return state

    def act(self, action, target=None, *, reveals=None, point=None, ticks=None, key=None, predicate=None,
            minimum=.065, timeout=.65):
        state = self.current()
        event = dict(action=action, target=target, beforeSeq=state["seq"], timestamp=timestamp(),
                     startedNs=time.monotonic_ns(), dispatched=False)
        screen = self.display
        if reveals:
            event["reveals"] = reveals
        self.report["pending"] = event
        if action in TARGETED:
            if not state["active"] or not visible(state, target):
                raise Unavailable("目标不可见或离开裁剪区")
            if "disabled" in flags(state, target):
                raise Unavailable("目标已禁用")
            step = dict(action=action, target=target, ticks=ticks)
            if action == "double-click":
                screen.buttons = event["buttons"] = []
            try:
                event["pointPx"] = screen.pointer(step, state)
            finally:
                screen.buttons = None
            event["originPx"] = screen.origin
            if action == "scroll":
                event["ticks"] = ticks
        elif action == "leave-tooltip":
            # GTK 的提示有独立 X 窗口。先确认悬停前原窗口仍可操作。
            source = self.frames[-2]["state"]
            if (not visible(state, "tooltip") or not visible(source, target)
                    or not screen.sync(source["window"])):
                raise Unavailable("提示已消失或所属窗口不可用")
            event["owner"] = screen.xid
            event["pointPx"] = screen.move_to(source["objects"][target], source["window"])
            event["originPx"] = screen.origin
        elif action in ("outside", "drag", "neutral"):
            event["pointPx"] = screen.move_local(point, state["window"])
        elif action == "release":
            if not screen.held:
                raise RuntimeError("没有按下事件")
            event["pointPx"] = screen.position()[0]
            screen.mouse(1, False)
        elif action == "deactivate":
            event["focusXid"] = screen.park()
        elif action == "activate":
            screen.restore()
        elif action == "small":
            event["size"] = self.sizes["small"]
            screen.resize(*event["size"])
        elif action == "select-all":
            if not state["active"] or state["focus"] != target or not visible(state, target):
                raise Unavailable("输入焦点不在目标")
            screen.key_event("Control_L", True)
            try:
                screen.key("a")
            finally:
                screen.key_event("Control_L", False)
        elif action in ("escape", "key"):
            if action == "escape" and (not state["active"] or not visible(state, target)):
                raise Unavailable("关闭前弹层已消失或失活")
            if action == "key" and (not state["active"] or state["focus"] != target):
                raise Unavailable("按键前焦点不在目标")
            event["key"] = "Escape" if action == "escape" else key
            screen.key(event["key"])
        elif action != "wait":
            raise ValueError("未知操作")
        event.update(completedNs=time.monotonic_ns(), dispatched=action != "wait")
        if predicate is None:
            predicate = lambda s: s["seq"] > state["seq"]
        after = self.wait(predicate, minimum=minimum, timeout=timeout)
        after = self.capture(event, after)
        self.report.pop("pending")
        return after

    def keyboard(self, names):
        # 共用一次实际遍历。只合并没命中待测控件的中间按键，保留每个焦点名称。
        todo = set(names)
        end = time.monotonic() + 12
        paths, groups = [], []
        for _ in range(48):
            if not todo or time.monotonic() >= end:
                break
            if not paths:
                state = self.current()
                start = time.monotonic_ns()
                instant = timestamp()
            focus = state["focus"]
            profiles = self.manifest["layouts"][state["layout"]] | self.manifest["pages"][state["page"]]["objects"]
            grouped = focus is None or profiles.get(focus) in ("surface", "popup")
            self.display.key("Tab")
            after = self.wait(lambda s: s["active"] and s["focus"] != focus, minimum=.015,
                              timeout=.90 if grouped else 6)
            if not after["active"] or after["window"]["xid"] != state["window"]["xid"]:
                raise RuntimeError("按键期间窗口改变")
            target = after["focus"]
            paths.append(target)
            if target in todo or focus in todo:
                event = dict(action="tab", target=target, tabs=paths, timestamp=instant, startedNs=start,
                             beforeSeq=self.frames[-1]["state"]["seq"], completedNs=time.monotonic_ns(), dispatched=True)
                after = self.capture(event, after)
                paths = []
                if target in todo and target != focus:
                    todo.remove(target)
                    if "pointer" in names[target] and visible(after, target):
                        self.act("hover", target, predicate=lambda s: "hover" in flags(s, target))
            # 即使循环在本次按键后终止，末帧也必须对应最后一次实际到达的焦点。
            state = after
            if not groups or groups[-1] != target:
                groups.append(target)
            # 六页侧栏可能连续报告同一容器，给键盘留下穿过所有行的机会。
            limit = len(self.manifest["pages"]) + 2 if grouped else 4
            if (target == focus and not grouped or len(paths) >= limit and len(set(paths[-limit:])) == 1
                    or any(groups[-n:] == groups[-2*n:-n] == groups[-3*n:-2*n]
                           for n in range(2, len(groups)//3+1))):
                break
        if paths:
            self.capture(dict(action="tab", target=state["focus"], tabs=paths, timestamp=instant, startedNs=start,
                              beforeSeq=self.frames[-1]["state"]["seq"], completedNs=time.monotonic_ns(),
                              dispatched=True), state)
