# SPDX-License-Identifier: GPL-3.0-or-later
"""在专用 Xvfb 中向真实 GTK 控件发送输入，只绘制本进程的窗口内容。"""
import json
import os
from pathlib import Path
import sys
from time import monotonic

import cairo
import gi

from x11 import connect

if os.environ.get("GDK_BACKEND") != "x11" or os.environ.get("GSETTINGS_BACKEND") != "keyfile":
    raise RuntimeError("请通过 tools/check-visual.sh 启动隔离环境")

layers = int(os.environ.get("TB_VISUAL_LAYERS", 0))
WIDTH, HEIGHT = (layers, 320) if layers else (256, 72)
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
    if framework in ("adw", "libadwaita"):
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
        result["adwaita"] = f"{Adw.get_major_version()}.{Adw.get_minor_version()}.{Adw.get_micro_version()}"
        if framework == "adw" and "TB_VISUAL_WINDOW_TINT" in os.environ:
            # 仅替换原生对照的窗口底色，所有半透明控件依旧由 libadwaita 绘制。
            percent = int(os.environ["TB_VISUAL_WINDOW_TINT"])
            canvas = Gtk.CssProvider()
            canvas.load_from_string("window.background { background-color: color-mix(in srgb, "
                                    f"var(--accent-bg-color) {percent}%, var(--window-bg-color)); }}")
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), canvas,
                                                       Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            result["windowTint"] = percent
        if framework == "libadwaita":
            path = Path(os.environ["TB_VISUAL_OVERLAY"])
            if not path.stat().st_size:
                raise ValueError("主题叠加入口为空")
            overlay = Gtk.CssProvider()
            overlay.set_property("prefers-color-scheme", Gtk.InterfaceColorScheme.DARK if dark
                                 else Gtk.InterfaceColorScheme.LIGHT)
            errors = []
            overlay.connect("parsing-error", lambda _, section, error: errors.append(error.message))
            overlay.set_property("prefers-contrast", Gtk.InterfaceContrast.MORE if contrast
                                 else Gtk.InterfaceContrast.NO_PREFERENCE)
            overlay.load_from_path(str(path))
            if errors:
                raise RuntimeError(errors[0])
            if not os.environ.get("TB_VISUAL_DEPLOYED"):
                Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), overlay,
                                                           Gtk.STYLE_PROVIDER_PRIORITY_USER)
            result["overlay"] = path.parents[1].name
            result["overlayRules"] = len(overlay.to_string())
        # 某些模板与原生完全同图，仍须确认 GTK 实际使用了已加载样式。
        found, color = Gtk.Label().get_style_context().lookup_color("tb_profile_loaded")
        result["profileLoaded"] = found
        if found != (framework == "libadwaita") or (found and color.to_string() != "rgb(1,2,3)"):
            raise RuntimeError(f"{framework} 主题导入标记异常，实测 {color.to_string() if found else '未找到'}")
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
    animate = bool(os.environ.get("TB_VISUAL_TRANSITIONS")) and ui.get_boolean("enable-animations")
    settings.set_property("gtk-enable-animations", animate)
    settings.set_property("gtk-cursor-blink", False)
    settings.set_property("gtk-font-name", ui.get_string("font-name"))
    return result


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


def detail_controls():
    def styled(widget, name):
        if gtk4:
            widget.add_css_class(name)
        else:
            widget.get_style_context().add_class(name)
        return widget

    add = Gtk.Box.append if gtk4 else Gtk.Box.add
    toolbar = styled(Gtk.Box(height_request=38), "primary-toolbar")
    add(toolbar, Gtk.Label(label="工具栏", hexpand=True))
    linked = styled(Gtk.Box(halign=Gtk.Align.CENTER), "linked")
    for text in ("上一个", "下一个"):
        add(linked, Gtk.Button(label=text))

    def listing(name):
        widget = styled(Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE), name)
        label = Gtk.Label(label="收藏", xalign=0, margin_start=14)
        (widget.append if gtk4 else widget.add)(label)
        widget.select_row(widget.get_row_at_index(0))
        return widget

    if framework in ("adw", "libadwaita"):
        from gi.repository import Adw
        header = Adw.ToolbarView(top_bar_style=Adw.ToolbarStyle.RAISED)
        header.add_top_bar(Adw.HeaderBar(title_widget=Adw.WindowTitle(title="阅读清单"),
                                        show_start_title_buttons=False, show_end_title_buttons=False))
    elif gtk4:
        title = styled(Gtk.Label(label="阅读清单"), "title")
        header = styled(Gtk.HeaderBar(show_title_buttons=False, title_widget=title), "titlebar")
    else:
        header = styled(Gtk.HeaderBar(title="阅读清单", show_close_button=False), "titlebar")

    tabs = Gtk.Notebook()
    for label in ("正文", "书签"):
        tabs.append_page(Gtk.Box(), Gtk.Label(label=label))
    menu = Gio.Menu()
    for label in ("文件", "编辑", "视图"):
        items = Gio.Menu()
        items.append("打开", "app.open")
        menu.append_submenu(label, items)
    bar = Gtk.PopoverMenuBar.new_from_model(menu) if gtk4 else Gtk.MenuBar.new_from_model(menu)
    if gtk4:
        columns = Gtk.ColumnView(model=Gtk.NoSelection(model=Gtk.StringList.new([])))
        for number, label in enumerate(("标题", "页码")):
            column = Gtk.ColumnViewColumn.new(label, None)
            column.set_expand(True)
            columns.append_column(column)
    else:
        columns = Gtk.TreeView(model=Gtk.ListStore(str, str))
        for number, label in enumerate(("标题", "页码")):
            column = Gtk.TreeViewColumn(label, Gtk.CellRendererText(), text=number)
            column.set_expand(True)
            columns.append_column(column)
    adjustment = Gtk.Adjustment(lower=0, upper=100, page_size=40, value=30)
    scrollbar = Gtk.Scrollbar(orientation=Gtk.Orientation.HORIZONTAL, adjustment=adjustment)
    # 交互控件放在上部，避免 X11 指针可达区域受虚拟显示尺寸限制。
    controls = dict(entry=Gtk.Entry(), selected=listing("boxed-list"),
                    toggle=Gtk.ToggleButton(label="收藏", active=True, width_request=112),
                    sidebar=listing("navigation-sidebar"), tabs=tabs)
    if gtk4:
        controls["titlebuttons"] = Gtk.WindowControls(side=Gtk.PackType.END,
                                                     decoration_layout=":minimize,maximize,close")
    controls.update(header=header, toolbar=toolbar, menu=bar, columns=columns, scrollbar=scrollbar, linked=linked)
    return controls


def sample(details=False):
    win = Gtk.Window(decorated=False)
    column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    controls = detail_controls() if details else sample_controls()
    if gtk4:
        win.set_child(column)
    else:
        win.add(column)
    add = Gtk.Box.append if gtk4 else Gtk.Box.add
    for key, widget in controls.items():
        row = Gtk.Box(width_request=WIDTH, height_request=HEIGHT, orientation=Gtk.Orientation.VERTICAL)
        fill = search or (details and key not in ("toggle", "linked", "titlebuttons"))
        widget.set_halign(Gtk.Align.FILL if fill else Gtk.Align.CENTER)
        if key in ("entry", "selected"):
            widget.set_margin_start(16)
            widget.set_margin_end(16)
        widget.set_valign(Gtk.Align.CENTER)
        widget.set_vexpand(True)
        add(row, widget)
        add(column, row)
    if not gtk4 and not search and not details:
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
    elif key == "columns-normal":
        # GTK 3 表头有独立的 GdkWindow，单独 draw 会丢掉列名。只截取本窗口内的对应行。
        pixels = Gdk.pixbuf_get_from_window(win.get_window(), 0, index * HEIGHT, WIDTH, HEIGHT)
        if not pixels or not pixels.savev(target, "png", [], []):
            raise RuntimeError("无法获取 GTK 3 表头")
    else:
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
        context = cairo.Context(image)
        context.scale(scale, scale)
        context.translate(0, -index * HEIGHT)
        win.draw(context)
        image.write_to_png(target)


def capture_states(win, controls, x11, display, xtest, *, scene=None):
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

    def check_press(widget, pressed):
        if gtk4:
            return
        style = widget.get_style_context()
        themed, _ = style.lookup_color("tb_tab_checked_active")
        if style.has_class("themebridge-pressed") != (themed and pressed):
            raise RuntimeError(f"GTK 3 {widget.get_name()} 按住反馈未随真实事件更新")

    settle()
    scale = win.get_scale_factor()
    surface = win.get_surface() if gtk4 else win.get_window()
    size = (surface.get_width(), surface.get_height())
    expected = (WIDTH, HEIGHT if scene else HEIGHT * len(controls))
    if size != expected or scale != int(os.environ["GDK_SCALE"]):
        raise RuntimeError(f"窗口尺寸异常 {size} 缩放 {scale}")
    surface.focus(Gdk.CURRENT_TIME)
    xtest.XTestFakeMotionEvent(display, 0, 1, 1, 0)
    win.set_focus(None)
    settle()
    if os.getenv("TB_VISUAL_TRANSITIONS"):
        # 由同一个帧时钟驱动动画和截图，避免长 sleep 期间阻塞事件循环。
        for key in ("button", "switch"):
            index = list(controls).index(key)
            widget = controls[key]
            capture(win, index, key + "-before", scale)
            start = monotonic()
            if key == "button":
                xtest.XTestFakeMotionEvent(display, 0, WIDTH // 2 * scale, HEIGHT // 2 * scale, 0)
            else:
                widget.set_active(False)
            settle()
            if key == "button" and not widget.get_state_flags() & Gtk.StateFlags.PRELIGHT:
                raise RuntimeError("普通按钮未悬停")
            if key == "switch" and widget.get_active():
                raise RuntimeError("开关未进入关闭状态")
            for name, limit in (("first", 0), ("middle", 160), ("late", 390), ("end", 1050)):
                while 1000 * (monotonic() - start) < limit:
                    settle()
                elapsed = round(1000 * (monotonic() - start))
                capture(win, index, f"{key}-{name}-{elapsed}", scale)
        return
    if scene:
        capture(win, 0, scene, scale)
        if scene == "layers":
            left, middle, tabs = controls
            for rows in (left, middle):
                rows.select_row(rows.get_row_at_index(1))
            tabs.set_current_page(1)
            settle()
            if tabs.get_current_page() != 1 or any(w.get_selected_row().get_index() != 1 for w in (left, middle)):
                raise RuntimeError("第二行或书签页没有被选中")
            capture(win, 0, "changed", scale)
        return
    for i, (key, widget) in enumerate(controls.items()):
        if widget.has_visible_focus() or widget.get_state_flags() & Gtk.StateFlags.PRELIGHT:
            raise RuntimeError(f"{key} 常态受到焦点或指针干扰")
        capture(win, i, key + "-normal", scale)
    if search or os.environ.get("TB_VISUAL_NORMAL_ONLY"):
        return

    pointer = win.get_display().get_default_seat().get_pointer()
    if "entry" in controls:
        def press(widget, key, label, x=None):
            i = list(controls).index(key)
            if x is None:
                x = WIDTH // 2
            xtest.XTestFakeMotionEvent(display, 0, x * scale, (i * HEIGHT + HEIGHT // 2) * scale, 0)
            settle()
            # GTK 3 的输入框和标签页只在内部节点设置悬停标志。
            pos = surface.get_device_position(pointer)
            if abs(pos[1] - x) > 1 or abs(pos[2] - (i * HEIGHT + HEIGHT // 2)) > 1:
                raise RuntimeError(f"{label} 指针 {pos[1:3]} 不在目标中心 {(x, i * HEIGHT + HEIGHT // 2)}")
            if (gtk4 or key not in ("entry", "tabs")) and not widget.get_state_flags() & Gtk.StateFlags.PRELIGHT:
                raise RuntimeError(f"{label} 未进入悬停状态")
            capture(win, i, label + "-hover", scale)
            xtest.XTestFakeButtonEvent(display, 1, True, 0)
            try:
                settle()
                if not surface.get_device_position(pointer)[-1] & Gdk.ModifierType.BUTTON1_MASK:
                    raise RuntimeError(f"{label} 未按下鼠标左键")
                capture(win, i, label + "-pressed", scale)
                if key == "tabs":
                    check_press(widget, True)
                xtest.XTestFakeMotionEvent(display, 0, 1, 1, 0)
                settle()
            finally:
                xtest.XTestFakeButtonEvent(display, 1, False, 0)
                settle()
            if key == "tabs":
                check_press(widget, False)
            win.set_focus(None)

        if os.environ.get("TB_VISUAL_ROWS"):
            row = controls["selected"].get_selected_row()
            press(row, "selected", "selected")
            tab = x11.XKeysymToKeycode(display, Gdk.KEY_Tab)
            for _ in range(16):
                xtest.XTestFakeKeyEvent(display, tab, True, 0)
                xtest.XTestFakeKeyEvent(display, tab, False, 0)
                settle()
                if row.has_visible_focus() and row.is_selected():
                    capture(win, list(controls).index("selected"), "selected-focus", scale)
                    return
            raise RuntimeError("Tab 未使选中行获得可见焦点")

        for label in ("entry", "selected", "toggle", "sidebar"):
            widget = controls[label]
            if isinstance(widget, Gtk.ListBox):
                widget = widget.get_selected_row()
                if not widget:
                    raise RuntimeError("列表未选中")
            press(widget, label, label)
        press(controls["tabs"], "tabs", "tabs", 32)
        if gtk4:
            row = controls["titlebuttons"]
            for label in ("minimize", "maximize", "close"):
                target = next((w for w in row if w.has_css_class(label)), None)
                if not target:
                    raise RuntimeError(f"缺少窗口按钮 {label}")
                ok, rect = target.compute_bounds(win)
                if not ok:
                    raise RuntimeError("无法确定窗口按钮位置")
                press(target, "titlebuttons", label, round(rect.get_x() + rect.get_width() / 2))
        return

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
            if key == "switch":
                check_press(widget, True)
        finally:
            xtest.XTestFakeButtonEvent(display, 1, False, 0)
            x11.XSync(display, False)
    xtest.XTestFakeMotionEvent(display, 0, 1, 1, 0)
    win.set_focus(None)
    settle()
    switch = controls["switch"]
    check_press(switch, False)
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
    info["gtk"] = f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}"
    info["geometry"] = {}
    try:
        if layers:
            import layer_window
            scenes = ["layers"]
            if framework in ("adw", "libadwaita"):
                scenes.extend(("reverse", "isolated", "rtl"))
            for scene in scenes:
                win, controls = layer_window.window(framework, layers, scene)
                try:
                    capture_states(win, controls, x11, display, xtest, scene=scene)
                finally:
                    win.destroy()
            print(json.dumps(info))
            return
        samples = [False, True]
        if os.getenv("TB_VISUAL_ROWS"):
            samples = [True]
        elif search or os.getenv("TB_VISUAL_TRANSITIONS"):
            samples = [False]
        for details in samples:
            win, controls = sample(details)
            try:
                capture_states(win, controls, x11, display, xtest)
                if os.getenv("TB_VISUAL_ROWS") and framework == "adw":
                    label = controls["selected"].get_selected_row().get_child()
                    layout = label.get_layout()
                    run = layout.get_iter().get_run_readonly()
                    desc = run.item.analysis.font.describe_with_absolute_size()
                    x, y = label.get_layout_offsets()
                    _, bounds = label.compute_bounds(win)
                    info["rowFont"] = dict(requested=label.get_pango_context().get_font_description().to_string(),
                                           resolved=desc.get_family(), weight=int(desc.get_weight()),
                                           pixels=desc.get_size() / 1024,
                                           hint=Gtk.Settings.get_default().get_property("gtk-xft-hintstyle"),
                                           rounded=label.get_pango_context().get_round_glyph_positions(),
                                           textOrigin=[bounds.get_x() + x,
                                                       bounds.get_y() + y + layout.get_baseline() / 1024
                                                       - list(controls).index("selected") * HEIGHT],
                                           size=layout.get_pixel_size())
                for key, widget in controls.items():
                    info["geometry"][key] = [widget.get_allocated_width(), widget.get_allocated_height()]
            finally:
                win.destroy()
    finally:
        x11.XCloseDisplay(display)
    print(json.dumps(info))


main()
