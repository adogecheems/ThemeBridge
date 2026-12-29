# SPDX-License-Identifier: GPL-3.0-or-later
"""只组合原生控件。普通 GTK 进程不导入 libadwaita。"""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GdkX11", "4.0")
from gi.repository import Gdk, GdkX11, Gio, GLib, GObject, Gtk, Pango

V = Gtk.Orientation.VERTICAL
H = Gtk.Orientation.HORIZONTAL


def box(*children, orientation=H, style=None, **kwargs):
    widget = Gtk.Box(orientation=orientation, **kwargs)
    if style:
        widget.add_css_class(style)
    for child in children:
        widget.append(child)
    return widget


def column(*children, **kwargs):
    return box(*children, orientation=V, **kwargs)


def scroll(child, **kwargs):
    return Gtk.ScrolledWindow(child=child, vexpand=True, hexpand=True, **kwargs)


def label(text="", **kwargs):
    return Gtk.Label(label=text, xalign=0, ellipsize=Pango.EllipsizeMode.END, **kwargs)


def children(widget):
    first = widget.get_first_child()
    while first:
        yield first
        first = first.get_next_sibling()


def descend(widget):
    for child in children(widget):
        yield child
        yield from descend(child)


def button(text, callback=None, *, icon=None, toggle=False, vertical=False):
    widget = Gtk.ToggleButton() if toggle else Gtk.Button()
    if text and icon:
        widget.set_child(box(Gtk.Image(icon_name=icon), Gtk.Label(label=text),
                             orientation=V if vertical else H, halign=Gtk.Align.CENTER))
    elif icon:
        widget.set_icon_name(icon)
    else:
        widget.set_label(text)
    if callback:
        widget.connect("clicked", lambda *_: callback())
    return widget


def key_handler(widget, callback):
    controller = Gtk.EventControllerKey()
    controller.connect("key-pressed", lambda _, key, code, state: bool(callback(key, state)))
    widget.add_controller(controller)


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

    def resize(self, narrow):
        pass
