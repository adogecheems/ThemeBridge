# SPDX-License-Identifier: GPL-3.0-or-later
"""以同一棵控件树采集未加载主题的 libadwaita 和指定变体的参考窗口。"""
import os
from pathlib import Path
import sys
import warnings

import gi

gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gdk, Gio, Gtk

from themebridge.samples import reading


def main():
    Adw.init()
    ui = Gio.Settings.new("org.gnome.desktop.interface")
    dark = ui.get_string("color-scheme") == "prefer-dark"
    manager = Adw.StyleManager.get_default()
    manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK if dark else Adw.ColorScheme.FORCE_LIGHT)
    if manager.get_high_contrast() != Gio.Settings.new("org.gnome.desktop.a11y.interface").get_boolean("high-contrast"):
        raise RuntimeError("libadwaita 未使用指定的高对比度偏好")
    if manager.get_accent_color().value_nick != os.environ["ADW_DEBUG_ACCENT_COLOR"]:
        raise RuntimeError("libadwaita 未使用指定的强调色")
    if len(sys.argv) > 1:
        provider = Gtk.CssProvider()
        provider.set_property("prefers-color-scheme", Gtk.InterfaceColorScheme.DARK if dark
                              else Gtk.InterfaceColorScheme.LIGHT)
        errors = []
        provider.connect("parsing-error", lambda _, section, err: errors.append(err.message))
        provider.load_from_path(str(Path(sys.argv[1]) / "gtk-4.0/accent-widgets.css"))
        if errors:
            raise ValueError(errors[0])
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        loaded, _ = Gtk.Label().get_style_context().lookup_color("tb_profile_loaded")
    if loaded != (len(sys.argv) > 1):
        raise RuntimeError("libadwaita 参考窗口主题加载标记不符")
    app = Gtk.Application(flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.connect("activate", reading.show)
    return app.run([])


if __name__ == "__main__":
    sys.exit(main())
