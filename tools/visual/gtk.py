# SPDX-License-Identifier: GPL-3.0-or-later
"""在专用 Xvfb 中向真实 GTK 控件发送输入，只绘制本进程的窗口内容。"""
import ctypes as c
import json
import os
from pathlib import Path
import socket
import struct
import sys

import cairo
import gi

if os.environ.get("GDK_BACKEND") != "x11" or os.environ.get("GSETTINGS_BACKEND") != "keyfile":
    raise RuntimeError("请通过 tools/check-visual.sh 启动隔离环境")

WIDTH, HEIGHT = 256, 72
framework, destination, accent = sys.argv[1:]
search = os.environ.get("TB_VISUAL_SEARCH")
gtk4 = framework != "gtk3"
version = "4.0" if gtk4 else "3.0"
gi.require_version("Gtk", version)
gi.require_version("Gdk", version)
from gi.repository import Gdk, Gio, GLib, Gtk

if gtk4:
    from gi.repository import Graphene


def configure():
    ui = Gio.Settings.new("org.gnome.desktop.interface")
    dark = ui.get_string("color-scheme") == "prefer-dark"
    contrast = Gio.Settings.new("org.gnome.desktop.a11y.interface").get_boolean("high-contrast")
    settings = Gtk.Settings.get_default()
    if framework == "adw":
        gi.require_version("Adw", "1")
        from gi.repository import Adw
        Adw.init()
        manager = Adw.StyleManager.get_default()
        manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK if dark else Adw.ColorScheme.FORCE_LIGHT)
        expected = Gdk.RGBA()
        expected.parse(accent)
        actual = manager.get_accent_color_rgba().to_string()
        if expected.to_string() != actual:
            raise RuntimeError(f"libadwaita 强调色不符，实测 {actual}")
        result = dict(highContrast=manager.get_high_contrast(), dark=manager.get_dark(), accent=actual)
        if search:
            overlay = Gtk.CssProvider()
            overlay.set_property("prefers-color-scheme", Gtk.InterfaceColorScheme.DARK if dark
                                 else Gtk.InterfaceColorScheme.LIGHT)
            errors = []
            overlay.connect("parsing-error", lambda _, section, error: errors.append(error.message))
            overlay.load_from_path(search)
            if errors:
                raise RuntimeError(errors[0])
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), overlay,
                                                       Gtk.STYLE_PROVIDER_PRIORITY_USER)
    elif gtk4:
        scheme, policy = Gtk.InterfaceColorScheme, Gtk.InterfaceContrast
        settings.set_property("gtk-interface-color-scheme", scheme.DARK if dark else scheme.LIGHT)
        settings.set_property("gtk-interface-contrast", policy.MORE if contrast else policy.NO_PREFERENCE)
        result = dict(highContrast=settings.get_property("gtk-interface-contrast") == policy.MORE,
                      dark=settings.get_property("gtk-interface-color-scheme") == scheme.DARK)
    else:
        theme = os.environ["GTK_THEME"]
        settings.set_property("gtk-theme-name", theme)
        name = settings.get_property("gtk-theme-name")
        result = dict(highContrast=name.startswith("HighContrast"),
                      dark=name.endswith("-dark") or name == "HighContrastInverse", theme=name)
    settings.set_property("gtk-enable-animations", False)
    settings.set_property("gtk-font-name", ui.get_string("font-name"))
    return result


def connect():
    # 先验证已连接的本地 X 服务器进程，避免误用桌面的 DISPLAY。
    x11 = c.CDLL("libX11.so.6")
    x11.XOpenDisplay.restype = c.c_void_p
    display = c.c_void_p(x11.XOpenDisplay(None))
    if not display:
        raise RuntimeError("无法连接 Xvfb")
    with socket.fromfd(x11.XConnectionNumber(display), socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        pid, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != os.getuid() or Path(f"/proc/{pid}/exe").readlink().name != "Xvfb":
        raise RuntimeError("只允许连接本用户启动的 Xvfb")
    return x11, display, c.CDLL("libXtst.so.6")


def sample_controls():
    if search:
        return dict(search=Gtk.SearchEntry(margin_start=16, margin_end=16,
                                            width_chars=4, placeholder_text=""))
    slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
    slider.set_draw_value(False)
    slider.set_value(50)
    slider.set_size_request(224, -1)
    suggested = Gtk.Button(label="标为已读", width_request=112)
    if gtk4:
        suggested.add_css_class("suggested-action")
    else:
        suggested.get_style_context().add_class("suggested-action")
    return dict(button=Gtk.Button(label="重置", width_request=112), suggested=suggested,
                slider=slider, switch=Gtk.Switch(active=True))


def sample():
    win = Gtk.Window(decorated=False)
    column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    controls = sample_controls()
    if gtk4:
        win.set_child(column)
    else:
        win.add(column)
    add = Gtk.Box.append if gtk4 else Gtk.Box.add
    for widget in controls.values():
        row = Gtk.Box(width_request=WIDTH, height_request=HEIGHT, orientation=Gtk.Orientation.VERTICAL)
        widget.set_halign(Gtk.Align.FILL if search else Gtk.Align.CENTER)
        widget.set_valign(Gtk.Align.CENTER)
        widget.set_vexpand(True)
        add(row, widget)
        add(column, row)
    if not gtk4 and not search:
        # 与阅读清单示例相同，采用 GTK 4 的小数像素字体度量。
        options = cairo.FontOptions()
        options.set_hint_metrics(cairo.HINT_METRICS_OFF)
        for button in (controls["button"], controls["suggested"]):
            label = button.get_child()
            label.set_font_options(options)
            label.get_pango_context().set_round_glyph_positions(False)
    if not gtk4:
        win.show_all()
    win.present()
    return win, controls


def capture(win, index, key, scale):
    width, height = WIDTH * scale, HEIGHT * scale
    target = str(Path(destination) / f"{key}.png")
    if gtk4:
        snapshot = Gtk.Snapshot()
        snapshot.scale(scale, scale)
        Gtk.WidgetPaintable.new(win).snapshot(snapshot, win.get_width(), win.get_height())
        rect = Graphene.Rect().init(0, index * height, width, height)
        texture = win.get_renderer().render_texture(snapshot.to_node(), rect)
        if not texture.save_to_png(target):
            raise RuntimeError(f"未能保存 {key}")
    else:
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
        context = cairo.Context(image)
        context.scale(scale, scale)
        context.translate(0, -index * HEIGHT)
        win.draw(context)
        image.write_to_png(target)


def capture_states(win, controls, x11, display, xtest):
    loop = GLib.MainLoop()

    def settle():
        # 等待服务端已接收输入、GTK 处理事件并绘制下一帧。
        x11.XSync(display, False)
        win.get_display().sync()
        context = GLib.MainContext.default()
        while context.pending():
            context.iteration(False)
        clock = win.get_frame_clock()
        token = clock.connect("after-paint", lambda _: loop.quit())
        win.queue_draw()
        loop.run()
        clock.disconnect(token)

    settle()
    scale = win.get_scale_factor()
    surface = win.get_surface() if gtk4 else win.get_window()
    size = (surface.get_width(), surface.get_height())
    if size != (WIDTH, HEIGHT * len(controls)) or scale != int(os.environ["GDK_SCALE"]):
        raise RuntimeError(f"窗口尺寸异常 {size} 缩放 {scale}")
    surface.focus(Gdk.CURRENT_TIME)
    xtest.XTestFakeMotionEvent(display, 0, 1, 1, 0)
    win.set_focus(None)
    settle()
    for i, (key, widget) in enumerate(controls.items()):
        if widget.has_visible_focus() or widget.get_state_flags() & Gtk.StateFlags.PRELIGHT:
            raise RuntimeError(f"{key} 常态受到焦点或指针干扰")
        capture(win, i, key + "-normal", scale)
    if search:
        return

    pointer = win.get_display().get_default_seat().get_pointer()
    for i, (key, widget) in enumerate(controls.items()):
        xtest.XTestFakeMotionEvent(display, 0, WIDTH // 2 * scale, (i * HEIGHT + HEIGHT // 2) * scale, 0)
        settle()
        if not widget.get_state_flags() & Gtk.StateFlags.PRELIGHT:
            raise RuntimeError(f"{key} 未进入悬停状态")
        capture(win, i, key + "-hover", scale)
        xtest.XTestFakeButtonEvent(display, 1, True, 0)
        try:
            settle()
            # GTK 3 的滑块和开关不一定把内部节点的 ACTIVE 状态传给外层控件。
            if not surface.get_device_position(pointer)[-1] & Gdk.ModifierType.BUTTON1_MASK:
                raise RuntimeError(f"{key} 未按下鼠标左键")
            capture(win, i, key + "-pressed", scale)
        finally:
            xtest.XTestFakeButtonEvent(display, 1, False, 0)
            x11.XSync(display, False)
    xtest.XTestFakeMotionEvent(display, 0, 1, 1, 0)
    win.set_focus(None)
    settle()
    switch = controls["switch"]
    if switch.get_active() or controls["slider"].get_value() != 50:
        raise RuntimeError("开关点击失败或滑块值发生变化")
    capture(win, list(controls).index("switch"), "switch-off", scale)
    switch.set_active(True)

    tab = x11.XKeysymToKeycode(display, Gdk.KEY_Tab)
    for i, (key, widget) in enumerate(controls.items()):
        xtest.XTestFakeKeyEvent(display, tab, True, 0)
        xtest.XTestFakeKeyEvent(display, tab, False, 0)
        settle()
        if not widget.has_visible_focus():
            raise RuntimeError(f"Tab 未使 {key} 获得可见焦点")
        capture(win, i, key + "-focus", scale)
    for widget in controls.values():
        widget.set_sensitive(False)
    settle()
    for i, key in enumerate(controls):
        capture(win, i, key + "-disabled", scale)


def main():
    x11, display, xtest = connect()
    info = configure()
    win, controls = sample()
    try:
        capture_states(win, controls, x11, display, xtest)
    finally:
        win.destroy()
        x11.XCloseDisplay(display)
    print(json.dumps(info))


main()
