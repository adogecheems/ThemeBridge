# SPDX-License-Identifier: GPL-3.0-or-later
"""在同一窗口干预标签的宿主字重，复核受管导航与普通标签。"""
from pathlib import Path
import sys

import gi

api, entry = sys.argv[1:]
gi.require_version("Gtk", api + ".0")
gi.require_version("Gdk", api + ".0")
from gi.repository import Gdk, GLib, Gtk, Pango

root = Path(__file__).resolve().parents[2]
gtk4 = api == "4"


def add(parent, child):
    if not gtk4:
        parent.add(child)
    elif isinstance(parent, Gtk.Box):
        parent.append(child)
    else:
        parent.set_child(child)


def font(label):
    return label.get_layout().get_context().get_font_description().get_weight()


def settled():
    loop = GLib.MainLoop()
    GLib.timeout_add(120, loop.quit)
    loop.run()


def test_weight():
    window = Gtk.Window(decorated=False, default_width=320)
    page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    item, contents = Gtk.ToggleButton(), Gtk.Box()
    managed, control = Gtk.Label(label="常规"), Gtk.Label(label="常规")
    if gtk4:
        nav.add_css_class("navigation-sidebar")
        image = Gtk.Image.new_from_icon_name("folder-symbolic")
    else:
        nav.get_style_context().add_class("navigation-sidebar")
        image = Gtk.Image.new_from_icon_name("folder-symbolic", Gtk.IconSize.BUTTON)
    add(window, page)
    add(page, nav)
    add(nav, item)
    add(item, contents)
    add(contents, image)
    add(contents, managed)
    add(page, control)
    if entry == "preview":
        sys.path.insert(0, str(root))
        sys.path.insert(0, str(root / "engines/themebridge-gtk/navigation"))
        import gtk_navigation
        from themebridge.catalog import load_catalog
        from themebridge.navigation_runtime import compile_navigation, compile_settings
        catalog = load_catalog(root)
        args = catalog.profiles["soft"], catalog.tokens["accents"]["blue"], "light", True
        assert gtk_navigation.attach(nav, compile_navigation(*args), compile_settings(*args))
    provider = Gtk.CssProvider()
    if gtk4:
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    else:
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        window.show_all()
    window.present()
    readings = []
    for value in ("normal", "bold", "normal"):
        css = "label { font-weight: " + value + "; }"
        if gtk4 and hasattr(provider, "load_from_string"):
            provider.load_from_string(css)
        else:
            provider.load_from_data(css.encode())
        settled()
        assert managed.get_mapped() and control.get_mapped()
        layout = managed.get_layout()
        readings.append((int(font(control)), int(font(managed)), layout.get_baseline(), layout.get_size()))
    print(api, entry, readings)
    assert [r[0] for r in readings] == [Pango.Weight.NORMAL, Pango.Weight.BOLD, Pango.Weight.NORMAL], readings
    assert [r[1] for r in readings] == [Pango.Weight.BOLD] * 3, readings
    assert all(r[2:] == readings[0][2:] for r in readings), readings
    window.destroy()


test_weight()
