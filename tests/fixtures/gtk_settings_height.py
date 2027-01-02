# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离显示中测量 GTK 逻辑尺寸，预览与原生分别使用同一组输入。"""
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import gi

api, entrypoint = sys.argv[1:]
gi.require_version("Gtk", api + ".0")
from gi.repository import GLib, Gtk

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "engines/themebridge-gtk/navigation"))
from themebridge.catalog import load_catalog
from themebridge.navigation_runtime import compile_settings
from tools.visual.x11 import Window, connect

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


def measure():
    settings = Gtk.Settings.get_default()
    settings.set_property("gtk-font-name", "Adwaita Sans 11")
    window = Gtk.Window(decorated=False, default_width=480, default_height=380)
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
    spin = Gtk.SpinButton.new_with_range(1, 64, 1)
    spin.set_value(23)
    network = Gtk.Box()
    add(network, Gtk.Label(label="连接"))
    add(network, spin)
    add(form, network)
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

    def settle():
        loop = GLib.MainLoop()
        GLib.timeout_add(180, loop.quit)
        loop.run()

    for font, control, row in ((11, 34, 54), (16, 40, 60), (11, 34, 54)):
        settings.set_property("gtk-font-name", f"Adwaita Sans {font}")
        settle()
        actual = [w.get_size_request()[1] for w in (slider, field, button, scale, line)]
        assert actual == [control, row, control, 80, 80], (api, entrypoint, font, actual)
        print(api, entrypoint, font, os.environ["GDK_SCALE"], actual)
    if not gtk4:
        # 受管的 GTK 3 数值框只在接管时解除固定方向，应用后续指定的方向优先。
        for direction in (Gtk.TextDirection.RTL, Gtk.TextDirection.LTR):
            Gtk.Widget.set_default_direction(direction)
            settle()
            assert spin.get_direction() == direction and spin.get_value_as_int() == 23
        spin.set_direction(Gtk.TextDirection.LTR)
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
        settle()
        assert spin.get_direction() == Gtk.TextDirection.LTR and spin.get_value_as_int() == 23
        Gtk.Widget.set_default_direction(Gtk.TextDirection.LTR)
    slider.set_size_request(90, 82)
    settings.set_property("gtk-font-name", "Adwaita Sans 16")
    settle()
    assert slider.get_size_request()[:] == (90, 82)
    assert field.get_size_request()[1] == 60
    # 重新排版后，点击实窗按钮中心，检查原生命中和操作次数。
    events = []
    button.connect("clicked", lambda item: events.append(item))
    driver = Window(connect(), SimpleNamespace(pid=os.getpid(), poll=lambda: None), window.get_scale_factor())
    if gtk4:
        ok, region = button.compute_bounds(window)
        assert ok
        x, y = region.get_x() + region.get_width() / 2, region.get_y() + region.get_height() / 2
    else:
        x, y = button.translate_coordinates(window, button.get_allocated_width() // 2,
                                             button.get_allocated_height() // 2)
    driver.move(int(x), int(y))
    settle()
    driver.button(True)
    try:
        settle()
        assert button.get_state_flags() & Gtk.StateFlags.ACTIVE, (api, entrypoint, x, y, button.get_state_flags())
    finally:
        driver.button(False)
    settle()
    assert events == [button], (api, entrypoint, x, y, events)
    window.destroy()
    settings.set_property("gtk-font-name", "Adwaita Sans 11")
    settle()


measure()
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
