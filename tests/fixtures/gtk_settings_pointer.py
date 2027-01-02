# SPDX-License-Identifier: GPL-3.0-or-later
"""仅在隔离 Xvfb 中复验键盘导航后点击、回焦与再次键盘操作。"""
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.visual.x11 import Window, connect


def until(predicate):
    limit = time.monotonic() + 3
    while not predicate():
        if time.monotonic() > limit:
            raise RuntimeError("没有观察到预期的控件或输入状态")
        GLib.MainContext.default().iteration(False)
        time.sleep(.003)


def main():
    connection = connect()
    window = Gtk.Window(decorated=False, default_width=400, default_height=140)
    page = Gtk.Box()
    nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["navigation-sidebar"])
    item = Gtk.ToggleButton()
    label = Gtk.Box()
    label.append(Gtk.Image.new_from_icon_name("folder-symbolic"))
    label.append(Gtk.Label(label="偏好"))
    item.set_child(label)
    nav.append(item)
    other = Gtk.Button(label="其他操作")
    page.append(nav)
    page.append(other)
    window.set_child(page)
    window.present()
    until(lambda: item.get_mapped() and item.get_width() > 0)
    window.get_display().sync()
    driver = Window(connection, SimpleNamespace(pid=os.getpid(), poll=lambda: None), 1)
    until(window.is_active)
    assert nav.has_css_class("tb-navigation-horizontal")
    clicked = []
    for button in (other, item):
        button.connect("clicked", lambda widget: clicked.append(widget))
    for button in (other, item):
        button.grab_focus()
        window.set_focus_visible(True)
        ok, bounds = button.compute_bounds(window)
        assert ok and button.has_visible_focus()
        driver.click(int(bounds.get_x() + bounds.get_width() / 2), int(bounds.get_y() + bounds.get_height() / 2))
        until(lambda: clicked)
        assert clicked == [button]
        clicked.clear()
        assert window.get_focus() == button
        assert window.get_focus_visible() == (button == other), button.get_label()
    driver.tab()
    # GTK 在 Tab 按下时移动焦点，在按键释放后才可能打开键盘提示。
    until(lambda: window.get_focus() == other and other.has_visible_focus())
    window.destroy()


if __name__ == "__main__":
    main()
