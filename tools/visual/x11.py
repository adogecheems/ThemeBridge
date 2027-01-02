# SPDX-License-Identifier: GPL-3.0-or-later
"""只对独立的 Xvfb 显示发送测试输入。"""
import ctypes as c
import os
from pathlib import Path
import socket
import struct
import time

import cairo


def connect():
    # 先验证已连接的本地 X 服务器进程，避免误用桌面的 DISPLAY。
    x11 = c.CDLL("libX11.so.6")
    x11.XOpenDisplay.restype = c.c_void_p
    display = c.c_void_p(x11.XOpenDisplay(None))
    if not display:
        raise RuntimeError("无法连接 Xvfb")
    with socket.fromfd(x11.XConnectionNumber(display), socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        pid, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != os.getuid() or Path(f"/proc/{pid}/exe").readlink().name != "Xvfb":
        raise RuntimeError("只允许连接本用户启动的 Xvfb")
    return x11, display, c.CDLL("libXtst.so.6")


class _Attributes(c.Structure):
    # XWindowAttributes，查询窗口实际映射状态和物理尺寸。
    _fields_ = [
        ("x", c.c_int), ("y", c.c_int), ("width", c.c_int), ("height", c.c_int),
        ("border", c.c_int), ("depth", c.c_int), ("visual", c.c_void_p), ("root", c.c_ulong),
        ("flags", c.c_int * 4), ("planes", c.c_ulong), ("pixel", c.c_ulong),
        ("save_under", c.c_int), ("colormap", c.c_ulong), ("installed", c.c_int),
        ("map_state", c.c_int), ("masks", c.c_long * 3), ("redirect", c.c_int), ("screen", c.c_void_p),
    ]


class _Image(c.Structure):
    # XImage 起始字段，数据由 XDestroyImage 释放。
    _fields_ = [("header", c.c_int * 4), ("data", c.c_void_p), ("order", c.c_int),
                ("format_fields", c.c_int * 4), ("stride", c.c_int), ("bpp", c.c_int)]


class Window:
    """仅采集本次启动的预览进程，保留物理像素和窗口最小尺寸。"""

    def __init__(self, connection, process, scale):
        self.x, self.display, self.input = connection
        self.process = process
        self.scale = scale
        self.previous = None
        self.x.XDefaultRootWindow.restype = c.c_ulong
        self.root = self.x.XDefaultRootWindow(self.display)
        self.xid = self.wait(self.find, timeout=75)
        self.x.XSetInputFocus(self.display, self.xid, 1, 0)
        self.move(2, 2)
        self.x.XGetImage.restype = c.POINTER(_Image)

    def minimum(self):
        # Qt Quick 在首次布局后才更新 WM_NORMAL_HINTS。
        hints = self.property(self.xid, b"WM_NORMAL_HINTS")
        if len(hints) >= 7 and hints[0] & 16:
            return [v / self.scale for v in hints[5:7]]

    def wait(self, callback, *, timeout=25):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"预览进程提前退出，退出码 {self.process.returncode}")
            result = callback()
            if result is not None:
                return result
            time.sleep(.05)
        raise RuntimeError(f"预览窗口超时，阶段 {callback.__name__}")

    def property(self, xid, name):
        kind, size, after = c.c_ulong(), c.c_ulong(), c.c_ulong()
        fmt, data = c.c_int(), c.POINTER(c.c_ulong)()
        atom = self.x.XInternAtom(self.display, name, False)
        self.x.XGetWindowProperty(self.display, xid, atom, 0, 18, False, 0, c.byref(kind),
                                  c.byref(fmt), c.byref(size), c.byref(after), c.byref(data))
        try:
            return data[:size.value] if fmt.value == 32 else []
        finally:
            if data:
                self.x.XFree(data)

    def attributes(self, xid):
        attrs = _Attributes()
        self.x.XGetWindowAttributes(self.display, xid, c.byref(attrs))
        return attrs

    def find(self):
        children, count = c.POINTER(c.c_ulong)(), c.c_uint()
        root, parent = c.c_ulong(), c.c_ulong()
        self.x.XQueryTree(self.display, self.root, c.byref(root), c.byref(parent),
                          c.byref(children), c.byref(count))
        try:
            for xid in children[:count.value]:
                attrs = self.attributes(xid)
                if (attrs.map_state == 2 and attrs.width > 100
                        and self.property(xid, b"_NET_WM_PID") == [self.process.pid]):
                    return xid
        finally:
            if children:
                self.x.XFree(children)

    def move(self, x, y):
        self.input.XTestFakeMotionEvent(self.display, 0, x * self.scale, y * self.scale, 0)
        self.x.XSync(self.display, False)

    def button(self, pressed):
        self.input.XTestFakeButtonEvent(self.display, 1, pressed, 0)
        self.x.XSync(self.display, False)

    def click(self, x, y):
        self.move(x, y)
        self.button(True)
        time.sleep(.05)
        self.button(False)
        time.sleep(.05)
        self.move(2, 2)

    def tab(self, *, backward=False):
        code = self.x.XKeysymToKeycode(self.display, 0xff09)
        if backward:
            shift = self.x.XKeysymToKeycode(self.display, 0xffe1)
            self.input.XTestFakeKeyEvent(self.display, shift, True, 0)
        for pressed in (True, False):
            self.input.XTestFakeKeyEvent(self.display, code, pressed, 0)
        if backward:
            self.input.XTestFakeKeyEvent(self.display, shift, False, 0)
        self.x.XSync(self.display, False)

    def resize(self, width, height):
        self.x.XResizeWindow(self.display, self.xid, width * self.scale, height * self.scale)
        self.x.XSync(self.display, False)

    def capture(self, path, size, *, changed_at=None, ready=None):
        width, height = (v * self.scale for v in size)
        previous = rejected = None

        def stable():
            nonlocal previous, rejected
            attrs = self.attributes(self.xid)
            if (attrs.width, attrs.height) != (width, height):
                previous = None
                return
            frame = self.x.XGetImage(self.display, self.xid, 0, 0, width, height, c.c_ulong(-1), 2)
            if not frame:
                raise RuntimeError("无法读取预览窗口")
            try:
                image = frame.contents
                if image.bpp != 32 or image.stride != width * 4:
                    raise RuntimeError("Xvfb 画布格式不符")
                pixels = c.string_at(image.data, image.stride * height)
                rejected = pixels
            finally:
                self.x.XDestroyImage(frame)
            # 选区或按钮尚未响应输入时，不能把上一状态的稳定帧记作本次结果。
            if changed_at is not None:
                x, y = changed_at
                offset = (y * width + x) * self.scale * 4
                if pixels[offset:offset + 3] == self.previous[offset:offset + 3]:
                    previous = None
                    return
            if ready:
                def at(x, y):
                    offset = (y * width + x) * self.scale * 4
                    return pixels[offset:offset + 3]
                if not ready(at):
                    previous = None
                    return
            if pixels == previous and pixels != pixels[:4] * (width * height):
                return pixels
            previous = pixels

        # 先给客户端一次事件循环的时间，再比较连续两帧。
        time.sleep(.10)
        try:
            self.previous = bytearray(self.wait(stable))
        except RuntimeError as error:
            # 单独保留尚未就绪的最后一帧，不让复核程序把它计作目标状态。
            if rejected is not None:
                data = bytearray(rejected)
                surface = cairo.ImageSurface.create_for_data(data, cairo.FORMAT_RGB24, width, height)
                surface.write_to_png(str(Path(path).with_suffix(".rejected.png")))
            raise RuntimeError(f"{path.name} {error}") from error
        surface = cairo.ImageSurface.create_for_data(self.previous, cairo.FORMAT_RGB24, width, height)
        surface.write_to_png(str(path))
        return surface
