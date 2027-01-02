# SPDX-License-Identifier: GPL-3.0-or-later
"""按设置分组、标题和后缀控件识别单行表单及关联操作栏。"""
import warnings

import gi

gi.require_version("PangoCairo", "1.0")
from gi.repository import GLib, PangoCairo

from gtk_navigation import GTK4, GObject, Gtk, H, Pango, V, _children, _class, _css, _round_text


def sheet(layout):
    return _css.settings_sheet(layout, GTK4)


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


def _passive_row(container, row):
    # GtkListBox 自动包装子控件时会默认标注 activatable，即便没有整行操作。
    if not container or container.__gtype__ != Gtk.ListBox.__gtype__ or row.__gtype__ != Gtk.ListBoxRow.__gtype__:
        return False
    if container.get_selection_mode() != Gtk.SelectionMode.NONE and row.get_selectable():
        return False
    if not row.get_activatable():
        return True
    if not isinstance(row, Gtk.Actionable) or row.get_action_name():
        return False
    return not any(GObject.signal_has_handler_pending(obj, GObject.signal_lookup(signal, obj.__gtype__), 0, True)
                   for obj, signal in ((row, "activate"), (container, "row-activated")))


def _row_feedback(row, *_):
    # 应用可在构建表单后再接入激活信号。每次进入悬停或按下时重新判断。
    _class(row, "tb-settings-passive", _passive_row(row.get_parent(), row))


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


def _field_minimum(widget, layout, key="controlHeight", width=-1):
    original = widget.get_size_request()[1]
    _minimum(widget, width, layout[key])
    widget._tb_field = (key, original, widget.get_size_request()[1])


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
        _field_minimum(control, layout)
        return
    if isinstance(control, Gtk.CheckButton):
        _class(control, "tb-settings-choice")
        _indicator(control, layout)
        _field_minimum(control, layout)
        if GTK4:
            for child in _children(control):
                if isinstance(child, Gtk.Label):
                    _round_text(child)
        return
    _class(control, "tb-settings-button")
    width = -1
    if isinstance(control, Gtk.SpinButton):
        width = layout.get("spinWidth", -1)
        # GTK 3 的步进框构造时固定为从左向右。恢复默认方向，让命中区一起镜像。
        if (not GTK4 and "spinStepWidth" in layout and "paint" in layout
                and control.get_orientation() == H and control.get_direction() == Gtk.TextDirection.LTR):
            control.set_direction(Gtk.TextDirection.NONE)
    elif isinstance(control, Gtk.DropDown if GTK4 else Gtk.ComboBox):
        width = layout.get("comboWidth", -1)
    elif GTK4 and layout["version"] == 2 and isinstance(control, Gtk.Button):
        label = control.get_child()
        if isinstance(label, Gtk.Label):
            _round_text(label)
    _field_minimum(control, layout, width=width)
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
            if isinstance(header, Gtk.HeaderBar):
                label = header.get_title_widget() if GTK4 else header.get_custom_title()
                if isinstance(label, Gtk.Label):
                    _class(label, "tb-settings-heading", active)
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


def _form_layout(page, layout):
    if "buttonPaddingY" not in layout:
        return layout
    context = page.get_pango_context()
    font = context.get_font_description()
    if not font or not font.get_set_fields() & Pango.FontMask.SIZE:
        return layout
    pixels = font.get_size() / Pango.SCALE
    if not font.get_size_is_absolute():
        pixels *= PangoCairo.context_get_resolution(context) / 72
    if not 0 < pixels < GLib.MAXINT / 2:
        return layout
    line = int(pixels * 1.5 + 0.5) + 2 * layout["buttonPaddingY"]
    extra = max(0, line - layout["controlHeight"])
    return dict(layout, controlHeight=layout["controlHeight"] + extra,
                actionHeight=layout["actionHeight"] + extra)


def _refresh_form(page, clock):
    page._tb_form_tick = None
    layout = _form_layout(page, page._tb_settings)
    pending = [page]
    while pending:
        item = pending.pop()
        if item != page and hasattr(item, "_tb_settings"):
            continue
        pending.extend(_children(item))
        if not hasattr(item, "_tb_field"):
            continue
        key, host, previous = item._tb_field
        width, current = item.get_size_request()
        if current != previous:
            host = current
        height = max(host, layout[key])
        item._tb_field = (key, host, height)
        if current != height:
            item.set_size_request(width, height)
    return False


def _queue_form(page):
    if not getattr(page, "_tb_form_tick", None):
        page._tb_form_tick = page.add_tick_callback(_refresh_form)


def _watch_font(page):
    # GTK 3 的字号样式在首帧更新之后才生效。GTK 4 已移除此信号。
    if not GTK4:
        page.connect_after("style-updated", _queue_form)
        return
    settings = page.get_settings()

    def changed(settings, prop, reference):
        owner = reference()
        if owner:
            _queue_form(owner)

    handlers = []

    def disconnect():
        for handler in handlers:
            settings.disconnect(handler)

    reference = page.weak_ref(disconnect)
    for name in ("gtk-font-name", "gtk-xft-dpi"):
        handlers.append(settings.connect("notify::" + name, changed, reference))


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
    parent._tb_settings = layout
    if "buttonPaddingY" in layout:
        _watch_font(parent)
    layout = _form_layout(parent, layout)
    if layout["version"] == 2:
        _page(parent, layout)
    for container, rows in groups:
        if layout["version"] == 2:
            _group_title(container, layout)
        if isinstance(container, Gtk.Frame):
            container.get_child().set_spacing(0)
        for row, content, tail in rows:
            _class(row, "tb-settings-row")
            if row.__gtype__ == Gtk.ListBoxRow.__gtype__:
                row.connect("state-flags-changed", _row_feedback)
                row.connect("notify::action-name", _row_feedback)
                _row_feedback(row)
            _field_minimum(row, layout, "actionHeight")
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
