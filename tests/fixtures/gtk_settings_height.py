# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离显示中测量 GTK 逻辑尺寸，预览与原生分别使用同一组输入。"""
import os
from pathlib import Path
import sys

import gi

api, entrypoint = sys.argv[1:]
gi.require_version("Gtk", api + ".0")
from gi.repository import GLib, Gtk

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "engines/themebridge-gtk/navigation"))
from themebridge.catalog import load_catalog
from themebridge.navigation_runtime import compile_settings

catalog = load_catalog(ROOT)
layout = compile_settings(catalog.profiles["standard"], catalog.tokens["accents"]["blue"], "light", False)
gtk4 = api == "4"


def add(parent, child):
    if not gtk4:
        parent.add(child)
    elif isinstance(parent, Gtk.Box):
        parent.append(child)
    else:
        parent.set_child(child)


def measure(font, control, row):
    Gtk.Settings.get_default().set_property("gtk-font-name", "Adwaita Sans " + font)
    window = Gtk.Window()
    page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    add(window, page)
    nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    if gtk4:
        nav.add_css_class("navigation-sidebar")
    else:
        nav.get_style_context().add_class("navigation-sidebar")
    action = Gtk.ToggleButton()
    contents = Gtk.Box()
    icon = (Gtk.Image.new_from_icon_name("folder-symbolic") if gtk4 else
            Gtk.Image.new_from_icon_name("folder-symbolic", Gtk.IconSize.BUTTON))
    add(contents, icon)
    add(contents, Gtk.Label(label="偏好"))
    add(action, contents)
    add(nav, action)
    add(page, nav)
    frame = Gtk.Frame()
    add(page, frame)
    form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    add(frame, form)
    for requested in (-1, 80):
        line = Gtk.Box(height_request=requested)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        scale.set_draw_value(False)
        scale.set_size_request(-1, requested)
        add(line, Gtk.Label(label="音量"))
        add(line, scale)
        add(form, line)
        if requested < 0:
            slider, field = scale, line
    bar = Gtk.ActionBar()
    button = Gtk.Button(label="关闭")
    bar.pack_end(button)
    add(page, bar)
    if entrypoint == "preview":
        import gtk_settings
        gtk_settings.apply(nav, layout)
    if not gtk4:
        window.show_all()
    window.present()
    # GIO 可在 GTK 初始化前加载原生模块，其首个空闲回调会补查已呈现的窗口。
    if gtk4:
        loop = GLib.MainLoop()
        GLib.idle_add(loop.quit)
        loop.run()
    actual = [w.get_size_request()[1] for w in (slider, field, button, scale, line)]
    assert actual == [control, row, control, 80, 80], (api, entrypoint, font, actual)
    print(api, entrypoint, font, os.environ["GDK_SCALE"], actual)
    window.destroy()


measure("16", 40, 60)
measure("11", 34, 54)
measure("16", 40, 60)
if entrypoint == "preview":
    import gtk_settings
    from gi.repository import Pango
    page = Gtk.Box()
    context = page.get_pango_context()
    context.set_font_description(Pango.FontDescription.from_string("Adwaita Sans 23px"))
    assert gtk_settings._form_layout(page, layout)["controlHeight"] == 43
    legacy = {key: val for key, val in layout.items() if key != "buttonPaddingY"}
    assert gtk_settings._form_layout(page, legacy) == legacy
    context.set_font_description(Pango.FontDescription.from_string("Adwaita Sans"))
    assert gtk_settings._form_layout(page, layout) == layout
    assert layout["controlHeight"] == 34
