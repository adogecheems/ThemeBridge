# SPDX-License-Identifier: GPL-3.0-or-later
"""按设置分组、标题和后缀控件识别单行表单及关联操作栏。"""
import warnings

from gtk_navigation import GTK4, Gtk, H, V, _children, _class


def sheet(layout):
    if type(layout["version"]) is not int or layout["version"] not in (1, 2):
        raise ValueError("设置布局版本不匹配")
    fields = ("actionHeight", "actionPadding", "actionSpacing", "controlHeight", "buttonSpacing")
    if layout["version"] == 2:
        fields += ("barHeight", "columnSpacing", "groupTitleHeight", "comboWidth", "spinWidth",
                   "buttonPadding", "buttonPaddingY")
    if (len(layout) != len(fields) + 1 or layout["actionHeight"] < layout["controlHeight"]
            or any(layout.get(key) == 0 for key in ("barHeight", "comboWidth", "spinWidth"))):
        raise ValueError("设置布局字段或尺寸不符")
    for key in fields:
        if type(layout[key]) is not int or not int(key.endswith("Height")) <= layout[key] <= 4096:
            raise ValueError(f"设置布局 {key} 的尺寸无效")
    spacing = "border-spacing: 0;" if GTK4 else ""
    # 整行最小请求包含分隔线，保留应用指定的较大请求和字体自然高度。
    return f"""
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


def _controls(widget):
    if isinstance(widget, Gtk.Box):
        for child in _children(widget):
            yield from _controls(child)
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


def _button(control, size):
    _class(control, "tb-settings-button")
    width, height = control.get_size_request()
    control.set_size_request(width, max(height, size))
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
        _button(button, layout["controlHeight"])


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
    for container, rows in groups:
        if isinstance(container, Gtk.Frame):
            container.get_child().set_spacing(0)
        for row, content, tail in rows:
            _class(row, "tb-settings-row")
            width, height = row.get_size_request()
            row.set_size_request(width, max(height, layout["actionHeight"]))
            if tail:
                if content != row:
                    _class(content, "tb-settings-content")
                content.set_spacing(layout["actionSpacing"])
                tail.set_valign(Gtk.Align.CENTER)
                for control in _controls(tail):
                    siblings = control.get_parent()
                    if isinstance(siblings, Gtk.Box) and siblings != content:
                        _class(siblings, "tb-settings-spacing")
                        siblings.set_spacing(layout["buttonSpacing"])
                    _button(control, layout["controlHeight"])
    for bar in bars:
        _footer(bar, layout)
