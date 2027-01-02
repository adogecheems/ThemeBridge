# SPDX-License-Identifier: GPL-3.0-or-later
"""仅在隔离 Xvfb 中复验键盘导航后点击、回焦与再次键盘操作。"""
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import gi

gtk4 = sys.argv[1:] != ["gtk3"]
gi.require_version("Gtk", "4.0" if gtk4 else "3.0")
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
    nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    item = Gtk.ToggleButton()
    label = Gtk.Box()
    other = Gtk.Button(label="其他操作")
    if gtk4:
        nav.add_css_class("navigation-sidebar")
        label.append(Gtk.Image.new_from_icon_name("folder-symbolic"))
        label.append(Gtk.Label(label="偏好"))
        item.set_child(label)
        nav.append(item)
        page.append(nav)
        page.append(other)
        window.set_child(page)
    else:
        nav.get_style_context().add_class("navigation-sidebar")
        label.add(Gtk.Image.new_from_icon_name("folder-symbolic", Gtk.IconSize.BUTTON))
        label.add(Gtk.Label(label="偏好"))
        item.add(label)
        nav.add(item)
        page.add(nav)
        page.add(other)
        window.add(page)
        window.show_all()
    window.present()
    until(lambda: item.get_mapped() and (item.get_width() if gtk4 else item.get_allocated_width()) > 1)
    window.get_display().sync()
    driver = Window(connection, SimpleNamespace(pid=os.getpid(), poll=lambda: None), 1)
    until(window.is_active)
    managed = "tb-navigation-horizontal"
    assert nav.has_css_class(managed) if gtk4 else nav.get_style_context().has_class(managed)
    clicked = []
    for button in (other, item):
        button.connect("clicked", lambda widget: clicked.append(widget))
    for button in (other, item):
        button.grab_focus()
        window.set_focus_visible(True)
        assert button.has_visible_focus()
        if gtk4:
            ok, bounds = button.compute_bounds(window)
            assert ok
            x, y = bounds.get_x() + bounds.get_width() / 2, bounds.get_y() + bounds.get_height() / 2
        else:
            x, y = button.translate_coordinates(window, button.get_allocated_width() // 2,
                                                button.get_allocated_height() // 2)
        driver.click(int(x), int(y))
        until(lambda: clicked)
        assert clicked == [button], (button.get_label(), x, y, clicked)
        clicked.clear()
        assert window.get_focus() == button
        assert window.get_focus_visible() == (button == other), button.get_label()
    driver.tab()
    # GTK 在 Tab 按下时移动焦点，在按键释放后才可能打开键盘提示。
    until(lambda: window.get_focus() == other and other.has_visible_focus())
    window.destroy()


if __name__ == "__main__":
    main()
