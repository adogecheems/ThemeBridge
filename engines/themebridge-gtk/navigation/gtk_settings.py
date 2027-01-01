# SPDX-License-Identifier: GPL-3.0-or-later
"""按设置分组、标题和后缀控件识别单行表单及关联操作栏。"""
import re
import warnings

from gtk_navigation import GTK4, Gtk, H, V, _children, _class, _round_text


def _validate_paint(paint):
    fields = {"window", "card", "text", "button", "border", "accent", "onAccent"}
    if not isinstance(paint, dict) or paint.keys() != fields | {"radius", "cardRadius", "stroke"}:
        raise ValueError("设置页绘制字段不符")
    for key in fields:
        if not isinstance(paint[key], str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", paint[key]):
            raise ValueError(f"设置页 paint.{key} 颜色无效")
    if (any(type(paint[k]) is not int for k in ("radius", "cardRadius", "stroke"))
            or not 4 <= paint["radius"] <= paint["cardRadius"] <= 256 or paint["stroke"] not in (1, 2)):
        raise ValueError("设置页圆角或描边尺寸无效")


def _surfaces(paint):
    # 用内描边保留内容区及命中位置。宿主标题既可能是框架的标签，也可能是同级控件。
    window, card, text = (paint[key] for key in ("window", "card", "text"))
    border, stroke = paint["border"], paint["stroke"]
    button, primary, on_primary = (paint[key] for key in ("button", "accent", "onAccent"))
    radius = paint["radius"]
    outline = f"inset 0 0 0 {stroke}px {border}" if stroke > 1 else "none"
    input_focus = ":focus-within" if GTK4 else ":focus"
    return f"""
    .tb-settings-page, .tb-settings-page > box, .tb-settings-page scrolledwindow > viewport,
    headerbar.tb-settings-bar, .tb-settings-bar.top-bar headerbar {{
        background: {window};
        color: {text};
        box-shadow: none;
    }}
    .tb-settings-frame, .tb-settings-frame > border, .tb-settings-title {{
        background: transparent;
        border-color: transparent;
        box-shadow: none;
        color: {text};
    }}
    .tb-settings-title {{
        font-weight: bold;
    }}
    .tb-settings-card {{
        background: {card};
        color: {text};
        border-radius: {paint["cardRadius"]}px;
        box-shadow: inset 0 0 0 {stroke}px {border};
    }}
    .tb-settings-list > .tb-settings-row:not(:hover):not(:active) {{
        background-color: transparent;
    }}
    .tb-settings-footer, .tb-settings-footer > revealer > box {{
        background: {card};
        color: {text};
        box-shadow: inset 0 {stroke}px {border};
    }}
    button.tb-settings-button, entry.tb-settings-button, spinbutton.tb-settings-button,
    dropdown.tb-settings-button > button, combobox.tb-settings-button button.combo {{
        background: {button};
        color: {text};
        border-radius: {radius}px;
        box-shadow: {outline};
        text-shadow: none;
    }}
    spinbutton.tb-settings-button > text, spinbutton.tb-settings-button > entry,
    spinbutton.tb-settings-button > button:not(:hover):not(:active) {{
        background: transparent;
        color: {text};
    }}
    entry.tb-settings-button{input_focus}, spinbutton.tb-settings-button{input_focus} {{
        box-shadow: inset 0 0 0 2px {primary};
    }}
    button.tb-settings-button.suggested-action {{
        background: {primary};
        color: {on_primary};
    }}
    button.tb-settings-button:hover, dropdown.tb-settings-button > button:hover,
    combobox.tb-settings-button button.combo:hover {{
        background-color: mix({button}, {text}, 0.08);
    }}
    button.tb-settings-button:active, dropdown.tb-settings-button > button:active,
    combobox.tb-settings-button button.combo:active {{
        background-color: mix({button}, {text}, 0.16);
    }}
    button.tb-settings-button.suggested-action:hover {{
        background-color: mix({primary}, {on_primary}, 0.10);
    }}
    button.tb-settings-button.suggested-action:active {{
        background-color: mix({primary}, {on_primary}, 0.20);
    }}
    """


def sheet(layout):
    if type(layout["version"]) is not int or layout["version"] not in (1, 2):
        raise ValueError("设置布局版本不匹配")
    fields = ("actionHeight", "actionPadding", "actionSpacing", "controlHeight", "buttonSpacing")
    if layout["version"] == 2:
        fields += ("barHeight", "columnSpacing", "groupTitleHeight", "comboWidth", "spinWidth",
                   "buttonPadding", "buttonPaddingY")
        if "indicatorSize" in layout:
            fields += ("indicatorSize",)
    for key in fields:
        value = layout.get(key)
        if type(value) is not int or not int(key.endswith("Height")) <= value <= 4096:
            raise ValueError(f"设置布局 {key} 的尺寸无效")
    painted = layout["version"] == 2 and "paint" in layout
    if painted:
        _validate_paint(layout["paint"])
    if (len(layout) != len(fields) + 1 + int(painted) or layout["actionHeight"] < layout["controlHeight"]
            or any(layout.get(key) == 0 for key in ("comboWidth", "spinWidth"))):
        raise ValueError("设置布局字段或尺寸不符")
    spacing = "border-spacing: 0;" if GTK4 else ""
    # 整行最小请求包含分隔线，保留应用指定的较大请求和字体自然高度。
    css = f"""
    .tb-settings-row {{
        min-height: 0;
        padding: 0 {layout['actionPadding']}px;
        margin: 0;
    }}
    .tb-settings-content, .tb-settings-spacing {{
        {spacing}
        margin: 0;
        padding: 0;
        min-height: 0;
    }}
    .tb-settings-button {{
        min-height: 0;
        padding-top: 0;
        padding-bottom: 0;
        margin: 0;
    }}
    """
    if layout["version"] == 1:
        return css
    # 沿用旧契约时保留宿主指示器。新契约用统一外框，保留主题的颜色及符号。
    indicator = ""
    if "indicatorSize" in layout:
        inner = layout["indicatorSize"] - 6
        if inner < 1:
            raise ValueError("指示器尺寸不足以容纳描边及图形")
        if not GTK4:
            indicator = f"min-height: {inner}px; min-width: {inner}px; padding: 1px; border-width: 2px;"
    # 盒装列表的原生下边框会让相邻行的内容高度相差一个像素。
    return css + (_surfaces(layout["paint"]) if painted else "") + f"""
    .tb-settings-row, .tb-settings-frame > border, .tb-settings-list {{
        border-width: 0;
    }}
    .tb-settings-check-row {{
        padding: 0;
    }}
    .tb-settings-choice {{
        {spacing}
        padding: 0;
        margin: 0;
    }}
    checkbutton.tb-settings-row {{
        {spacing}
    }}
    .tb-settings-choice > radio, .tb-settings-choice > check,
    .tb-settings-row > check {{
        margin: 0;
        {indicator}
    }}
    .tb-settings-choice > label, .tb-settings-row > check + label {{
        margin: 0;
    }}
    .tb-settings-choice > label:dir(ltr), .tb-settings-row > check + label:dir(ltr) {{
        margin-left: {layout['buttonSpacing']}px;
    }}
    .tb-settings-choice > label:dir(rtl), .tb-settings-row > check + label:dir(rtl) {{
        margin-right: {layout['buttonSpacing']}px;
    }}
    .tb-settings-frame > border {{
        padding: 0;
        margin: 0;
    }}
    headerbar.tb-settings-bar, .tb-settings-bar.top-bar headerbar {{
        padding-top: 0;
        padding-bottom: 0;
        margin: 0;
        border-width: 0;
        min-height: {layout['barHeight']}px;
    }}
    .tb-settings-bar > windowhandle > box {{
        padding-top: 0;
        padding-bottom: 0;
    }}
    .tb-settings-footer > revealer > box {{
        border-width: 0;
        margin: 0;
        padding: {layout['actionPadding']}px;
    }}
    button.tb-settings-button {{
        min-width: 0;
        border-width: 0;
        padding: {layout['buttonPaddingY']}px {layout['buttonPadding']}px;
    }}
    dropdown.tb-settings-button > button,
    spinbutton.tb-settings-button > text {{
        padding-top: {layout['buttonPaddingY']}px;
        padding-bottom: {layout['buttonPaddingY']}px;
        min-height: 0;
    }}
    combobox.tb-settings-button button.combo {{
        padding-top: 0;
        padding-bottom: 0;
        min-height: 0;
    }}
    .tb-settings-content > .title {{
        margin-top: 0;
        margin-bottom: 0;
    }}
    window.tb-settings-window.solid-csd {{
        padding: 0;
    }}
    """


def _contents(row):
    child = row.get_child() if isinstance(row, Gtk.ListBoxRow) else row
    if isinstance(child, Gtk.CheckButton):
        return child, None
    if not isinstance(child, Gtk.Box) or child.get_orientation() != H:
        return None
    parts = _children(child)
    if len(parts) == 2 and isinstance(parts[0], Gtk.Label):
        return child, parts[1]
    if GTK4 and row.__gtype__.name == "AdwActionRow":
        # 只依赖公共控件树和此处校验过的样式角色。内部层级变动时停用整组。
        suffix = [p for p in parts if isinstance(p, Gtk.Box) and p.has_css_class("suffixes")]
        if child.has_css_class("header") and len(suffix) == 1 and suffix[0].get_first_child():
            return child, suffix[0]
        warnings.warn(f"GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()} 设置行结构不符，跳过分组")
    return None


def _rows(container):
    if isinstance(container, Gtk.Frame):
        column = container.get_child()
        if not isinstance(column, Gtk.Box) or column.get_orientation() != V:
            return []
        rows = _children(column)
    else:
        if not container.has_css_class("boxed-list"):
            return []
        rows = _children(container)
    result = []
    for row in rows:
        pair = _contents(row)
        if not pair:
            return []
        result.append((row, *pair))
    return result


def has_form(parent):
    if not isinstance(parent, Gtk.Box):
        return False
    return any(_rows(child) for child in _children(parent) if isinstance(child, (Gtk.Frame, Gtk.ListBox)))


def _controls(widget, extended):
    if isinstance(widget, Gtk.Box):
        for child in _children(widget):
            yield from _controls(child, extended)
    elif extended and isinstance(widget, (Gtk.CheckButton, Gtk.Scale)):
        yield widget
    elif isinstance(widget, (Gtk.Entry, Gtk.SpinButton, Gtk.DropDown if GTK4 else Gtk.ComboBox)) or (
            isinstance(widget, Gtk.Button) and not isinstance(widget, Gtk.ToggleButton)):
        yield widget


def _form_groups(widget):
    # 在设置页内部查找表单，避开工具栏、弹窗和其他页面。
    if isinstance(widget, (Gtk.Frame, Gtk.ListBox)):
        yield widget
    elif isinstance(widget, (Gtk.Box, Gtk.ScrolledWindow, Gtk.Viewport, Gtk.Grid)):
        for child in _children(widget):
            yield from _form_groups(child)


def _minimum(widget, width=-1, height=-1):
    old_width, old_height = widget.get_size_request()
    widget.set_size_request(max(width, old_width), max(height, old_height))


def _indicator(button, layout):
    # GTK 4 的样式可以用边框或阴影显示轮廓。对整个原生节点请求最小尺寸，
    # 不改描边和选中图标。结构变化时保留原生指示器。
    if not GTK4 or "indicatorSize" not in layout:
        return
    icons = [child for child in _children(button) if child.get_css_name() in ("check", "radio")]
    if len(icons) != 1:
        warnings.warn(f"GTK 4.{Gtk.get_minor_version()} 单选或复选指示器结构不符，保留原生尺寸")
        return
    size = layout["indicatorSize"]
    _minimum(icons[0], size, size)


def _control(control, layout):
    if isinstance(control, Gtk.Scale):
        _minimum(control, height=layout["controlHeight"])
        return
    if isinstance(control, Gtk.CheckButton):
        _class(control, "tb-settings-choice")
        _indicator(control, layout)
        _minimum(control, height=layout["controlHeight"])
        if GTK4:
            for child in _children(control):
                if isinstance(child, Gtk.Label):
                    _round_text(child)
        return
    _class(control, "tb-settings-button")
    width = -1
    if isinstance(control, Gtk.SpinButton):
        width = layout.get("spinWidth", -1)
    elif isinstance(control, Gtk.DropDown if GTK4 else Gtk.ComboBox):
        width = layout.get("comboWidth", -1)
    elif GTK4 and layout["version"] == 2 and isinstance(control, Gtk.Button):
        label = control.get_child()
        if isinstance(label, Gtk.Label):
            _round_text(label)
    _minimum(control, width, layout["controlHeight"])
    control.set_valign(Gtk.Align.CENTER)


def _footer(bar, layout):
    # GTK 3 的 ActionBar 枚举已打包的按钮，GTK 4 枚举揭示器及起止容器。
    def buttons(node):
        if isinstance(node, Gtk.Button):
            yield node
        elif (isinstance(node, (Gtk.ActionBar, Gtk.Box, Gtk.Revealer))
              or GTK4 and isinstance(node, Gtk.CenterBox)):
            for child in _children(node):
                yield from buttons(child)

    for button in buttons(bar):
        if isinstance(button, Gtk.ToggleButton) or not button.get_label():
            continue
        parent = button.get_parent()
        if isinstance(parent, Gtk.Box):
            _class(parent, "tb-settings-spacing")
            parent.set_spacing(layout["buttonSpacing"])
        _control(button, layout)


def _page(page, layout):
    # 只处理设置分栏及紧邻页面栈的页头。共享的页头在切出该页时恢复。
    parent = page.get_parent()
    if "paint" in layout:
        _class(page, "tb-settings-page")
    for column in _children(page):
        if (isinstance(column, Gtk.Box) and column.get_orientation() == H
                and any(_form_groups(column))):
            column.set_spacing(layout["columnSpacing"])
    if not GTK4 and parent and isinstance(parent.get_parent(), Gtk.Dialog):
        dialog = parent.get_parent()
        # GTK 3 把空的默认操作栏也放在内容盒里。保留应用提供的附加内容及边距。
        empty_bar = [box for box in _children(parent)
                     if box.get_style_context().has_class("dialog-action-box")
                     and all(isinstance(child, Gtk.ButtonBox) and not _children(child)
                             for child in _children(box))]
        if (parent == dialog.get_content_area() and _children(parent) == [page, *empty_bar]
                and parent.get_border_width() == dialog.style_get_property("content-area-border")):
            parent.set_border_width(0)
    outer = parent.get_parent() if isinstance(parent, Gtk.Stack) else parent
    headers = []
    if isinstance(outer, Gtk.Box) and outer.get_orientation() == V:
        headers = [w for w in _children(outer) if isinstance(w, Gtk.HeaderBar)]
    elif outer and outer.__gtype__.name == "AdwToolbarView":
        headers = [w for w in _children(outer) if isinstance(w, Gtk.Revealer)
                   and w.has_css_class("top-bar")]

    def update(widget, active):
        for header in headers:
            _class(header, "tb-settings-bar", active)
        window = widget.get_root() if GTK4 else widget.get_toplevel()
        if isinstance(window, Gtk.Window) and window.__gtype__.name in ("AdwWindow", "AdwApplicationWindow"):
            # X11 缺少合成器时的实色装饰会在客户区四周额外插入一圈留白。
            _class(window, "tb-settings-window", active)

    page.connect("map", update, True)
    page.connect("unmap", update, False)
    if page.get_mapped():
        update(page, True)


def _row_labels(content, tail):
    # 仅对齐表单标签的字形位置。后缀明确要求展开时给输入或滑块分配余量。
    for part in _children(content):
        if part == tail:
            continue
        if isinstance(part, Gtk.Label):
            _round_text(part)
        elif part.has_css_class("title") and isinstance(part, Gtk.Box):
            if tail.compute_expand(H):
                part.set_hexpand(False)
            for label in _children(part):
                if isinstance(label, Gtk.Label):
                    _round_text(label)
    if isinstance(tail, Gtk.Box):
        for suffix in _children(tail):
            if isinstance(suffix, Gtk.Label):
                _round_text(suffix)
            elif isinstance(suffix, Gtk.Box):
                for label in _children(suffix):
                    if isinstance(label, Gtk.Label):
                        _round_text(label)


def _group_title(container, layout):
    if isinstance(container, Gtk.Frame):
        _class(container, "tb-settings-frame")
        title = container.get_label_widget()
    else:
        _class(container, "tb-settings-list")
        title = container.get_prev_sibling()
        if not isinstance(title, Gtk.Label) or not title.has_css_class("heading"):
            return
    if isinstance(title, Gtk.Label):
        if "paint" in layout:
            _class(title, "tb-settings-title")
            _class(container.get_child() if isinstance(container, Gtk.Frame) else container, "tb-settings-card")
        _minimum(title, height=layout["groupTitleHeight"])


def apply(group, layout):
    parent = group.get_parent()
    while parent and not isinstance(parent, Gtk.Window):
        if isinstance(parent, Gtk.Box) and parent.get_orientation() == V:
            bars = [child for child in _children(parent) if isinstance(child, Gtk.ActionBar)]
            if bars:
                break
        parent = parent.get_parent()
    else:
        return
    if getattr(parent, "_tb_settings", False):
        return
    groups = [(node, rows) for node in _form_groups(parent) if (rows := _rows(node))]
    if not groups:
        return
    parent._tb_settings = True
    if layout["version"] == 2:
        _page(parent, layout)
    for container, rows in groups:
        if layout["version"] == 2:
            _group_title(container, layout)
        if isinstance(container, Gtk.Frame):
            container.get_child().set_spacing(0)
        for row, content, tail in rows:
            _class(row, "tb-settings-row")
            _minimum(row, height=layout["actionHeight"])
            if layout["version"] == 2 and isinstance(content, Gtk.CheckButton):
                _indicator(content, layout)
            if layout["version"] == 2 and isinstance(content, Gtk.CheckButton) and row != content:
                # 列表行的内距放在复选按钮本体上，内距也接受原生点击。
                _class(row, "tb-settings-check-row")
                _class(content, "tb-settings-row")
            if tail:
                if content != row:
                    _class(content, "tb-settings-content")
                content.set_spacing(layout["actionSpacing"])
                if GTK4 and layout["version"] == 2:
                    _row_labels(content, tail)
                tail.set_valign(Gtk.Align.CENTER)
                for control in _controls(tail, extended=layout["version"] == 2):
                    siblings = control.get_parent()
                    if isinstance(siblings, Gtk.Box) and siblings != content:
                        _class(siblings, "tb-settings-spacing")
                        siblings.set_spacing(layout["buttonSpacing"])
                    _control(control, layout)
    for bar in bars:
        if layout["version"] == 2:
            _class(bar, "tb-settings-footer")
        _footer(bar, layout)
