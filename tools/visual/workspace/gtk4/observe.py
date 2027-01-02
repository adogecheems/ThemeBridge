# SPDX-License-Identifier: GPL-3.0-or-later
"""由当前窗口、弹出层及其控件的实际分配与状态生成只读快照。"""
import os
import time

from tools.visual.workspace.chooser import gtk_parts
from tools.visual.workspace.spec.validate import write_state
from ui import GdkX11, Gtk, Pango, descend


def version(module):
    return ".".join(str(part()) for part in (module.get_major_version, module.get_minor_version,
                                               module.get_micro_version))


def bounds(widget, root):
    ok, area = widget.compute_bounds(root)
    if not ok or area.get_width() <= 0 or area.get_height() <= 0:
        return None
    # compute_bounds 以原生控件的内容原点为基准。客户区还包含窗口和浮层的外框。
    dx, dy = root.get_surface_transform()
    return [area.get_x() + dx, area.get_y() + dy, area.get_width(), area.get_height()]


def clip(rect, outer):
    x, y, w, h = rect
    left, top, width, height = outer
    end = min(x + w, left + width)
    bottom = min(y + h, top + height)
    x, y = max(x, left), max(y, top)
    return [x, y, end - x, bottom - y] if end > x and bottom > y else None


def describe(widget, root, frame, focus):
    if not widget.get_mapped() or widget.get_native() != root:
        return None
    rect = bounds(widget, root)
    if not rect:
        return None
    visible = clip(rect, frame)
    parent = None if widget == root else widget.get_parent()
    while visible and parent and parent != root:
        if isinstance(parent, Gtk.ScrolledWindow) or parent.get_overflow() == Gtk.Overflow.HIDDEN:
            viewport = bounds(parent, root)
            if viewport:
                visible = clip(visible, viewport)
        parent = parent.get_parent()
    if not visible:
        return None
    flags = widget.get_state_flags()
    states = []
    for name, flag in (("hover", Gtk.StateFlags.PRELIGHT), ("pressed", Gtk.StateFlags.ACTIVE),
                       ("inactive", Gtk.StateFlags.BACKDROP), ("partial", Gtk.StateFlags.INCONSISTENT)):
        if flags & flag:
            states.append(name)
    if flags & (Gtk.StateFlags.SELECTED | Gtk.StateFlags.CHECKED):
        states.append("selected")
        states += ["selected-" + name for name in ("hover", "pressed") if name in states]
    if focus and (focus == widget or focus.is_ancestor(widget)):
        states.append("focused")
    if isinstance(widget, Gtk.TextView) and not widget.get_editable():
        states.append("readonly")
    if not widget.is_sensitive():
        states.append("disabled")
    if isinstance(widget, Gtk.Editable):
        if not widget.get_editable():
            states.append("readonly")
        if widget.get_selection_bounds():
            states.append("selection")
    if isinstance(widget, Gtk.TextView) and widget.get_buffer().get_has_selection():
        states.append("selection")
    if isinstance(widget, Gtk.Spinner) and widget.get_spinning():
        states.append("loading")
    record = dict(rect=rect, states=states or ["normal"], type=widget.__gtype__.name)
    if "focused" in states:
        record["focusVisible"] = focus.has_visible_focus()
    if rect != visible:
        record["clip"] = visible
    if isinstance(widget, (Gtk.Button, Gtk.CheckButton, Gtk.ListBoxRow)):
        for child in descend(widget):
            if not child.get_mapped() or child.get_native() != root:
                continue
            key = "icon" if isinstance(child, Gtk.Image) else "text" if isinstance(child, Gtk.Label) else None
            if key and key not in record and (part := bounds(child, root)):
                record[key] = part
                if key == "text":
                    _, offset = child.get_layout_offsets()
                    record["baseline"] = part[1] + offset + child.get_layout().get_baseline() / Pango.SCALE
    return record


def snapshot(app):
    window, objects = app.objects()
    if not window.get_mapped():
        return
    focus = window.get_focus()
    native = window
    for widget in objects.values():
        if isinstance(widget, Gtk.Popover) and widget.get_mapped():
            native = widget
    tip = objects.get("tooltip")
    if tip and tip.get_mapped() and tip.get_native():
        native = tip.get_native()
    surface = native.get_surface()
    if not surface or surface.get_width() <= 1 or surface.get_height() <= 1:
        return
    frame = [0, 0, surface.get_width(), surface.get_height()]
    records = {}
    for name, widget in objects.items():
        if record := describe(widget, native, frame, focus):
            if name == "group" and isinstance(widget, Gtk.ListBox):
                # 标题与列表是同级控件。保留两者的实际分配，不改变列表命中和可见性。
                title = widget.get_prev_sibling()
                if isinstance(title, Gtk.Label) and title.has_css_class("heading"):
                    heading = describe(title, native, frame, focus)
                    if heading:
                        record["headingRect"] = heading["rect"]
                        if "clip" in heading:
                            record["headingClip"] = heading["clip"]
            if name == "expand" and app.adw and isinstance(widget, app.adw.ExpanderRow):
                # 展开后整行还包含嵌套的发送与开关。只在实际标题行内点击。
                row = next((child for child in descend(widget) if isinstance(child, app.adw.ActionRow)
                            and child.has_css_class("header") and child.get_mapped()), None)
                header = describe(row, native, frame, None) if row else None
                if not header:
                    continue
                x, y, width, height = header.get("clip", header["rect"])
                record["hit"] = [x + width / 2, y + height / 2]
                record["headerRect"] = header["rect"]
            if name == "columnGrip":
                # GTK 将列宽拖拽交给标题末端。保留标题实际分配，单独给出边缘命中点。
                x, y, width, height = record["rect"]
                end = x if widget.get_direction() == Gtk.TextDirection.RTL else x + width
                hit = end + .5 if end == x else end - .5
                left, _, span, _ = record.get("clip", record["rect"])
                if not left <= hit < left + span:
                    continue
                record["hit"] = [hit, y + height / 2]
            records[name] = record
    if not records:
        return
    focused = None
    while focus:
        focused = next((name for name in records if objects[name] == focus), None)
        if focused or focus == native:
            break
        focus = focus.get_parent()
    context = window.get_style_context()
    found, color = context.lookup_color("tb_profile_loaded")
    marker = found and [round(getattr(color, channel) * 255) for channel in ("red", "green", "blue")] == [1, 2, 3]
    xid = surface.get_xid() if isinstance(surface, GdkX11.X11Surface) else 0
    info = dict(title=window.get_title() or app.data["title"], width=frame[2], height=frame[3],
                scale=surface.get_scale_factor(), xid=xid, pid=os.getpid(),
                surfaceOffset=list(native.get_surface_transform()))
    load = dict(gtkVersion=version(Gtk), adwVersion=version(app.adw) if app.adw else None,
                theme=window.get_settings().get_property("gtk-theme-name"), marker=marker,
                windowType=window.__gtype__.name, direction=window.get_direction().value_nick)
    values = app.values()
    if objects.get("chooser") == native and "chooser" in records:
        parts = gtk_parts(window, Gtk, descend, lambda w: describe(w, native, frame, None))
        # GTK 可能先映射 1×1 的占位行，再分配目录项。持续缺项仍需上报。
        if parts.get("firstRow", {}).get("pending"):
            if not hasattr(app, "chooser_deadline"):
                app.chooser_deadline = time.monotonic() + 1
            if time.monotonic() < app.chooser_deadline:
                return
        values["chooserParts"] = parts
    elif hasattr(app, "chooser_deadline"):
        del app.chooser_deadline
    if native == app.window and "sidebar" in records:
        values["pageLinks"] = {key: item.get("clip", item["rect"]) for key, row in app.links.items()
                               if (item := describe(row, native, frame, None))}
    return dict(version=1, status="ready", framework=app.options.framework, layout=app.options.layout,
                page=app.current, active=window.is_active(), focus=focused, window=info, objects=records,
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
