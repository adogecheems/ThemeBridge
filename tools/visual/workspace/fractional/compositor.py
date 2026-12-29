# SPDX-License-Identifier: GPL-3.0-or-later
"""仅在无宿主显示、无物理输入设备的新命名空间内创建独立的 Mutter 51。"""
import ctypes as c
import os
from pathlib import Path
import sys
import time

import cairo
import gi

gi.require_version("Meta", "51")
from gi.repository import Meta, Clutter, Cogl, Gio, GLib

from .review import OUTPUT, validate_environment, require


CONFIG = ("org.gnome.Mutter.DisplayConfig", "/org/gnome/Mutter/DisplayConfig", "org.gnome.Mutter.DisplayConfig")
SOCKET = "wayland-themebridge"


def bounds(rect):
    return [rect.x, rect.y, rect.width, rect.height]


def write_frame(texture, path):
    """GI 不能返回 get_data 的输出数组。用公开的 Cogl 读回接口和原始 BGRA 行距。"""
    require(sys.byteorder == "little" and texture.is_get_data_supported(), "缺少小端 Cogl 纹理读回")
    width, height = texture.get_width(), texture.get_height()
    require([width, height] == OUTPUT, "合成图尺寸与物理输出不符")
    data = (c.c_ubyte * (width * 4 * height))()
    capsule = c.pythonapi.PyCapsule_GetPointer
    capsule.argtypes = [c.py_object, c.c_char_p]
    capsule.restype = c.c_void_p
    pointer = capsule(texture.__gpointer__, None)
    read = c.CDLL("libmutter-cogl-51.so.0").cogl_texture_get_data
    read.argtypes = [c.c_void_p, c.c_int, c.c_uint, c.c_void_p]
    read.restype = c.c_int
    require(pointer and read(pointer, int(Cogl.PixelFormat.BGRA_8888_PRE), width * 4, data) == len(data),
            "没有取得完整合成图")
    cairo.ImageSurface.create_for_data(data, cairo.FORMAT_ARGB32, width, height).write_to_png(str(path))


class Desktop:
    def __init__(self):
        validate_environment(os.environ, os.uname().nodename)
        self.context = Meta.create_context("ThemeBridge Wayland")
        width, height = OUTPUT
        args = ["tb-scale", "--wayland", "--no-x11", "--headless", "--wayland-display=" + SOCKET,
                "--virtual-monitor", f"{width}x{height}@60"]
        parsed, rest = self.context.configure(args)
        require(parsed and rest == ["tb-scale"], "隔离显示参数未生效")
        self.context.set_plugin_name("libdefault")
        require(self.context.setup() and self.context.start(), "未启动独立 Wayland 显示")
        self.context.notify_ready()
        self.display = self.context.get_display()
        self.stage = self.context.get_backend().get_stage()
        seat = self.stage.get_context().get_backend().get_default_seat()
        self.mouse = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE)
        self.keyboard = seat.create_virtual_device(Clutter.InputDeviceType.KEYBOARD_DEVICE)
        self.touch = seat.create_virtual_device(Clutter.InputDeviceType.TOUCHSCREEN_DEVICE)
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.failure = None

    def configure(self, scale):
        # 配置总线仅指向这一个独立桌面，写入前再次校验服务所属 PID。
        owner = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                                   "GetConnectionUnixProcessID", GLib.Variant("(s)", (CONFIG[0],)),
                                   None, 0, 4000, None).unpack()[0]
        require(owner == os.getpid(), "不能设置其他桌面的显示")
        serial, monitors, _, props = yield from self.call("GetCurrentState")
        require(len(monitors) == 1 and props["layout-mode"] == 1, "需要一个逻辑坐标虚拟显示")
        spec, modes, _ = monitors[0]
        require(spec[0] == "Meta-0" and spec[2] == "MetaVirtualMonitor", "拒绝使用实际物理显示")
        mode, = (row for row in modes if list(row[1:3]) == OUTPUT and row[-1].get("is-current"))
        require(scale in mode[5], "输出未提供指定倍率")
        # 值 1 只修改此客体当前运行状态，不写入持久配置。
        args = GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})",
                            (serial, 1, [(0, 0, scale, 0, True, [(spec[0], mode[0], {})])], {}))
        yield from self.call("ApplyMonitorsConfig", args)
        _, _, logical, _ = yield from self.call("GetCurrentState")
        self.scale = self.display.get_monitor_scale(0)
        self.rect = self.display.get_monitor_geometry(0)
        require(len(logical) == self.display.get_n_monitors() == 1 and logical[0][2] == self.scale == scale,
                "合成器未应用目标输出倍率")
        require([round(v * scale) for v in bounds(self.rect)[2:]] == OUTPUT, "逻辑桌面与输出不匹配")
        require((Path(os.environ["XDG_RUNTIME_DIR"]) / SOCKET).is_socket(), "未找到私有 Wayland 套接字")
        return dict(output=OUTPUT, monitor=spec[0], mode=mode[0], logical=bounds(self.rect),
                    scale=self.scale, api=51, compositor=os.getpid(), owner=owner)

    def call(self, method, args=None):
        result = []
        self.bus.call(*CONFIG, method, args, None, 0, 5000, None, lambda bus, reply: result.append(reply))
        limit = time.monotonic() + 8
        while not result:
            require(time.monotonic() < limit, "等待虚拟显示配置超时")
            yield 25
        return self.bus.call_finish(result[0]).unpack()

    def window(self, pid):
        win = self.display.get_focus_window()
        if not win or win.get_pid() != pid:
            return
        require(win.get_client_type() == Meta.WindowClientType.WAYLAND, "窗口由 XWayland 提供")
        return dict(pid=win.get_pid(), title=win.get_title(), client="wayland",
                    buffer=bounds(win.get_buffer_rect()), frame=bounds(win.get_frame_rect()),
                    content=bounds(win.get_client_content_rect()))

    def capture(self, path):
        content = self.stage.paint_to_content(self.rect, self.scale, None, Clutter.PaintFlag.NO_CURSORS)
        write_frame(content.get_texture(), path)

    def move(self, point):
        self.mouse.notify_absolute_motion(GLib.get_monotonic_time(), *point)

    def click(self):
        self.mouse.notify_button(GLib.get_monotonic_time(), 1, Clutter.ButtonState.PRESSED)
        yield 125
        self.mouse.notify_button(GLib.get_monotonic_time(), 1, Clutter.ButtonState.RELEASED)

    def tab(self):
        # Linux evdev KEY_TAB。
        self.keyboard.notify_key(GLib.get_monotonic_time(), 15, Clutter.KeyState.PRESSED)
        yield 70
        self.keyboard.notify_key(GLib.get_monotonic_time(), 15, Clutter.KeyState.RELEASED)

    def tap(self, point):
        self.touch.notify_touch_down(GLib.get_monotonic_time(), 0, *point)
        yield 125
        self.touch.notify_touch_up(GLib.get_monotonic_time(), 0)

    def run(self, procedure):
        def advance():
            try:
                delay = next(procedure)
            except StopIteration:
                pass
            except Exception as error:
                self.failure = error
            else:
                GLib.timeout_add(delay, advance)
                return False
            # 释放虚拟设备，再销毁其所属的座席和显示。
            self.mouse = self.keyboard = self.touch = None
            GLib.timeout_add(300, self.context.terminate)
            return False

        GLib.timeout_add(150, advance)
        try:
            self.context.run_main_loop()
        finally:
            # PyGObject 也保留舞台等借用对象的引用。先让它们随座席一起释放。
            self.stage = self.display = None
            self.context = None
        if self.failure:
            raise self.failure
