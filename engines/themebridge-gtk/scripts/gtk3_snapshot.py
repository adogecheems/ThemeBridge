# SPDX-License-Identifier: GPL-3.0-or-later
"""使用 GTK 3 实际的设备缩放绘制离屏窗口。"""
import cairo
from gi.repository import Gdk


def snapshot_window(window):
    # OffscreenWindow.get_pixbuf() 在高分屏也可能返回逻辑尺寸，不能据此断言 2×。
    scale = window.get_scale_factor()
    width = window.get_allocated_width() * scale
    height = window.get_allocated_height() * scale
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    surface.set_device_scale(scale, scale)
    window.draw(cairo.Context(surface))
    return Gdk.pixbuf_get_from_surface(surface, 0, 0, width, height), scale
