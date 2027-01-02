# SPDX-License-Identifier: GPL-3.0-or-later
"""真实点击区分无整行操作的表单、子按钮、行激活及普通列表。"""
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk
sys.path.insert(0, str(Path(__file__).resolve().parent))
from gtk_settings_pointer import Window, connect, until


def add_row(parent):
    content = Gtk.Box()
    content.append(Gtk.Label(label="名称", hexpand=True))
    action = Gtk.Button(label="选择")
    content.append(action)
    parent.append(content)
    return content.get_parent(), action


def main():
    window = Gtk.Window(decorated=False, default_width=450)
    body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.set_child(body)
    side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    side.add_css_class("navigation-sidebar")
    item = Gtk.ToggleButton()
    label = Gtk.Box()
    label.append(Gtk.Image.new_from_icon_name("folder-symbolic"))
    label.append(Gtk.Label(label="选项"))
    item.set_child(label)
    side.append(item)
    body.append(side)
    group = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
    group.add_css_class("boxed-list")
    row, button = add_row(group)
    named, _ = add_row(group)
    body.append(group)
    selectable = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
    selectable.add_css_class("boxed-list")
    select_row, _ = add_row(selectable)
    body.append(selectable)
    outside = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
    plain, _ = add_row(outside)
    body.append(outside)
    body.append(Gtk.ActionBar())
    if sys.argv[1] == "preview":
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engines/themebridge-gtk/navigation"))
        import gtk_settings
        from themebridge.catalog import load_catalog
        from themebridge.navigation_runtime import compile_settings
        catalog = load_catalog(Path(__file__).resolve().parents[2])
        settings = compile_settings(catalog.profiles["soft"], catalog.tokens["accents"]["blue"], "light", False)
        gtk_settings.apply(side, settings)
    window.present()
    until(lambda: row.get_mapped() and row.get_width() > 1)
    driver = Window(connect(), SimpleNamespace(pid=os.getpid(), poll=lambda: None), 1)

    def click(widget, left=False):
        ok, rect = widget.compute_bounds(window)
        assert ok
        driver.click(int(rect.get_x() + rect.get_width() * (.20 if left else .50)),
                     int(rect.get_y() + rect.get_height() / 2))

    passive = "tb-settings-passive"
    assert row.has_css_class(passive) and not plain.has_css_class(passive)
    events = []
    button.connect("clicked", lambda _: events.append("button"))
    click(button)
    until(lambda: events == ["button"])
    assert row.has_css_class(passive)
    click(item)
    until(item.get_active)
    named.set_action_name("win.open")
    assert not named.has_css_class(passive)
    click(select_row, True)
    until(lambda: selectable.get_selected_row() == select_row)
    assert not select_row.has_css_class(passive)
    group.connect("row-activated", lambda _, child: events.append(child))
    click(row, True)
    until(lambda: events == ["button", row])
    assert not row.has_css_class(passive)
    window.destroy()


main()
