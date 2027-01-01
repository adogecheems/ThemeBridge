# SPDX-License-Identifier: GPL-3.0-or-later
"""GTK 4 表格保留原生抓手与最小宽度，用拖动增量计算整数列宽。"""
from math import isclose, isfinite

from gi.repository import GObject, Gtk

_hook = None
_active = {}


def _target(header, x):
    view = header.get_parent()
    if not isinstance(view, Gtk.ColumnView) or header.get_css_name() != "header" or not isfinite(x):
        return None
    visible = [c for c in view.get_columns() if c.get_visible()]
    titles = []
    item = header.get_first_child()
    while item:
        if item.get_mapped():
            titles.append(item)
        item = item.get_next_sibling()
    if len(visible) != len(titles):
        return None
    rtl = header.get_direction() == Gtk.TextDirection.RTL
    candidates = []
    for field, title in zip(visible, titles):
        if not field.get_resizable():
            continue
        valid, box = title.compute_bounds(header)
        if not valid or box.get_width() <= 0:
            continue
        edge = box.get_x() + (0 if rtl else box.get_width())
        candidates.append((abs(edge - x), field, title, round(box.get_width())))
    if not candidates:
        return None
    distance, field, title, width = min(candidates, key=lambda c: c[0])
    # 仅在分隔线附近观察。GTK 仍负责辨认抓手、排序和拖动开始条件。
    if distance > header.get_settings().get_property("gtk-dnd-drag-threshold"):
        return None
    return field, title, width, -1 if rtl else 1


class Resize:
    def __init__(self, drag, field, title, width, direction):
        self.field = field
        self.title = title
        self.width = width
        self.direction = direction
        self.saved = field.get_fixed_width(), field.get_expand()
        self.last = None
        self.parent = field.get_column_view()
        self.header = drag.get_widget()
        self.native = self.header.get_native()
        self.initial_x = self.header.compute_bounds(self.native)[1].get_x()
        self.scroll = self.parent.get_hadjustment()
        self.offset = self.scroll.get_value() if self.scroll else 0
        self.handlers = [drag.connect_after("drag-update", self.update),
                         drag.connect_after("drag-end", self.finish),
                         drag.connect("cancel", self.cancel)]

    def update(self, drag, dx, dy):
        field = self.field
        header = drag.get_widget()
        if (not header or not field.get_resizable() or not field.get_visible() or not self.title.get_mapped()
                or self.title.get_parent() != header or field.get_column_view() != self.parent
                or self.parent.get_hadjustment() != self.scroll or not isfinite(dx)
                or header != self.header or header.get_native() != self.native
                or (self.scroll and not isclose(self.scroll.get_value(), self.offset))):
            self.finish(drag)
            return
        # GtkColumnView 把经过嵌套变换的坐标截断为整数。例如 x=410 可回读为
        # 409.99997。用按下时的实际分配和手势相对位移重建宽度，避免逐帧累积误差。
        actual = field.get_fixed_width()
        # 列的自然宽度之和超过视口时，GTK 会在右起布局中移动整个表头。
        # 将偏移换回同一原生窗口的坐标系，避免扩展列耗尽余量后累积局部位移。
        valid, box = header.compute_bounds(self.native)
        if not valid:
            self.finish(drag)
            return
        request = self.width + self.direction * (dx + box.get_x() - self.initial_x)
        if actual < 0 or (actual == self.saved[0] and self.last is None):
            return
        minimum = self.title.measure(Gtk.Orientation.HORIZONTAL, -1).minimum
        # 仅接管同一逻辑像素内的舍入。限位、滚动、应用自定约束均沿用控件结果。
        logical = round(request)
        if request < minimum or abs(actual - logical) > 1:
            return
        if logical != actual:
            field.set_fixed_width(logical)
        self.last = logical

    def finish(self, drag, *_):
        for token in self.handlers:
            drag.disconnect(token)
        self.handlers.clear()
        _active.pop(drag, None)

    def cancel(self, drag, *_):
        self.finish(drag)
        if (self.last is not None and self.field.get_column_view() == self.parent
                and self.field.get_fixed_width() == self.last):
            width, expand = self.saved
            self.field.set_fixed_width(width)
            self.field.set_expand(expand)


def _begin(drag, x, y):
    header = drag.get_widget()
    if header is not None and (target := _target(header, x)):
        if drag in _active:
            _active[drag].finish(drag)
        _active[drag] = Resize(drag, *target)
    return True


def install():
    """仅订阅已有手势，标题按下前保留应用的列宽和展开偏好。"""
    global _hook
    if _hook is None:
        if (Gtk.get_major_version() != 4 or not hasattr(Gtk, "ColumnView")
                or not hasattr(Gtk.Widget, "compute_bounds")):
            return False
        GObject.type_class_ref(Gtk.GestureDrag)
        _hook = GObject.add_emission_hook(Gtk.GestureDrag, "drag-begin", _begin)
    return bool(_hook)


def uninstall():
    global _hook
    if _hook is not None:
        GObject.remove_emission_hook(Gtk.GestureDrag, "drag-begin", _hook)
        _hook = None
    for drag, resize in tuple(_active.items()):
        resize.cancel(drag)
