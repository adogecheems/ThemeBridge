#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离显示中核对 GTK 3/4 控件的实际高度和交互配色。"""
import os
from pathlib import Path
import sys

import gi

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from themebridge.catalog import load_catalog
from themebridge.custom_gtk import suggested_color

api = sys.argv[1]
gtk4 = api == "4"
gi.require_version("Gtk", api + ".0")
from gi.repository import Gtk

if gtk4:
    from gi.repository import Gdk, Graphene, Gsk


def snapshot(box):
    # GTK 3 的离屏窗口可能返回逻辑尺寸。GTK 4 只映射内容，在内存中绘制。
    if not gtk4:
        win = Gtk.OffscreenWindow()
        win.add(box)
        win.show_all()
        win.set_focus(None)
        while Gtk.events_pending():
            Gtk.main_iteration()
        pixbuf = win.get_pixbuf()
        scale = pixbuf.get_width() // box.get_allocated_width()
        win.destroy()
        return pixbuf.get_pixels(), pixbuf.get_rowstride(), pixbuf.get_n_channels(), scale

    win = Gtk.Window(decorated=False, child=box)
    renderer = Gsk.CairoRenderer.new()
    renderer.realize(None)
    try:
        win.realize()
        box.map()
        width = box.measure(Gtk.Orientation.HORIZONTAL, -1).natural
        height = box.measure(Gtk.Orientation.VERTICAL, width).natural
        box.allocate(width, height, -1, None)
        scene = Gtk.Snapshot()
        scale = win.get_scale_factor()
        scene.scale(scale, scale)
        win.snapshot_child(box, scene)
        bounds = Graphene.Rect().init(0, 0, width * scale, height * scale)
        texture = renderer.render_texture(scene.to_node(), bounds)
        reader = Gdk.TextureDownloader.new(texture)
        reader.set_format(Gdk.MemoryFormat.R8G8B8)
        data, stride = reader.download_bytes()
        return data.get_data(), stride, 3, scale
    finally:
        box.unmap()
        win.destroy()
        renderer.unrealize()


def check(catalog, style, dark):
    name = catalog.theme_name("teal", dark, style)
    settings = Gtk.Settings.get_default()
    settings.set_property("gtk-theme-name", name)
    settings.set_property("gtk-enable-animations", False)
    settings.set_property("gtk-font-name", "Sans 10")
    if gtk4:
        scheme = Gtk.InterfaceColorScheme
        settings.set_property("gtk-interface-color-scheme", scheme.DARK if dark else scheme.LIGHT)

    column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, width_request=300)
    if gtk4:
        column.add_css_class("background")
    append = column.append if gtk4 else column.add
    append(Gtk.Entry())
    toolbar = Gtk.Box()
    search = Gtk.SearchEntry(hexpand=True, placeholder_text="")
    if gtk4:
        toolbar.add_css_class("primary-toolbar")
        toolbar.append(search)
    else:
        toolbar.get_style_context().add_class("primary-toolbar")
        toolbar.add(search)
    append(toolbar)
    hover = Gtk.Button(label="A")
    append(hover)
    hover.set_state_flags(Gtk.StateFlags.PRELIGHT, False)
    append(Gtk.ToggleButton(label="B", active=True))
    pressed = Gtk.Button(label="C")
    append(pressed)
    pressed.set_state_flags(Gtk.StateFlags.ACTIVE, False)
    for kind in ("navigation-sidebar", "boxed-list"):
        items = Gtk.ListBox()
        if gtk4:
            items.add_css_class(kind)
            items.append(Gtk.Label(label="D"))
        else:
            items.get_style_context().add_class(kind)
            items.add(Gtk.Label(label="D"))
        items.select_row(items.get_row_at_index(0))
        append(items)

    for state in (Gtk.StateFlags.NORMAL, Gtk.StateFlags.PRELIGHT, Gtk.StateFlags.ACTIVE):
        primary = Gtk.Button(label="E")
        if gtk4:
            primary.add_css_class("suggested-action")
        else:
            primary.get_style_context().add_class("suggested-action")
        append(primary)
        primary.set_state_flags(state, False)

    for hovering in (False, True):
        slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        slider.set_draw_value(False)
        slider.set_value(50)
        for control in (slider, Gtk.Switch(halign=Gtk.Align.CENTER),
                        Gtk.Switch(halign=Gtk.Align.CENTER, active=True)):
            append(control)
            if hovering:
                control.set_state_flags(Gtk.StateFlags.PRELIGHT, False)

    controls = []
    if gtk4:
        # 挂接到窗口后才会创建最小化、最大化和关闭按钮。
        def set_state(row, state):
            for button in row:
                button.set_state_flags(state, False)

        hover_state = Gtk.StateFlags.PRELIGHT
        for state, opacity in ((Gtk.StateFlags.NORMAL, .10), (hover_state, .15),
                               (hover_state | Gtk.StateFlags.ACTIVE, .30)):
            row = Gtk.WindowControls(side=Gtk.PackType.END, decoration_layout=":minimize,maximize,close")
            row.connect("map", set_state, state)
            append(row)
            controls.append((row, opacity))

    data, stride, channels, scale = snapshot(column)
    profile = catalog.profiles[style]
    palette = profile["palette"]["dark" if dark else "light"]
    fill = catalog.tokens["accents"]["teal"]["fill"]
    accent = bytes.fromhex(fill[1:])
    suggested = bytes.fromhex(suggested_color(fill)[1:])

    def blend(base, color, amount):
        return [a + (b - a) * amount for a, b in zip(base, color)]

    def mix(base, role):
        return blend(base, accent, profile["mix"][role] / 100)

    def pixel(x, y):
        offset = (y * stride + x * channels) * scale
        return data[offset:offset + 3]

    def sample(x, y, color):
        actual = pixel(x, y)
        assert max(abs(a - b) for a, b in zip(actual, color)) <= 2, (name, x, y, actual, color)

    button, window, card, ink, view = (bytes.fromhex(palette[key][1:]) for key in
                                       ("button", "window", "base", "text", "view"))
    h = profile["metrics"]["controlHeight"]
    # 导航行及行距共 h + 4，列表的上下内边距沿用各框架默认值。
    navigation = h + 4 + (12 if gtk4 else 10)
    # 有色工具栏应透过搜索框，普通输入框仍使用按钮底色。
    search_bg = button
    if style != "standard":
        search_bg = blend(mix(window, "surface"), ink, .10)
    white = (255, 255, 255)
    expected = [(h, button), (h, search_bg), (h, blend(button, ink, .06)), (h, mix(window, "selected")),
                (h, blend(button, ink, .22)),
                (navigation, mix(mix(window, "surface"), "selected")), (h + 10, mix(card, "selected")),
                (h, suggested), (h, blend(suggested, white, .10)), (h, blend(suggested, (0, 0, 6), .20))]
    y = 0
    for height, color in expected:
        # 避开圆角、文字和轮廓。允许透明叠加与分步混色的舍入差异。
        sample(48, y + height // 2, color)
        y += height

    # 以中心为准，分别核对滑块、关闭开关、开启开关的轨道和圆钮。
    for hovering in (False, True):
        active = blend(accent, white, .10) if hovering else accent
        inactive = blend(window, ink, .20 if hovering else .15)
        knob = white if hovering else blend(view, white, .80)
        sample(48, y + 17, active)
        sample(252, y + 17, inactive)
        sample(150, y + 17, knob)
        if not dark:
            # 圆钮下方应有短投影，避免 GTK 3 的模糊半径拉长阴影。
            assert pixel(150, y + 28)[0] < window[0] - 12, name
            sample(150, y + 33, window)
        y += 34
        sample(160, y + 13, inactive)
        sample(140, y + 13, knob)
        sample(140, y + 39, active)
        sample(160, y + 39, white)
        y += 52

    for row, opacity in controls:
        assert len(list(row)) == 3, name
        center = y + row.get_height() // 2
        for control in row:
            ok, bounds = control.compute_bounds(column)
            assert ok, name
            # 沿水平中线分别取外层留白和圆形内部的颜色，避开图标。
            x = round(bounds.get_x())
            sample(x + 2, center, window)
            sample(x + 7, center, blend(window, ink, opacity))
        y += row.get_height()
    assert len(data) // stride == y * scale, (name, len(data) // stride, y * scale)


if __name__ == "__main__":
    catalog = load_catalog("build/bundle")
    for style in ("standard", "enhanced", "soft"):
        for dark in (False, True):
            check(catalog, style, dark)
    print(f"GTK {api} 的三种变体明暗控件检查通过，缩放 {os.environ['GDK_SCALE']}×。")
