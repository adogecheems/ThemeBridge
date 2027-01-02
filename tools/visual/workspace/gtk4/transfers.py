# SPDX-License-Identifier: GPL-3.0-or-later
"""传输列表的筛选、排序和多选使用 GTK 模型。记录标识与可见行号分离。"""
from ui import Gdk, Gio, GLib, GObject, Gtk, H, V, Page, box, column, descend, label, scroll

STATUS = {"running": "传输中", "paused": "已暂停", "done": "已完成"}


class Transfer(GObject.Object):
    def __init__(self, record):
        super().__init__()
        self.data = record


class Transfers(Page):
    def __init__(self, app):
        super().__init__(app)
        self.category = "all"
        self.last_move = {}
        self.narrow_detail = False
        self.search = self.add("search", Gtk.SearchEntry(placeholder_text="搜索传输", hexpand=True))
        self.search.connect("changed", lambda *_: self.refresh())
        self.empty = self.add("emptyResult", Gtk.Label(label=self.data["controls"]["empty"], visible=False))
        self.pause = self.btn("pause", "暂停", lambda: self.change_status("paused"))
        self.resume = self.btn("resume", "续传", lambda: self.change_status("running"))
        self.undo = self.btn("undo", "撤销", self.restore)
        self.undo.set_sensitive(False)
        self.store = Gio.ListStore.new(Transfer)
        for item in self.data["transfers"]:
            self.store.append(Transfer(item))
        self.filter = Gtk.CustomFilter.new(self.accept)
        self.filtered = Gtk.FilterListModel(model=self.store, filter=self.filter)
        self.sorted = Gtk.SortListModel(model=self.filtered)
        self.selection = Gtk.MultiSelection(model=self.sorted)
        self.table = self.add("list", Gtk.ColumnView(model=self.selection, vexpand=True))
        self.table.set_show_column_separators(not app.modern)
        self.table.set_show_row_separators(not app.modern)
        self.table.connect("activate", self.activate)
        self.cells = {}
        fields = [("name", "名称"), ("progress", "进度"), ("status", "状态")]
        if not app.modern:
            fields.insert(1, ("sizeMiB", "大小"))
        for name, title in fields:
            factory = Gtk.SignalListItemFactory()
            factory.connect("setup", self.make_cell, name)
            factory.connect("bind", self.bind, name)
            factory.connect("unbind", self.unbind, name)
            field = Gtk.ColumnViewColumn(title=title, factory=factory, expand=name in ("name", "progress"), resizable=True)
            # 手动拖过的列沿用用户指定的宽度，余下空间交给其他可伸展列。
            if field.get_expand():
                field.connect("notify::fixed-width", self.adjust_expand)
            field.set_sorter(Gtk.CustomSorter.new(self.compare, name))
            self.table.append_column(field)
        self.sorted.set_sorter(self.table.get_sorter())
        self.hidden_selection = set()
        self.selection_signal = self.selection.connect("selection-changed", self.selection_changed)
        self.viewport = scroll(self.table)
        self.tools = box(self.search, self.pause, self.resume, self.undo, style="toolbar")
        self.content = column(self.tools, self.empty, self.viewport, hexpand=True)
        self.title = label("未选择传输")
        self.info = label()
        self.log = label()
        self.tabs = Gtk.Stack()
        self.tabs.add_named(column(self.title, self.info), "summary")
        self.tabs.add_named(self.log, "history")
        self.summary = self.btn("summary", "概要", lambda: self.tab("summary"), toggle=True)
        self.history = self.btn("history", "历史", lambda: self.tab("history"), toggle=True)
        self.history.set_group(self.summary)
        self.summary.set_active(True)
        self.details = app.add("details", column(box(self.summary, self.history, style="linked"),
                                                 scroll(self.tabs), hexpand=True))
        self.split = Gtk.Paned(orientation=H if app.modern else V, vexpand=True, hexpand=True)
        self.split.set_start_child(self.content)
        self.split.set_end_child(self.details)
        if not app.modern:
            handle = next((w for w in descend(self.split) if w.get_css_name() == "separator"
                           and w.get_parent() == self.split), None)
            if handle:
                app.add("splitter", handle)
        self.root = self.split
        self.context = self.add("context", Gtk.Popover())
        self.context.set_parent(self.table)
        self.context.set_child(self.btn("moveWork", "移到工作", self.move))
        self.context.add_css_class("menu")
        self.context.connect("closed", lambda *_: self.table.grab_focus())
        self.changed()

    @staticmethod
    def adjust_expand(field, _):
        field.set_expand(field.get_fixed_width() < 0)

    def tab(self, name):
        self.tabs.set_visible_child_name(name)

    def make_cell(self, factory, item, name):
        if name == "progress":
            child = Gtk.ProgressBar(show_text=True, valign=Gtk.Align.CENTER)
        elif name == "name":
            child = label()
        else:
            child = Gtk.Label()
        item.set_child(child)
        gesture = Gtk.GestureClick(button=3)
        gesture.connect("pressed", self.context_at, item)
        child.add_controller(gesture)

    def context_at(self, gesture, count, x, y, item):
        pos = item.get_position()
        if not self.selection.is_selected(pos):
            self.selection.select_item(pos, True)
        coords = item.get_child().translate_coordinates(self.table, x, y)
        if coords:
            left, top = coords
            point = Gdk.Rectangle()
            point.x, point.y, point.width, point.height = int(left), int(top), 1, 1
            self.context.set_pointing_to(point)
            self.context.popup()

    def bind(self, factory, item, name):
        record = item.get_item().data
        child = item.get_child()
        self.cells[(record["id"], name)] = child
        if name == "name":
            child.set_label(record["name"])
            child.set_tooltip_text(record["name"])
        elif name == "status":
            child.set_label(STATUS[record["status"]])
        elif name == "sizeMiB":
            child.set_label(f'{record["sizeMiB"]} MiB')
        else:
            child.set_fraction(record["progress"] / 100)
            child.set_text(f'{record["progress"]}%')

    def unbind(self, factory, item, name):
        self.cells.pop((item.get_item().data["id"], name), None)

    def visible_objects(self):
        result = dict(self.widgets)
        for (key, name), widget in self.cells.items():
            if not widget.get_mapped():
                continue
            if name == "name":
                parent = widget.get_parent()
                while parent and parent.get_css_name() != "row":
                    parent = parent.get_parent()
                if parent:
                    result["row." + key] = parent
            if name == "progress":
                result["progress." + key] = widget
        title = next((w for w in descend(self.table) if w.get_css_name() == "button"
                      and w.__gtype__.name == "GtkColumnViewTitle"), None)
        if title:
            result["sortName"] = result["columnGrip"] = title
        return result

    @staticmethod
    def compare(a, b, key):
        x, y = a.data[key], b.data[key]
        if isinstance(x, str):
            return GLib.utf8_collate(x, y)
        return (x > y) - (x < y)

    def accept(self, item):
        row = item.data
        return ((self.category == "all" or self.category == row["category"])
                and self.search.get_text().casefold() in row["name"].casefold())

    def selection_changed(self, *_):
        # 用户重新选择时，以原生选区为准，避免把筛选前的隐藏项目并入新操作。
        self.hidden_selection.clear()
        self.changed()

    def refresh(self):
        # 筛选会移除原生模型中的行。按稳定标识恢复重现的项目，行号可能已随排序改变。
        selected = {row["id"] for row in self.selected(include_hidden=True)}
        with self.selection.handler_block(self.selection_signal):
            self.filter.changed(Gtk.FilterChange.DIFFERENT)
            for pos, item in enumerate(self.sorted):
                key = item.data["id"]
                if key in selected:
                    self.selection.select_item(pos, False)
                    selected.remove(key)
        self.hidden_selection = selected
        self.empty.set_visible(not self.filtered.get_n_items())
        self.changed()

    def selected(self, *, include_hidden=False):
        """默认只操作原生可见选区。筛选前的标识仅供恢复选区和读取完整选区时使用。"""
        selected = {item.data["id"] for pos, item in enumerate(self.sorted) if self.selection.is_selected(pos)}
        if include_hidden:
            selected.update(self.hidden_selection)
        return [row for row in self.data["transfers"] if row["id"] in selected]

    def changed(self):
        rows = self.selected()
        self.pause.set_sensitive(any(row["status"] == "running" for row in rows))
        self.resume.set_sensitive(any(row["status"] == "paused" for row in rows))
        self.title.set_label(rows[0]["name"] if rows else "未选择传输")
        self.info.set_label(f'{len(rows)} 项，合计 {sum(row["sizeMiB"] for row in rows)} MiB')
        self.log.set_label("\n".join(STATUS[row["status"]] + "  " + row["name"] for row in rows))
        self.app.update_status(len(rows))

    def activate(self, table, pos):
        self.selection.select_item(pos, True)
        self.narrow_detail = True
        self.resize(self.app.narrow)

    def resize(self, narrow):
        single = self.app.modern and narrow
        self.content.set_visible(not single or not self.narrow_detail)
        self.details.set_visible(not single or self.narrow_detail)
        if self.app.modern:
            self.app.back.set_visible(single and self.narrow_detail)

    def move(self):
        self.context.popdown()
        rows = self.selected()
        self.last_move = {row["id"]: row["category"] for row in rows}
        for row in rows:
            row["category"] = "work"
        self.undo.set_sensitive(bool(self.last_move))
        self.refresh()

    def restore(self):
        for row in self.data["transfers"]:
            if row["id"] in self.last_move:
                row["category"] = self.last_move[row["id"]]
        self.last_move.clear()
        self.undo.set_sensitive(False)
        self.refresh()

    def change_status(self, status):
        for row in self.selected():
            if row["status"] != "done":
                row["status"] = status
                widget = self.cells.get((row["id"], "status"))
                if widget:
                    widget.set_label(STATUS[status])
        self.changed()

    def values(self):
        rows = self.selected(include_hidden=True)
        active = next((row for row in rows if row["id"] not in self.hidden_selection), None)
        # ColumnView 重排时按逻辑像素定位行。原始调整值同时保存，以便复核小数差异。
        offset = max(0, self.viewport.get_vadjustment().get_value())
        headers = [field.get_title() for field in self.table.get_columns() if field.get_visible()]
        values = dict(transferColumns=headers, filter=self.search.get_text(),
                      selected=[row["id"] for row in rows],
                      scroll=round(offset), scrollRaw=offset,
                      detail=self.tabs.get_visible_child_name())
        if active:
            values.update(category=active["category"], transferStatus=active["status"])
        return values
