# SPDX-License-Identifier: GPL-3.0-or-later
"""读取 GTK 3 的实际分配、绘制状态、焦点、容器与控件盒模型。"""
import os
import time

from tools.visual.workspace.chooser import gtk_parts
from tools.visual.workspace.spec.validate import write_state
from ui import GdkX11, Gtk, Pango, descend


def intersect(rect, outer):
    x, y = max(rect[0], outer[0]), max(rect[1], outer[1])
    w = min(rect[0] + rect[2], outer[0] + outer[2]) - x
    h = min(rect[1] + rect[3], outer[1] + outer[3]) - y
    return [x, y, w, h] if w > 0 and h > 0 else None


def bounds(widget, window):
    coords = widget.translate_coordinates(window, 0, 0)
    if coords is not None:
        width, height = widget.get_allocated_width(), widget.get_allocated_height()
        if width > 0 and height > 0:
            return [*coords, width, height]


def native_bounds(surface, window):
    _, x, y = surface.get_origin()
    _, left, top = window.get_window().get_origin()
    return [x - left, y - top, surface.get_width(), surface.get_height()]


def record(rect, outer, states, kind):
    visible = intersect(rect, outer)
    if not visible:
        return
    x, y, w, h = visible
    return dict(rect=rect, clip=visible, states=states or ["normal"], type=kind, hit=[x + w / 2, y + h / 2])


def edges(border):
    return [border.top, border.right, border.bottom, border.left]


def describe(widget, window, frame, focus):
    if not widget.get_mapped() or widget.get_toplevel() != window:
        return
    rect = bounds(widget, window)
    if not rect:
        return
    parent = widget.get_parent()
    while parent and frame:
        if isinstance(parent, (Gtk.Viewport, Gtk.ScrolledWindow)):
            clip = bounds(parent, window)
            if clip:
                frame = intersect(frame, clip)
        parent = parent.get_parent()
    if not frame:
        return
    flags = widget.get_state_flags()
    states = [name for name, bit in (
        ("hover", Gtk.StateFlags.PRELIGHT), ("pressed", Gtk.StateFlags.ACTIVE),
        ("inactive", Gtk.StateFlags.BACKDROP), ("partial", Gtk.StateFlags.INCONSISTENT)
    ) if flags & bit]
    if flags & (Gtk.StateFlags.SELECTED | Gtk.StateFlags.CHECKED):
        states.append("selected")
        states.extend("selected-" + name for name in ("hover", "pressed") if name in states)
    if focus and (focus == widget or focus.is_ancestor(widget)):
        states.append("focused")
    if not widget.is_sensitive():
        states.append("disabled")
    if isinstance(widget, (Gtk.Editable, Gtk.TextView)):
        if not widget.get_editable():
            states.append("readonly")
        source = widget if isinstance(widget, Gtk.Editable) else widget.get_buffer()
        if source.get_selection_bounds():
            states.append("selection")
    if isinstance(widget, Gtk.Spinner) and widget.props.active:
        states.append("loading")
    obj = record(rect, frame, states, widget.__gtype__.name)
    if not obj:
        return
    if "focused" in states:
        obj["focusVisible"] = focus.has_visible_focus()
    context = widget.get_style_context()
    obj.update(padding=edges(context.get_padding(flags)), margin=edges(context.get_margin(flags)),
               border=edges(context.get_border(flags)))
    if isinstance(widget, Gtk.Container):
        obj["containerBorder"] = widget.get_border_width()
    if isinstance(widget, Gtk.Box):
        obj["spacing"] = widget.get_spacing()
    if isinstance(widget, (Gtk.Button, Gtk.ListBoxRow, Gtk.FlowBoxChild)):
        for child in descend(widget):
            if not child.get_mapped():
                continue
            part = bounds(child, window)
            if not part:
                continue
            if isinstance(child, Gtk.Image):
                obj.setdefault("icon", part)
            if isinstance(child, Gtk.Label) and "text" not in obj:
                layout = child.get_layout()
                width, height = layout.get_pixel_size()
                if width and height:
                    dx, dy = child.get_layout_offsets()
                    # GtkLabel 返回相对所属 GdkWindow 的坐标，已包含控件本身的分配。
                    allocation = child.get_allocation()
                    left, top = part[0] + dx - allocation.x, part[1] + dy - allocation.y
                    obj["text"] = [left, top, width, height]
                    obj["baseline"] = top + layout.get_baseline() / Pango.SCALE
    return obj


def cell_backdrop(tree, cells, states):
    """只读取实际渲染器的 GTK 状态。失去键盘焦点本身不足以证明失活。"""
    flags = Gtk.CellRendererState(0)
    if "selected" in states:
        flags |= Gtk.CellRendererState.SELECTED
    if "focused" in states:
        flags |= Gtk.CellRendererState.FOCUSED
    if "hover" in states:
        flags |= Gtk.CellRendererState.PRELIT
    return bool(cells) and all(cell.get_state(tree, flags) & Gtk.StateFlags.BACKDROP for cell in cells)


def tree_rows(tree, window):
    """GTK 3 的 TreeView 行和单元格是渲染器，不能从子控件树推断。"""
    if not tree.get_mapped() or not tree.get_bin_window():
        return
    visible = tree.get_visible_range()
    if not visible:
        return
    viewport = native_bounds(tree.get_bin_window(), window)
    first, last = visible
    path = first.copy()
    selection = tree.get_selection()
    cursor = tree.get_cursor()[0]
    cells = [cell for column in tree.get_columns() if column.get_visible()
             for cell in column.get_cells() if cell.get_visible()]
    while True:
        area = tree.get_background_area(path, None)
        states = []
        if selection.path_is_selected(path):
            states.append("selected")
        if tree.has_focus() and cursor == path:
            states.append("focused")
        if cell_backdrop(tree, cells, states):
            states.append("inactive")
        rect = [viewport[0], viewport[1] + area.y, viewport[2], area.height]
        item = record(rect, viewport, states, "GtkTreeViewRow")
        if item:
            yield path, item, viewport
        if path.compare(last) >= 0:
            break
        if tree.row_expanded(path):
            path.down()
        else:
            model = tree.get_model()
            while path.get_depth() > 1 and not model.iter_next(model.get_iter(path)):
                path.up()
            path.next()


def snapshot(app):
    owner, objects = app.objects()
    # GtkStack 切页后至首次分配前，已映射的控件仍可能只有 1×1 的占位矩形。
    if "nav.general" in objects and app.prefs.root.get_allocated_width() <= 1:
        return
    window = owner
    combo = objects.get("protocol")
    if combo and combo.props.popup_shown:
        for menu in Gtk.Menu.get_for_attach_widget(combo) or []:
            if menu.get_mapped():
                objects["protocolMenu"] = menu
    for key, widget in objects.items():
        if (isinstance(widget, Gtk.Menu) or key == "tooltip") and widget.get_mapped():
            window = widget.get_toplevel()
    if not window.get_mapped():
        return
    surface = window.get_window()
    if not surface or surface.get_width() <= 1 or surface.get_height() <= 1:
        return
    frame = [0, 0, surface.get_width(), surface.get_height()]
    focus = window.get_focus()
    records = {}
    for name, widget in objects.items():
        item = describe(widget, window, frame, focus)
        if item:
            records[name] = item
    if window == app.window:
        app.pages[app.current].collect(window, records)
    if not records:
        return
    focused = None
    while focus:
        focused = next((key for key in records if objects.get(key) == focus), None)
        if focused or focus == window:
            break
        focus = focus.get_parent()
    context = window.get_style_context()
    marker, _ = context.lookup_color("tb_tab_checked_active")
    load = dict(gtkVersion=f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}",
                adwVersion=None, theme=window.get_settings().props.gtk_theme_name, marker=marker,
                direction=window.get_direction().value_nick, windowType=window.__gtype__.name)
    info = dict(title=window.get_title() or app.data["title"], width=frame[2], height=frame[3],
                scale=surface.get_scale_factor(), xid=surface.get_xid() if isinstance(surface, GdkX11.X11Window) else 0)
    # 独立菜单抓取输入期间，GTK 3 可暂时取消所属窗口的活动状态。
    grab = Gtk.grab_get_current()
    active = window.is_active() or owner.is_active() or (
        isinstance(grab, Gtk.Menu) and grab.get_toplevel() == window)
    values = app.values()
    if objects.get("chooser") == window and "chooser" in records:
        parts = gtk_parts(window, Gtk, descend, lambda w: describe(w, window, frame, None))
        # GTK 可能先映射 1×1 的占位行，再分配目录项。持续缺项仍需上报。
        if parts.get("firstRow", {}).get("pending"):
            if not hasattr(app, "chooser_deadline"):
                app.chooser_deadline = time.monotonic() + 1
            if time.monotonic() < app.chooser_deadline:
                return
        values["chooserParts"] = parts
    elif hasattr(app, "chooser_deadline"):
        del app.chooser_deadline
    if window == app.window and "sidebar" in records:
        values["pageLinks"] = {key: item.get("clip", item["rect"]) for key, row in app.links.items()
                               if (item := describe(row, window, frame, None))}
    return dict(version=1, status="ready", framework="gtk3", layout=app.options.layout,
                page=app.current, active=active, focus=focused, window=info, objects=records,
                values=values, load=load, pid=os.getpid())


def update(app):
    if app.window.get_mapped():
        app.resize()
        # 切换分栏会安排下一轮分配。同一帧内的定时器与事件回调仍会读到旧命中区。
        if app.resize_frame is not None:
            if app.window.get_frame_clock().get_frame_counter() == app.resize_frame:
                return True
            app.resize_frame = None
        state = snapshot(app)
        if state and state != app.previous:
            app.previous = state
            app.seq += 1
            write_state(app.options.state, dict(state, seq=app.seq))
    return True
