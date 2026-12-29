# SPDX-License-Identifier: GPL-3.0-or-later
"""加载临时 CSS，关闭文件后在窗口中核实颜色。"""
import sys

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

window = Gtk.Window()
provider = Gtk.CssProvider()
provider.load_from_path(sys.argv[1])
Gtk.StyleContext.add_provider_for_display(window.get_display(), provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
window.present()
found, color = window.get_style_context().lookup_color("fixture_color")
assert found and color.to_string() == "rgb(1,2,3)"
print("ready", flush=True)
sys.stdin.readline()
window.destroy()
