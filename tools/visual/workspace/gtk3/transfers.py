# SPDX-License-Identifier: GPL-3.0-or-later
"""GtkTreeView 的筛选模型、排序列、原生多选和详情面板。"""
from observe import bounds, cell_backdrop, native_bounds, record, tree_rows
from ui import Gdk, Gtk, H, V, Page, Pango, box, column, label, scroll

STATUS = {"running": "传输中", "paused": "已暂停", "done": "已完成"}


class Transfers(Page):
    def __init__(self, app):
        super().__init__(app)
        self.category = "all"
        self.moved = {}
        self.narrow_detail = False
        self.search = self.add("search", Gtk.SearchEntry(placeholder_text="搜索传输", hexpand=True))
        self.search.connect("changed", lambda *_: self.refresh())
        self.empty = self.add("emptyResult", Gtk.Label(label=self.data["controls"]["empty"]))
        self.pause = self.btn("pause", "暂停", lambda: self.change_status("paused"))
        self.resume = self.btn("resume", "续传", lambda: self.change_status("running"))
        self.undo = self.btn("undo", "撤销", self.restore)
        self.undo.set_sensitive(False)
        self.store = Gtk.ListStore(str, str, int, int, str)
        self.rows = {r["id"]: r for r in self.data["transfers"]}
        for key, row in self.rows.items():
            self.store.append([key, row["name"], row["progress"], row["sizeMiB"], STATUS[row["status"]]])
        self.filtered = self.store.filter_new()
        self.filtered.set_visible_func(self.accept)
        self.sorted = Gtk.TreeModelSort(model=self.filtered)
        self.table = self.add("list", Gtk.TreeView(model=self.sorted, enable_search=False))
        self.table.set_grid_lines(Gtk.TreeViewGridLines.NONE if app.modern else Gtk.TreeViewGridLines.BOTH)
        self.selection = self.table.get_selection()
        self.selection.set_mode(Gtk.SelectionMode.MULTIPLE)
        self.table.connect("row-activated", self.activate)
        self.table.connect("button-press-event", self.context_at)
        self.table.connect("popup-menu", self.context_key)
        self.under_pointer = self.pressed = None
        self.table.connect("motion-notify-event", self.hover)
        self.table.connect("leave-notify-event", self.clear_hover)
        self.table.connect("button-release-event", self.release)
        # 列顺序与模型字段独立，大小和进度仍按数值排序。
        for index, title in ((1, "名称"), (3, "大小"), (2, "进度"), (4, "状态")):
            if app.modern and index == 3:
                continue
            if index == 2:
                cell = Gtk.CellRendererProgress()
                col = Gtk.TreeViewColumn(title, cell, value=index)
                col.set_cell_data_func(cell, self.format_number, (index, "%"))
                self.progress = col
            else:
                cell = Gtk.CellRendererText()
                if index == 1:
                    cell.set_property("ellipsize", Pango.EllipsizeMode.END)
                col = Gtk.TreeViewColumn(title, cell, text=index)
                if index == 3:
                    col.set_cell_data_func(cell, self.format_number, (index, " MiB"))
            col.set_sort_column_id(index)
            col.set_resizable(True)
            col.set_expand(index in (1, 2))
            self.table.append_column(col)
        self.title_column = self.table.get_column(0)
        self.add("sortName", self.title_column.get_button())
        self.viewport = scroll(self.table)
        self.content = column(box(self.search, self.pause, self.resume, self.undo, style="toolbar"),
                              self.empty, self.viewport, hexpand=True)
        self.title = label("未选择传输")
        self.info = label()
        self.log = label()
        self.tabs = self.add("details", Gtk.Notebook())
        self.tabs.append_page(scroll(column(self.title, self.info)), self.add("summary", Gtk.Label(label="概览")))
        self.tabs.append_page(scroll(self.log), self.add("history", Gtk.Label(label="历史")))
        self.root = Gtk.Paned(orientation=H if app.modern else V, vexpand=True, hexpand=True)
        self.root.pack1(self.content, True, False)
        self.root.pack2(self.tabs, True, True)
        self.context = self.add("context", Gtk.Popover.new(self.table))
        self.context.get_style_context().add_class("menu")
        work = self.btn("moveWork", "移到工作", lambda: self.move("work"))
        personal = Gtk.Button(label="移到个人")
        personal.connect("clicked", lambda *_: self.move("personal"))
        self.context.add(column(work, personal))
        self.context.get_child().show_all()
        self.context.connect("closed", lambda *_: self.table.grab_focus())
        self.hidden_selection = set()
        self.selection_signal = self.selection.connect("changed", self.selection_changed)

    def accept(self, model, it, _):
        row = self.rows[model[it][0]]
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
            self.filtered.refilter()
            for row in self.sorted:
                if row[0] in selected:
                    self.selection.select_path(row.path)
                    selected.remove(row[0])
        self.hidden_selection = selected
        self.empty.set_visible(not len(self.filtered))
        self.changed()

    def selected(self, *, include_hidden=False):
        """默认只操作原生可见选区。筛选前的标识仅供恢复选区和读取完整选区时使用。"""
        model, paths = self.selection.get_selected_rows()
        keys = {model[path][0] for path in paths}
        if include_hidden:
            keys.update(self.hidden_selection)
        return [row for key, row in self.rows.items() if key in keys]

    def changed(self):
        rows = self.selected()
        self.pause.set_sensitive(any(row["status"] == "running" for row in rows))
        self.resume.set_sensitive(any(row["status"] == "paused" for row in rows))
        self.title.set_label(rows[0]["name"] if rows else "未选择传输")
        self.info.set_label(f'{len(rows)} 项，合计 {sum(row["sizeMiB"] for row in rows)} MiB')
        self.log.set_label("\n".join(STATUS[row["status"]] + "  " + row["name"] for row in rows))
        self.app.update_status(len(rows))

    def activate(self, table, path, col):
        if self.app.modern and self.app.narrow:
            self.narrow_detail = True
            self.resize(True)

    def resize(self, narrow):
        single = self.app.modern and narrow
        self.table.set_activate_on_single_click(single)
        self.content.set_visible(not single or not self.narrow_detail)
        self.tabs.set_visible(not single or self.narrow_detail)
        if self.app.modern:
            self.app.back.set_visible(single and self.narrow_detail)

    def hover(self, table, event):
        hit = table.get_path_at_pos(int(event.x), int(event.y))
        self.under_pointer = self.sorted[hit[0]][0] if hit else None

    def clear_hover(self, *_):
        self.under_pointer = None

    def release(self, *_):
        self.pressed = None

    def context_at(self, table, event):
        if event.window != table.get_bin_window():
            return False
        self.hover(table, event)
        if event.button == 1:
            self.pressed = self.under_pointer
        if event.button == 3:
            hit = table.get_path_at_pos(int(event.x), int(event.y))
            if hit:
                self.popup(hit[0], int(event.x), int(event.y))
                return True
        return False

    def context_key(self, table):
        path, col = table.get_cursor()
        if path is not None:
            rect = table.get_cell_area(path, col)
            self.popup(path, rect.x, rect.y)
            return True
        return False

    def popup(self, path, x, y):
        if not self.selection.path_is_selected(path):
            self.selection.unselect_all()
            self.selection.select_path(path)
        point = Gdk.Rectangle()
        point.x, point.y = self.table.convert_bin_window_to_widget_coords(x, y)
        point.width = point.height = 1
        self.context.set_pointing_to(point)
        self.context.popup()

    def move(self, category):
        self.context.popdown()
        rows = self.selected()
        self.moved = {row["id"]: row["category"] for row in rows}
        for row in rows:
            row["category"] = category
        self.undo.set_sensitive(bool(self.moved))
        self.refresh()

    def restore(self):
        for key, category in self.moved.items():
            self.rows[key]["category"] = category
        self.moved.clear()
        self.undo.set_sensitive(False)
        self.refresh()

    def change_status(self, status):
        for row in self.selected():
            if row["status"] != "done":
                row["status"] = status
        for entry in self.store:
            value = STATUS[self.rows[entry[0]]["status"]]
            if entry[4] != value:
                entry[4] = value
        self.changed()

    def build_tree(self):
        model = Gtk.TreeStore(str, str)
        parent = None
        for category in self.data["categories"]:
            node = model.append(parent, [category["id"], category["name"]])
            if parent is None:
                parent = node
        self.tree = Gtk.TreeView(model=model, headers_visible=False, vexpand=True)
        self.tree.get_style_context().add_class("sidebar")
        self.tree.append_column(Gtk.TreeViewColumn("传输分类", Gtk.CellRendererText(), text=1))
        self.tree.expand_all()
        self.tree.get_selection().connect("changed", self.filter_category)
        return self.tree

    def filter_category(self, selection):
        model, it = selection.get_selected()
        if it:
            self.category = model[it][0]
            self.refresh()

    def collect(self, window, records):
        if not self.app.modern:
            for path, item, _ in tree_rows(self.tree, window):
                records["category." + self.tree.get_model()[path][0]] = item
        progress_cells = [cell for cell in self.progress.get_cells() if cell.get_visible()]
        for path, item, view in tree_rows(self.table, window):
            key = self.sorted[path][0]
            extra = []
            if key == self.under_pointer:
                extra.append("hover")
                if key == self.pressed:
                    extra.append("pressed")
            if extra:
                if item["states"] == ["normal"]:
                    item["states"] = []
                if "selected" in item["states"]:
                    item["states"].extend("selected-" + state for state in extra)
                item["states"].extend(extra)
            records["row." + key] = item
            p = self.table.get_cell_area(path, self.progress)
            geo = [view[0] + p.x, view[1] + p.y, p.width, p.height]
            states = ["inactive"] if cell_backdrop(self.table, progress_cells, item["states"]) else []
            progress = record(geo, view, states, "GtkCellRendererProgress")
            if progress:
                progress["value"] = self.sorted[path][2]
                records["progress." + key] = progress
        if "sortName" in records:
            header = records["sortName"]
            x, y, w, h = header["rect"]
            hit = x + .5 if self.table.get_direction() == Gtk.TextDirection.RTL else x + w - .5
            records["columnGrip"] = dict(header, hit=[hit, y + h / 2])
        if not self.app.modern and self.root.get_mapped():
            handle = self.root.get_handle_window()
            if handle:
                grip = record(native_bounds(handle, window), bounds(self.root, window), [], "GtkPanedHandle")
                if grip:
                    records["splitter"] = grip

    @staticmethod
    def format_number(column, cell, model, iterator, field):
        index, suffix = field
        cell.set_property("text", f"{model[iterator][index]}{suffix}")

    def values(self):
        rows = self.selected(include_hidden=True)
        active = next((row for row in rows if row["id"] not in self.hidden_selection), None)
        headers = [col.get_title() for col in self.table.get_columns() if col.get_visible()]
        values = dict(transferColumns=headers, filter=self.search.get_text(),
                      selected=[row["id"] for row in rows],
                      scroll=self.table.get_visible_rect().y, scrollRaw=self.viewport.get_vadjustment().get_value(),
                      filterCategory=self.category,
                      detail="history" if self.tabs.get_current_page() == 1 else "summary")
        if active:
            values.update(category=active["category"], transferStatus=active["status"])
        return values
