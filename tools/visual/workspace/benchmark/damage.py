# SPDX-License-Identifier: GPL-3.0-or-later
"""独立 Xvfb 的根窗口更新流。使用原始矩形，不复制像素。"""
import ctypes as c
import select
import time

from ... import x11


class Rectangle(c.Structure):
    _fields_ = [("x", c.c_short), ("y", c.c_short), ("w", c.c_ushort), ("h", c.c_ushort)]


class Notify(c.Structure):
    # Xdamage.h 的 XDamageNotifyEvent，Xlib 用 unsigned long 表示 XID 与 Time。
    _fields_ = [("type", c.c_int), ("serial", c.c_ulong), ("sent", c.c_int),
                ("display", c.c_void_p), ("drawable", c.c_ulong), ("damage", c.c_ulong),
                ("level", c.c_int), ("more", c.c_int), ("timestamp", c.c_ulong),
                ("area", Rectangle), ("geometry", Rectangle)]


class Event(c.Union):
    _fields_ = [("notify", Notify), ("padding", c.c_long * 24)]


class Monitor:
    def __enter__(self):
        self.x, self.connection, _ = x11.connect()
        try:
            self.lib = c.CDLL("libXdamage.so.1")
            base, error, major, minor = (c.c_int() for _ in range(4))
            if not self.lib.XDamageQueryExtension(self.connection, c.byref(base), c.byref(error)):
                raise RuntimeError("独立显示没有 XDamage 扩展")
            if not self.lib.XDamageQueryVersion(self.connection, c.byref(major), c.byref(minor)):
                raise RuntimeError("无法读取 XDamage 版本")
            self.version = f"{major.value}.{minor.value}"
            self.code = base.value
            self.x.XDefaultRootWindow.restype = c.c_ulong
            self.lib.XDamageCreate.restype = c.c_ulong
            self.handle = self.lib.XDamageCreate(self.connection, self.x.XDefaultRootWindow(self.connection), 0)
            self.fd = self.x.XConnectionNumber(self.connection)
            self.begin()
            return self
        except BaseException:
            self.x.XCloseDisplay(self.connection)
            raise

    def __exit__(self, *_):
        self.x.XCloseDisplay(self.connection)

    def begin(self):
        # 忽略建立监听时发送的整屏通知及前一个阶段排队的事件。
        self.x.XSync(self.connection, True)
        self.events = []
        self.origin = time.monotonic_ns()

    def now(self):
        return time.monotonic_ns() - self.origin

    def drain(self):
        event = Event()
        while self.x.XPending(self.connection):
            self.x.XNextEvent(self.connection, c.byref(event))
            data = event.notify
            if data.type != self.code or data.damage != self.handle or data.sent:
                continue
            now = self.now()
            x, y, w, h = data.area.x, data.area.y, data.area.w, data.area.h
            if not w or not h:
                continue
            stamp = int(data.timestamp)
            # 服务端只有毫秒精度。合并同毫秒的矩形，保留数量、包围盒和本地首末接收时点。
            if self.events and self.events[-1]["serverMs"] == stamp:
                last = self.events[-1]
                last["lastNs"] = now
                last["rectangles"] += 1
                left, top, right, bottom = last["boundsPx"]
                last["boundsPx"] = [min(x, left), min(y, top), max(x + w, right), max(y + h, bottom)]
            else:
                self.events.append(dict(serverMs=stamp, firstNs=now, lastNs=now, rectangles=1,
                                        boundsPx=[x, y, x + w, y + h]))

    def until(self, target_ns):
        while True:
            self.drain()
            remaining = target_ns - self.now()
            if remaining <= 0:
                return
            select.select([self.fd], [], [], remaining / 1e9)
