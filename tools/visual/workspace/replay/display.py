# SPDX-License-Identifier: GPL-3.0-or-later
"""只操作当前测试进程在私有 Xvfb 中创建的窗口。"""
import ctypes as c
import math
import re
import subprocess
import time

import cairo

from ... import x11


FRAME_NS = 1_000_000_000 // 60


def prepare_display():
    # Xvfb 可分配大画布但仍只激活 1280×1024 的输出，超出部分无法点击。
    x, display, _ = x11.connect()
    try:
        def current():
            result = subprocess.run(["xrandr", "--current"], check=True, capture_output=True, text=True)
            match = re.search(r"^(\S+) connected (?:primary )?(\d+)x(\d+)\+", result.stdout, re.M)
            if not match:
                raise RuntimeError("无法识别独立显示的活动区域")
            name, w, h = match.groups()
            return name, int(w), int(h)
        name, width, height = current()
        if width < 2880 or height < 2048:
            for args in (["--newmode", "workspace", "380", "2880", "2900", "2950", "3050",
                          "2048", "2050", "2052", "2100"],
                         ["--addmode", name, "workspace"], ["--output", name, "--mode", "workspace"]):
                subprocess.run(["xrandr", *args], check=True)
        _, width, height = current()
        if width < 2880 or height < 2048:
            raise RuntimeError("活动输出小于可点击范围")
        return [width, height]
    finally:
        x.XCloseDisplay(display)


def hit_point(obj, window):
    """返回窗口内可见区域中的逻辑命中点，显式命中点不可悄悄改为中心。"""
    left, top, right, bottom = 0, 0, window["width"], window["height"]
    for key in ("rect", "clip"):
        if key in obj:
            x, y, w, h = obj[key]
            left, top = max(left, x), max(top, y)
            right, bottom = min(right, x + w), min(bottom, y + h)
    x, y = obj.get("hit", [(left + right) / 2, (top + bottom) / 2])
    if not (left <= x < right and top <= y < bottom):
        raise ValueError(f"对象不在可命中区，实测 {obj}")
    return x, y


class _ErrorEvent(c.Structure):
    _fields_ = [("type", c.c_int), ("display", c.c_void_p), ("resource", c.c_ulong),
                ("serial", c.c_ulong), ("error", c.c_ubyte), ("request", c.c_ubyte),
                ("minor", c.c_ubyte)]


class Display(x11.Window):
    """无窗口管理器的独立显示。只分配顶层窗口激活，控件焦点完全由实际输入决定。"""

    def __init__(self, process, scale):
        self.x, self.display, self.input = x11.connect()
        self.process, self.scale = process, scale
        self.x.XDefaultRootWindow.restype = c.c_ulong
        self.x.XGetImage.restype = c.POINTER(x11._Image)
        self.root = self.x.XDefaultRootWindow(self.display)
        self.xid = None
        self.origin = self.size = None
        self.held = False
        self.screen = self.attributes(self.root)
        self.moves = []
        # 菜单可能在 XQueryTree 和 XGetWindowProperty 之间消失。重读窗口树，
        # 只将查询已关闭窗口和激活已隐藏窗口的竞态作为暂时不可用。
        self.errors = []
        handler = c.CFUNCTYPE(c.c_int, c.c_void_p, c.POINTER(_ErrorEvent))

        @handler
        def reject_unexpected(_, pointer):
            event = pointer.contents
            if (event.error == 3 and event.request in (3, 20, 42)
                    or event.error == 8 and event.request == 42):
                return 0
            self.errors.append((event.error, event.request, event.resource))
            return 0

        self.handler = reject_unexpected
        self.x.XSetErrorHandler.restype = c.c_void_p
        self.original = self.x.XSetErrorHandler(self.handler)

    def check_errors(self):
        if self.errors:
            raise RuntimeError(f"X11 事件失败 {self.errors}")

    def close(self):
        if self.held:
            self.button(False)
        self.x.XCloseDisplay(self.display)
        self.x.XSetErrorHandler(c.c_void_p(self.original))
        self.check_errors()

    def windows(self):
        children, count = c.POINTER(c.c_ulong)(), c.c_uint()
        root, parent = c.c_ulong(), c.c_ulong()
        if not self.x.XQueryTree(self.display, self.root, c.byref(root), c.byref(parent),
                                 c.byref(children), c.byref(count)):
            raise RuntimeError("无法检查窗口树")
        try:
            ids = list(children[:count.value]) if count.value else []
        finally:
            if children:
                self.x.XFree(children)
        result = {}
        for xid in ids:
            if self.property(xid, b"_NET_WM_PID") != [self.process.pid]:
                continue
            attrs = self.attributes(xid)
            if attrs.map_state == 2 and min(attrs.width, attrs.height) > 1:
                result[xid] = attrs
        self.check_errors()
        return result

    def managed_toplevel(self, xid):
        # 对话框也可能设置临时父窗。只接受同进程、由 WM 管理的普通窗和独立对话框。
        kinds = self.property(xid, b"_NET_WM_WINDOW_TYPE")
        parent = self.property(xid, b"WM_TRANSIENT_FOR")
        if not kinds:
            return not parent
        allowed = {self.x.XInternAtom(self.display, b"_NET_WM_WINDOW_TYPE_" + name, False)
                   for name in (b"NORMAL", b"DIALOG")}
        return kinds[0] in allowed and (not parent or self.property(parent[0], b"_NET_WM_PID") == [self.process.pid])

    def place(self, xid, frame):
        # 某些从右向左的顶层窗口将原点初始化为负的整窗宽度。
        # 只接管完全离屏的普通窗口位置，弹出层、窗口大小与内容布局保持原样。
        if frame.redirect or (frame.x < self.screen.width and frame.y < self.screen.height
                              and frame.x + frame.width > 0 and frame.y + frame.height > 0):
            return False
        if not self.managed_toplevel(xid):
            return False
        self.relocate(xid, frame, "window-offscreen")
        return True

    def relocate(self, xid, frame, reason):
        entry = dict(xid=xid, fromPx=[frame.x, frame.y], reason=reason)
        self.moves.append(entry)
        self.x.XMoveWindow(self.display, xid, 0, 0)
        self.x.XSync(self.display, False)
        actual = self.attributes(xid)
        entry["toPx"] = [actual.x, actual.y]
        if entry["toPx"] != [0, 0] or (actual.width, actual.height) != (frame.width, frame.height):
            raise RuntimeError("顶层位置未还原或窗口尺寸已改变")

    def sync(self, window=None):
        frames = self.windows()
        if not frames:
            return False
        focused, revert = c.c_ulong(), c.c_int()
        self.x.XGetInputFocus(self.display, c.byref(focused), c.byref(revert))
        normal = [xid for xid, frame in frames.items() if not frame.redirect]
        # 无 WM 时以堆叠顺序激活新窗口。弹出菜单沿用原窗口的键盘抓取。
        if normal and self.place(normal[-1], frames[normal[-1]]):
            return False
        if normal and focused.value != normal[-1] and focused.value not in set(frames) - set(normal):
            self.x.XSetInputFocus(self.display, normal[-1], 1, 0)
            self.x.XSync(self.display, False)
        if not window:
            return False
        if window["scale"] != self.scale:
            raise ValueError(f"实际缩放为 {window['scale']}，要求 {self.scale}")
        size = [round(window[k] * self.scale) for k in ("width", "height")]
        candidates = [xid for xid, attrs in frames.items() if [attrs.width, attrs.height] == size]
        if "xid" in window:
            candidates = [wid for wid in candidates if wid == window["xid"]]
        if len(candidates) != 1:
            return False
        xid = candidates[0]
        attrs = frames[xid]
        if not attrs.redirect and normal and normal[-1] != xid:
            return False
        self.xid = xid
        self.size = size
        self.origin = [attrs.x, attrs.y]
        return True

    def capture_frame(self, *, target_ns=None, region_px=None):
        """在校验后的指定时点取像素。编码单独计时，不让 PNG 写盘延迟按下帧。"""
        left, top, width, height = 0, 0, *self.size
        if region_px is not None:
            left, top, width, height = region_px
            if (left < 0 or top < 0 or min(width, height) < 1 or left + width > self.size[0]
                    or top + height > self.size[1]):
                raise ValueError("取色区域超出活动窗口")
        self.request_ns = time.monotonic_ns()
        if target_ns is not None and not 0 <= self.request_ns - target_ns <= FRAME_NS:
            raise TimeoutError(f"错过采样时点，偏差 {(self.request_ns-target_ns)/1e6:.3f} 毫秒")
        raw = self.x.XGetImage(self.display, self.xid, left, top, width, height, c.c_ulong(-1), 2)
        if not raw:
            raise RuntimeError("未读到窗口画面")
        try:
            image = raw.contents
            if image.bpp != 32 or image.stride != width * 4:
                raise RuntimeError("不支持的 Xvfb 像素格式")
            size = image.stride * height
            pixels = bytearray(size)
            c.memmove((c.c_char * size).from_buffer(pixels), image.data, size)
        finally:
            self.x.XDestroyImage(raw)
        if not pixels or pixels.count(pixels[:4]) == width * height:
            raise RuntimeError("实窗画面为空白")
        return cairo.ImageSurface.create_for_data(pixels, cairo.FORMAT_RGB24, width, height)

    def move_to(self, obj, window):
        x, y = hit_point(obj, window)
        dx, dy = math.floor(x * self.scale), math.floor(y * self.scale)
        px, py = self.origin[0] + dx, self.origin[1] + dy
        if not (0 <= px < self.screen.width and 0 <= py < self.screen.height):
            # 有的 RTL 窗口只露出一个像素。只有合法命中点离屏才移动普通顶层。
            # 已在屏内但有遮挡时保留原状，仍按下方的指针回读判为失败。
            xid = self.xid
            frames = self.windows()
            frame = frames.get(xid)
            if (not frame or frame.redirect or list(frames)[-1] != xid
                    or not self.managed_toplevel(xid)
                    or self.origin != [frame.x, frame.y] or self.size != [frame.width, frame.height]
                    or frame.width > self.screen.width or frame.height > self.screen.height):
                raise RuntimeError("离屏目标不属于可移动的普通顶层")
            self.relocate(xid, frame, "target-offscreen")
            self.moves[-1]["targetFromPx"] = [px, py]
            if not self.sync(window) or self.xid != xid or self.origin != [0, 0]:
                raise RuntimeError("还原顶层后实际窗口不符")
            px, py = dx, dy
        if not self.input.XTestFakeMotionEvent(self.display, 0, px, py, 0):
            raise RuntimeError("无法移动指针")
        root, child, mask = c.c_ulong(), c.c_ulong(), c.c_uint()
        rx, ry, wx, wy = (c.c_int() for _ in range(4))
        ok = self.x.XQueryPointer(self.display, self.root, c.byref(root), c.byref(child),
                                  c.byref(rx), c.byref(ry), c.byref(wx), c.byref(wy), c.byref(mask))
        if not ok or child.value != self.xid or [rx.value, ry.value] != [px, py]:
            raise RuntimeError(f"命中点被遮挡或移出窗口，目标 {self.xid}，实际 {child.value}")
        return [px, py]

    def mouse(self, number, down):
        if not self.input.XTestFakeButtonEvent(self.display, number, down, 0):
            raise RuntimeError("无法发送鼠标事件")
        if number == 1:
            self.held = down
        self.x.XSync(self.display, False)

    def key_event(self, name, down):
        symbol = self.x.XStringToKeysym(name.encode())
        code = self.x.XKeysymToKeycode(self.display, symbol)
        if not symbol or not code or not self.input.XTestFakeKeyEvent(self.display, code, down, 0):
            raise ValueError(f"无法发送按键 {name}")
        self.x.XSync(self.display, False)

    def key(self, name):
        self.key_event(name, True)
        self.key_event(name, False)

    def pointer(self, step, state, *, before_press=None):
        action = step["action"]
        pos = self.move_to(state["objects"][step["target"]], state["window"])
        if action == "hover":
            return pos
        time.sleep(.035)
        if before_press is not None:
            before_press()
        if action == "press":
            self.mouse(1, True)
        elif action == "release-at":
            if not self.held:
                raise RuntimeError("没有已按住的按钮")
            self.mouse(1, False)
        elif action == "scroll":
            wheel = 5 if step["ticks"] > 0 else 4
            for _ in range(abs(step["ticks"])):
                self.mouse(wheel, True)
                self.mouse(wheel, False)
                time.sleep(.045)
        elif action in ("click", "double-click", "right-click", "ctrl-click"):
            button = 3 if action == "right-click" else 1
            if action == "ctrl-click":
                self.key_event("Control_L", True)
            try:
                for i in range(2 if action == "double-click" else 1):
                    if i:
                        time.sleep(.06)
                    self.mouse(button, True)
                    time.sleep(.04)
                    self.mouse(button, False)
            finally:
                if action == "ctrl-click":
                    self.key_event("Control_L", False)
        else:
            raise ValueError(f"未知指针操作 {action}")
        return pos
