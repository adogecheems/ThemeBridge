# SPDX-License-Identifier: GPL-3.0-or-later
"""只在独立 Xvfb 量取未载入主题的原生侧栏。此处不读 ThemeBridge 布局值。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import warnings

from . import x11

VERSIONS = {"libadwaita": "1.10.0", "gtk": "4.24.2"}
SIZE = (240, 184)
ITEMS = (("General", "preferences-system-symbolic"), ("Network", "network-wired-symbolic"),
         ("About", "help-about-symbolic"))


def _tree(widget):
    if widget.get_mapped():
        yield widget
        child = widget.get_first_child()
        while child:
            yield from _tree(child)
            child = child.get_next_sibling()


def _bounds(widget, window):
    ok, rect = widget.compute_bounds(window)
    if not ok:
        raise RuntimeError("无法换算窗口内的实际位置")
    return [round(n) for n in (rect.get_x(), rect.get_y(), rect.get_width(), rect.get_height())]


def _collect(target):
    connection = x11.connect()
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk, Pango

    Adw.init()
    versions = {k: ".".join(str(f()) for f in (m.get_major_version, m.get_minor_version,
                                                m.get_micro_version))
                for k, m in (("libadwaita", Adw), ("gtk", Gtk))}
    if versions != VERSIONS:
        raise RuntimeError(f"请为其他版本重新量取参照，当前加载 {versions}")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        loaded, _ = Gtk.Label().get_style_context().lookup_color("tb_profile_loaded")
    if loaded:
        raise RuntimeError("原生参照不可加载受管主题")
    manager = Adw.StyleManager.get_default()
    manager.set_color_scheme(Adw.ColorScheme.FORCE_LIGHT)
    if manager.get_high_contrast() or manager.get_accent_color().value_nick != "blue":
        raise RuntimeError("请使用普通对比度与蓝色强调色")
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)

    def settle():
        context = GLib.MainContext.default()
        deadline = time.monotonic() + .15
        while time.monotonic() < deadline:
            while context.pending():
                context.iteration(False)
            time.sleep(.005)

    # 在同一进程中驱动自己的无装饰窗口，X11 帮助类仍会验证进程与显示归属。
    class Current:
        pid = os.getpid()

        @staticmethod
        def poll():
            return None

    window = Gtk.Window(decorated=False, default_width=SIZE[0], default_height=SIZE[1])
    sidebar = Adw.Sidebar.new()
    section = Adw.SidebarSection.new()
    plain = Gtk.ListBox(css_classes=["navigation-sidebar"])
    for title, icon in ITEMS:
        item = Adw.SidebarItem.new(title)
        item.set_icon_name(icon)
        section.append(item)
        box = Gtk.Box()
        box.append(Gtk.Image.new_from_icon_name(icon))
        box.append(Gtk.Label(label=title))
        plain.append(box)
    sidebar.append(section)
    sidebar.set_selected(0)
    plain.select_row(plain.get_row_at_index(0))
    window.set_child(sidebar)
    window.present()
    settle()
    capture = x11.Window(connection, Current(), 1)

    def key(symbol):
        code = capture.x.XKeysymToKeycode(capture.display, symbol)
        for pressed in (True, False):
            capture.input.XTestFakeKeyEvent(capture.display, code, pressed, 0)
        capture.x.XSync(capture.display, False)

    def record(name):
        settle()
        rows = [r for r in _tree(window) if isinstance(r, Gtk.ListBoxRow)]
        if len(rows) != len(ITEMS):
            raise RuntimeError("未找到全部可见行")
        result = []
        for index, row in enumerate(rows):
            image, = (w for w in _tree(row) if isinstance(w, Gtk.Image))
            label, = (w for w in _tree(row) if isinstance(w, Gtk.Label))
            if label.get_text() != ITEMS[index][0]:
                raise RuntimeError("行标题与输入顺序不符")
            flags = row.get_state_flags()
            _, offset = label.get_layout_offsets()
            baseline = offset + label.get_layout().get_baseline() / Pango.SCALE
            text_width, text_height = label.get_layout().get_pixel_size()
            result.append(dict(row=_bounds(row, window), image=_bounds(image, window),
                               label=_bounds(label, window), title=label.get_text(),
                               text=[text_width, text_height], baseline=baseline,
                               selected=row.is_selected(), focus=row.has_visible_focus(),
                               hover=bool(flags & Gtk.StateFlags.PRELIGHT),
                               active=bool(flags & Gtk.StateFlags.ACTIVE)))
        capture.capture(target / (name + ".png"), SIZE)
        return result

    frames = {}
    for name, action in (
        ("selected", lambda: capture.move(2, 2)),
        ("hover", lambda: capture.move(90, 26)),
        ("pressed", lambda: capture.button(True)),
        ("release", lambda: capture.button(False)),
        ("away", lambda: capture.move(2, 2)),
        ("down", lambda: key(0xff54)),
        ("up", lambda: key(0xff52)),
        ("pointer", lambda: capture.move(100, 26)),
        ("mouse-down", lambda: capture.button(True)),
        ("mouse-up", lambda: capture.button(False)),
        ("other", lambda: capture.click(100, 70)),
        ("back", lambda: capture.click(100, 26)),
    ):
        action()
        frames[name] = record(name)
    capture.move(2, 2)
    window.set_child(plain)
    frames["plain"] = record("plain")
    for gap in (8, 24):
        for index in range(len(ITEMS)):
            plain.get_row_at_index(index).get_child().set_spacing(gap)
        frames[f"host{gap}"] = record(f"host{gap}")
    font = Gtk.Settings.get_default().get_property("gtk-font-name")
    window.destroy()
    return dict(versions=versions, size=SIZE, input=ITEMS, font=font, frames=frames)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    target = args.output.resolve()
    if args.child:
        report = _collect(target)
        (target / "native.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        return
    target.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(dir=target) as home:
        env = dict(PATH=os.environ["PATH"], LANG="C.UTF-8", HOME=home, XDG_RUNTIME_DIR=home,
                   GSETTINGS_BACKEND="memory", GIO_USE_VFS="local", DBUS_SESSION_BUS_ADDRESS="disabled:",
                   GTK_A11Y="none", GDK_BACKEND="x11", GSK_RENDERER="cairo", GDK_DISABLE="gl,vulkan",
                   ADW_DEBUG_ACCENT_COLOR="blue", MESA_SHADER_CACHE_DISABLE="true")
        subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1024x768x24 -nolisten tcp",
                        sys.executable, "-B", "-m", "tools.visual.navigation_native", "--child",
                        str(target)], env=env, check=True)


if __name__ == "__main__":
    main()
