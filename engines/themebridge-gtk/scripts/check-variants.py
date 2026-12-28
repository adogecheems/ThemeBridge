#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离显示中核对 GTK 3/4 控件的实际高度和交互配色。"""
import os
from pathlib import Path
import sys

import gi

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from themebridge.catalog import load_catalog
from themebridge.capabilities import drawing_style
from themebridge.visual import DARK_CARD, pressed_weight, surface_weight, window_tint

api = sys.argv[1]
gtk4 = api == "4"
gi.require_version("Gtk", api + ".0")
from gi.repository import Gtk

if gtk4:
    from gi.repository import Gdk, Graphene, Gsk


def snapshot(box):
    if not gtk4:
        from gtk3_snapshot import snapshot_window

        win = Gtk.OffscreenWindow()
        win.add(box)
        win.show_all()
        win.set_focus(None)
        while Gtk.events_pending():
            Gtk.main_iteration()
        pixbuf, scale = snapshot_window(win)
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


def panes():
    """用不同的父底色区分透明继承、原生分栏和独立绘制。"""
    append = Gtk.Box.append if gtk4 else Gtk.Box.add

    def styled(widget, *classes):
        add = widget.add_css_class if gtk4 else widget.get_style_context().add_class
        for name in classes:
            add(name)
        return widget

    def box(*classes, child=None, height=-1):
        widget = styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, height_request=height), *classes)
        if child is not None:
            append(widget, child)
        return widget

    panel = box("view")
    panel.set_size_request(256, -1)
    for position in ("top-bar", "bottom-bar"):
        header = Gtk.HeaderBar(show_title_buttons=False) if gtk4 else Gtk.HeaderBar()
        strip = box(position, child=styled(header, "flat"))
        tabs = Gtk.Notebook(show_border=False)
        for label in ("X", "Y"):
            tabs.append_page(Gtk.Box(), Gtk.Label(label=label))
        append(strip, tabs)
        append(panel, strip)

    # 每段高 46。次侧栏既可能在正文里，也可能是外层侧栏的内容区。
    sidebar = box("sidebar-pane")
    append(panel, sidebar)
    append(sidebar, box("top-bar", child=box(child=box("primary-toolbar", height=46))))
    append(sidebar, box("bottom-bar", child=box("primary-toolbar", height=46)))
    for widget in (Gtk.ListBox, Gtk.FlowBox, Gtk.ListView if gtk4 else Gtk.TreeView):
        append(sidebar, styled(widget(height_request=46), "view", "navigation-sidebar"))
    append(sidebar, box(child=box("content-pane", height=46)))
    append(sidebar, box("view", child=box("sidebar-pane", height=46)))
    append(sidebar, box("bottom-bar", "raised", child=box("primary-toolbar", height=46)))

    body = box("content-pane")
    append(panel, body)
    append(body, box(child=box("sidebar-pane", height=46)))
    append(body, box("isolated", child=box("sidebar-pane", "end", height=46)))
    for parent in (body, panel):
        inactive = box("sidebar-pane", height=46)
        append(parent, box(child=inactive))
        inactive.set_state_flags(Gtk.StateFlags.BACKDROP, False)
    # 浏览列表单独染色，文档和其他使用 view 的容器保留原始底色。
    append(panel, styled(Gtk.ListBox(height_request=46), "view"))
    append(panel, Gtk.TextView(height_request=46))
    return panel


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
        column.add_css_class("tb-window-preview")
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

    def add_lists(selected, state):
        for kind in ("navigation-sidebar", "boxed-list"):
            items = Gtk.ListBox()
            label = Gtk.Label(label="D", height_request=40 if kind == "boxed-list" else -1)
            if gtk4:
                items.add_css_class(kind)
                items.append(label)
            else:
                items.get_style_context().add_class(kind)
                items.add(label)
            append(items)
            row = items.get_row_at_index(0)
            if selected:
                items.select_row(row)
            row.set_state_flags(state, False)

    add_lists(True, Gtk.StateFlags.NORMAL)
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

    for checked, state in ((False, Gtk.StateFlags.PRELIGHT), (True, Gtk.StateFlags.PRELIGHT),
                           (True, Gtk.StateFlags.ACTIVE | Gtk.StateFlags.PRELIGHT)):
        toggle = Gtk.ToggleButton(label="T", active=checked)
        append(toggle)
        toggle.set_state_flags(state, False)
        add_lists(checked, state)

    joined = Gtk.Box(homogeneous=True)
    if gtk4:
        joined.add_css_class("linked")
    else:
        joined.get_style_context().add_class("linked")
    for text in ("L", "R"):
        (joined.append if gtk4 else joined.add)(Gtk.Button(label=text))
    append(joined)

    tabs = Gtk.Notebook()
    for text in ("X", "Y"):
        tabs.append_page(Gtk.Label(height_request=40), Gtk.Label(label=text))
    append(tabs)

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

    header = Gtk.HeaderBar()
    if gtk4:
        header.add_css_class("titlebar")
    else:
        header.get_style_context().add_class("titlebar")
    append(header)
    if not gtk4:
        append(Gtk.MenuBar(height_request=34))
    adjustment = Gtk.Adjustment(lower=0, upper=100, page_size=40, value=30)
    append(Gtk.Scrollbar(orientation=Gtk.Orientation.HORIZONTAL, adjustment=adjustment))
    data, stride, channels, scale = snapshot(column)
    assert scale == int(os.environ["GDK_SCALE"]), (name, scale)
    profile = catalog.profiles[style]
    palette = profile["palette"]["dark" if dark else "light"]
    fill = catalog.tokens["accents"]["teal"]["fill"]
    accent = bytes.fromhex(fill[1:])
    drawing = drawing_style(profile)
    variant = drawing in ("relaxed", "tinted")
    mix = profile["mix"]
    white = (255, 255, 255)
    ink = white if dark else (0, 0, 6)

    def blend(base, color, amount):
        # Cairo 先对透明层预乘，再与目标像素混合，逐层舍入。
        alpha = round(amount * 65535) >> 8
        return [(round(b * amount * 257) >> 8) + round(a * (255 - alpha) / 255)
                for a, b in zip(base, color)]

    def weight(role):
        return surface_weight(mix["surface"], role, dark) if variant else 0

    def surface(base, role):
        # 原始底色只混合一次。标签选中态按透明层叠在实际栏位上。
        return [round(a + (b - a) * weight(role) / 100) for a, b in zip(base, accent)]

    def tab(base):
        return blend(base, accent, weight("tab") / 100)

    def shade(base, alpha):
        return blend(base, ink, alpha if dark else alpha * .8)

    def pixel(x, y):
        offset = (y * stride + x * channels) * scale
        return data[offset:offset + 3]

    def sample(x, y, color):
        actual = pixel(x, y)
        assert max(abs(a - b) for a, b in zip(actual, color)) <= 1, (name, x, y, actual, color)

    base, view, bar = (bytes.fromhex(palette[key][1:]) for key in ("window", "view", "base"))
    # 栏位和卡片从原始底色绘制，半透明按钮和滑块才叠加在新窗口底色上。
    tint = window_tint(mix["surface"]) if variant else 0
    window = [round(a + (b - a) * tint / 100) for a, b in zip(base, accent)]
    h = profile["metrics"]["controlHeight"]
    card = surface(bytes.fromhex(DARK_CARD[1:]) if dark else white, "card")
    row_height = 50 if drawing == "relaxed" else 44
    selected, selected_hover = mix["selected"] / 100, mix["selectedHover"] / 100
    selected_press = pressed_weight(mix["selected"], mix["selectedHover"]) / 100
    toolbar = surface(base, "bar")

    def checked_color(weight, opacity):
        # 独立导航列表透明，与切换按钮一样叠在窗口底色上。
        return blend(window, accent, weight) if variant else shade(window, opacity)

    # 36 像素导航行，底部间距 2，上下各留 6 和 4 像素。卡片里的标签高 40。
    # 内容区遵循控件高度，工具栏搜索框维持紧凑布局。
    expected = [(h, shade(window, .10)), (34, shade(toolbar, .10)),
                (h, shade(window, .15)), (h, checked_color(selected, .30)),
                (h, shade(window, .30)),
                (48, checked_color(selected, .10)),
                (row_height, blend(card, accent, selected)), (h, accent), (h, blend(accent, white, .10)),
                (h, blend(accent, (0, 0, 6), .20))]
    y = 0
    for height, color in expected:
        # 避开圆角、文字和轮廓。允许透明叠加与分步混色的舍入差异。
        sample(48, y + height // 2, color)
        y += height

    # 以中心为准，分别核对滑块、关闭开关、开启开关的轨道和圆钮。
    for hovering in (False, True):
        active = blend(accent, white, .10) if hovering else accent
        inactive = shade(window, .20 if hovering else .15)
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

    # 未选悬停、选中悬停和选中按下。正文里的普通按钮仍保持原生交互色。
    def hover_color(base, opacity):
        if drawing == "tinted":
            return blend(base, accent, mix["hover"] / 100)
        return shade(base, mix["hover"] / 100 if variant else opacity)

    for toggle, navigation, row in (
        (hover_color(window, .15), hover_color(window, .07), hover_color(card, .03)),
        (checked_color(selected_hover, .35), checked_color(selected_hover, .13), blend(card, accent, selected_hover)),
        (checked_color(selected_press, .40), checked_color(selected_press, .19), blend(card, accent, selected_press)),
    ):
        sample(48, y + h // 2, toggle)
        y += h
        sample(48, y + 24, navigation)
        y += 48
        sample(48, y + row_height // 2, row)
        y += row_height

    # 连体按钮和标签页不随柔和布局放大。标签页保留下划线和中性内容区。
    sample(48, y + 17, shade(window, .10))
    y += 34
    tab_bar = toolbar if variant else window
    sample(240, y + 18, tab_bar)
    sample(14, y + 18, tab(tab_bar))
    sample(14, y + 36, accent)
    sample(14, y + 60, view)
    y += 79

    for row, opacity in controls:
        assert len(list(row)) == 3, name
        center = y + row.get_height() // 2
        for control in row:
            ok, bounds = control.compute_bounds(column)
            assert ok, name
            # 沿水平中线分别取外层留白和圆形内部的颜色，避开图标。
            x = round(bounds.get_x())
            sample(x + 2, center, window)
            sample(x + 7, center, shade(window, opacity))
        y += row.get_height()
    sample(48, y + 23, surface(bar, "bar"))
    y += 47
    if not gtk4:
        sample(48, y + 17, window)
        y += 34
    # 滚动条轨道高 24，滑块高 8。悬停其他控件时不应给滑块染色。
    sample(150, y + 6, window)
    sample(150, y + 12, shade(window, .20))
    sample(150, y + 18, window)
    y += 24
    assert len(data) // stride == y * scale, (name, len(data) // stride, y * scale)

    # 原生 AdwToolbarView 中标题和标签条共高 83，选中下划线在 76 至 79。
    data, stride, channels, scale = snapshot(panes())
    assert scale == int(os.environ["GDK_SCALE"]), (name, scale)
    for y in (0, 83):
        sample(204, y + 20, view)
        sample(204, y + 60, view)
        sample(14, y + 60, tab(view))
        for offset in range(76, 80):
            sample(14, y + offset, accent)
        sample(14, y + 80, view)

    primary = surface((46, 46, 50) if dark else (235, 235, 237), "sidebar")
    secondary = surface((40, 40, 44) if dark else (243, 243, 245), "sidebar")
    inactive = (40, 40, 44) if dark else (242, 242, 244)
    inactive_secondary = (37, 37, 41) if dark else (246, 246, 250)
    y = 166
    # 平坦顶底栏与三种导航控件均透出主侧栏，边线也不能被中断。
    sections = [(primary, 255)] * 5
    sections += [(secondary, 255), (view, 255), (surface(bar, "bar"), None),
                 (secondary, 255), (primary, 0), (inactive_secondary, 255), (inactive, 255)]
    sections += [(surface(view, "browse"), None), (view, None)]
    for fill, edge in sections:
        sample(204, y + 23, fill)
        if edge is not None:
            sample(edge, y + 23, blend(fill, (0, 0, 6), .36 if dark else .07))
            sample(254 if edge else 1, y + 23, fill)
        y += 46
    assert len(data) // stride == y * scale, (name, len(data) // stride, y * scale)


if __name__ == "__main__":
    catalog = load_catalog("build/bundle")
    for style in ("standard", "enhanced", "soft"):
        for dark in (False, True):
            check(catalog, style, dark)
    print(f"GTK {api} 的三种变体明暗控件检查通过，缩放 {os.environ['GDK_SCALE']}×。")
