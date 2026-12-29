# SPDX-License-Identifier: GPL-3.0-or-later
"""GTK 3 原生容器、控件及页面共用操作。"""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
from gi.repository import Gdk, GdkX11, Gio, GLib, GObject, Gtk, Pango

V = Gtk.Orientation.VERTICAL
H = Gtk.Orientation.HORIZONTAL


def box(*children, orientation=H, style=None, **kwargs):
    widget = Gtk.Box(orientation=orientation, **kwargs)
    if style:
        widget.get_style_context().add_class(style)
    for child in children:
        widget.add(child)
    return widget


def column(*children, **kwargs):
    return box(*children, orientation=V, **kwargs)


def scroll(child, **kwargs):
    view = Gtk.ScrolledWindow(vexpand=True, hexpand=True, **kwargs)
    view.add(child)
    return view


def label(text="", **kwargs):
    return Gtk.Label(label=text, xalign=0, ellipsize=Pango.EllipsizeMode.END, **kwargs)


def descend(widget):
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield child
            yield from descend(child)


def icon_image(name, size=Gtk.IconSize.BUTTON):
    return Gtk.Image.new_from_icon_name(name, size)


def button(text, callback=None, *, icon=None, toggle=False, vertical=False):
    widget = Gtk.ToggleButton() if toggle else Gtk.Button()
    if text and icon:
        widget.add(box(icon_image(icon), Gtk.Label(label=text),
                       orientation=V if vertical else H, halign=Gtk.Align.CENTER))
    elif icon:
        widget.add(icon_image(icon))
    else:
        widget.set_label(text)
    if callback:
        widget.connect("clicked", lambda *_: callback())
    return widget


def key_handler(widget, callback):
    widget.connect("key-press-event", lambda _, event: bool(callback(event.keyval, event.state)))


def once(callback, *args):
    def run():
        callback(*args)
        return GLib.SOURCE_REMOVE
    GLib.idle_add(run)


class Page:
    def __init__(self, app):
        self.app = app
        self.data = app.data
        self.widgets = {}

    def add(self, name, widget):
        self.widgets[name] = widget
        return widget

    def btn(self, key, *args, **kwargs):
        return self.add(key, button(*args, **kwargs))

    def values(self):
        return {}

    def collect(self, window, records):
        pass

    def resize(self, narrow):
        pass
