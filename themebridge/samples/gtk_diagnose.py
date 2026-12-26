# SPDX-License-Identifier: GPL-3.0-or-later
"""在独立进程中对照 GTK 按主题名加载的样式和已部署的样式表。"""
from pathlib import Path
import sys

import gi

version, name, path = sys.argv[1:]
gi.require_version("Gtk", version + ".0")
gi.require_version("Gdk", version + ".0")
from gi.repository import Gdk, GLib, Gtk


def named(theme):
    if version == "3":
        return Gtk.CssProvider.get_named(theme, None).to_string()
    provider = Gtk.CssProvider()
    provider.load_named(theme, None)
    return provider.to_string()


def check():
    if not Gdk.Display.get_default():
        return "no-display"
    sheet = Path(path)
    actual = named(name)
    if not sheet.is_file():
        return "adwaita" if actual == named("Adwaita") else "missing"
    errors = []
    expected = Gtk.CssProvider()
    expected.connect("parsing-error", lambda *_: errors.append(True))
    try:
        expected.load_from_path(str(sheet))
    except GLib.Error:
        return "invalid"
    rules = expected.to_string()
    if errors or not rules.strip():
        return "invalid"
    if actual == rules:
        return "ok"
    return "mismatch"


print(check())
