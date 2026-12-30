# SPDX-License-Identifier: GPL-3.0-or-later
"""文件树和拖放只操作数据副本。文件对话框指向本轮临时样本。"""
from pathlib import Path

from tools.visual.workspace.filemodel import FileListing

from observe import tree_rows
from ui import Gdk, Gio, Gtk, Page, V, box, column, icon_image, key_handler, label, once, scroll


def populate_sample(folder, records):
    # 对话框只需要可选的目录和文件名。内容编辑、移动和重命名都保存在内存中。
    locations = {"home": folder}
    pending = list(records)
    while pending:
        before = len(pending)
        for row in pending.copy():
            name = row["name"]
            if Path(name).name != name or name in (".", ".."):
                raise ValueError("样本文件名必须是目录内的单个名称")
            if row["parent"] not in locations:
                continue
            path = locations[row["parent"]] / name
            if row["kind"] in ("folder", "locked"):
                path.mkdir()
                locations[row["id"]] = path
            else:
                path.touch(exist_ok=False)
            pending.remove(row)
        if len(pending) == before:
            raise ValueError("样本目录存在循环或无法解析")


def choose(app, page, key, trigger):
    folder = key == "pathDialog"
    parent = app.settings_window if app.current == "preferences" and not app.modern else app.window
    action = Gtk.FileChooserAction.SELECT_FOLDER if folder else Gtk.FileChooserAction.OPEN
    dialog = Gtk.FileChooserDialog(title="选择保存路径" if folder else "选择文件", action=action,
                                    modal=True, transient_for=parent)
    cancel = dialog.add_button("取消", Gtk.ResponseType.CANCEL)
    dialog.add_button("选择", Gtk.ResponseType.ACCEPT)
    dialog.set_default_response(Gtk.ResponseType.ACCEPT)
    dialog.set_current_folder(str(app.files))
    widgets = {key: dialog}
    if not folder:
        widgets["chooserCancel"] = cancel

    def respond(window, result):
        file = window.get_file()
        if result == Gtk.ResponseType.ACCEPT and file:
            root = Gio.File.new_for_path(str(app.files))
            if file.equal(root) or file.has_prefix(root):
                if folder:
                    page.path.set_text(file.get_basename())
                else:
                    page.chosen = file.get_basename()
            elif not folder:
                page.denied.set_visible(True)
        app.close_dialog(trigger)

    dialog.connect("response", respond)
    app.open_dialog(dialog, widgets)


class Files(FileListing, Page):
    def __init__(self, app):
        super().__init__(app)
        populate_sample(app.files, self.data["files"])
        self.files = {item["id"]: item for item in self.data["files"]}
        self.folder, self.view = "home", "list"
        self.chosen = ""
        self.home = self.btn("breadcrumb", "主目录", lambda: self.open("home"), icon="user-home-symbolic")
        self.location = label(hexpand=True)
        self.list_button = self.btn("fileList", "", lambda: self.set_view("list"),
                                    toggle=True, icon="view-list-symbolic")
        self.grid_button = self.btn("grid", "", lambda: self.set_view("grid"),
                                    toggle=True, icon="view-grid-symbolic")
        self.refreshing = False
        self.list_button.set_active(True)
        self.choose = self.btn("choose", "选择文件", lambda: choose(app, self, "chooser", self.choose))
        self.model = Gtk.TreeStore(str, str, bool, bool)
        self.branches = {}
        self.tree_signature = None
        self.tree = Gtk.TreeView(model=self.model, headers_visible=False)
        toggle = Gtk.CellRendererToggle()
        toggle.connect("toggled", self.toggle_tree)
        field = Gtk.TreeViewColumn("目录")
        field.pack_start(toggle, False)
        field.add_attribute(toggle, "active", 2)
        field.add_attribute(toggle, "inconsistent", 3)
        title = Gtk.CellRendererText()
        field.pack_start(title, True)
        field.add_attribute(title, "text", 1)
        self.tree.append_column(field)
        self.tree.connect("row-activated", lambda _, path, col: self.open(self.model[path][0]))
        self.drop_target(self.home, "home")
        self.browser = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
        self.browser.set_overlay_scrolling(False)
        self.add("scrollbar", self.browser.get_vscrollbar())
        self.denied = self.add("denied", label(self.data["errors"]["denied"], no_show_all=True))
        self.denied.get_style_context().add_class("error")
        self.details = label("选择文件查看详情")
        panels = Gtk.Paned(orientation=V)
        panels.pack1(self.browser, True, True)
        panels.pack2(scroll(self.details), True, True)
        self.root = column(box(self.home, self.location, box(self.list_button, self.grid_button, style="linked"),
                               self.choose, style="toolbar"), box(self.tree, panels), self.denied)
        self.refresh()

    def toggle_tree(self, renderer, path):
        self.toggle_branch(self.model[path][0])
        self.refresh()

    def update_checks(self):
        # 保留目录行和展开状态。清空 TreeStore 后，下一次布局前取不到实际行高。
        signature = [(r["id"], r["parent"]) for r in self.files.values() if r["kind"] in ("folder", "locked")]
        states = self.check_states()

        def values(key):
            title = "主目录" if key == "home" else self.files[key]["name"]
            return title, states[key] == 2, states[key] == 1

        def add(parent, key):
            node = self.branches[key] = self.model.append(parent, [key, *values(key)])
            for row in self.children(key):
                if row["kind"] in ("folder", "locked"):
                    add(node, row["id"])

        if self.tree_signature != signature:
            self.model.clear()
            self.branches.clear()
            add(None, "home")
            self.tree.expand_all()
            self.tree_signature = signature
        else:
            for key, node in self.branches.items():
                title, active, mixed = values(key)
                if self.model.get(node, 1, 2, 3) != (title, active, mixed):
                    self.model.set(node, 1, title, 2, active, 3, mixed)

    def collect(self, window, records):
        column = self.tree.get_column(0)
        renderer = column.get_cells()[0]
        for path, item, view in tree_rows(self.tree, window):
            key, _, checked, mixed = self.model[path]
            states = [flag for flag in item["states"] if flag == "inactive"]
            if mixed or checked:
                states.append("partial" if mixed else "selected")
            item["states"] = states or ["normal"]
            rect = self.tree.get_cell_area(path, column)
            offset, width = column.cell_get_position(renderer)
            item["hit"][0] = view[0] + rect.x + offset + width / 2
            records["tree" if key == "home" else "fileCheck." + key] = item

    def set_view(self, mode):
        if self.refreshing:
            return
        self.refreshing = True
        self.grid_button.set_active(mode == "grid")
        self.list_button.set_active(mode == "list")
        self.refreshing = False
        if mode != self.view:
            self.view = mode
            self.refresh()

    def activate(self, key):
        item = self.files[key]
        if item["kind"] == "locked":
            self.denied.set_visible(True)
        elif item["kind"] == "folder":
            self.open(key)
        else:
            self.app.show("editor")
            self.app.pages["editor"].select(self.files[key]["kind"])

    def open(self, key):
        if key != "home" and self.files[key]["kind"] == "locked":
            self.denied.set_visible(True)
            return
        # 从列表或面包屑进入其他目录时，不保留上次点击目录勾选框的行高亮。
        if key != self.folder and not self.tree.has_focus():
            self.tree.get_selection().unselect_all()
        self.folder = key
        self.refresh()

    def drop_target(self, target, folder):
        def drop(key):
            if key not in self.files or key == folder:
                return False
            if folder != "home" and self.files[folder]["kind"] == "locked":
                self.denied.set_visible(True)
                return False
            ancestor = folder
            while ancestor != "home":
                if key == ancestor:
                    return False
                ancestor = self.files[ancestor]["parent"]
            self.files[key]["parent"] = folder
            once(self.refresh)
            return True

        def receive(_, context, x, y, data, info, when):
            accepted = drop(data.get_text())
            Gtk.drag_finish(context, accepted, False, when)

        target.drag_dest_set(Gtk.DestDefaults.ALL, self.targets(), Gdk.DragAction.MOVE)
        target.connect("drag-data-received", receive)

    @staticmethod
    def targets():
        return [Gtk.TargetEntry.new("text/plain", Gtk.TargetFlags.SAME_APP, 0)]

    def make_item(self, item):
        key = item["id"]
        kind = item["kind"]
        icon = {"folder": "folder", "locked": "changes-prevent", "document": "x-office-document",
                "text": "text-x-generic", "image": "image-x-generic"}[kind]
        grid = self.view == "grid"
        image = icon_image(icon + "-symbolic", Gtk.IconSize.DIALOG if grid else Gtk.IconSize.BUTTON)
        checks = []
        if kind not in ("folder", "locked"):
            check = self.add("fileCheck." + key, Gtk.CheckButton(active=item["checked"]))

            def toggle(widget):
                item["checked"] = widget.get_active()
                self.update_checks()

            check.connect("toggled", toggle)
            checks.append(check)
        title = label(item["name"], hexpand=True)
        rename = Gtk.Entry(text=item["name"], hexpand=True)
        cell = Gtk.Stack(hhomogeneous=False, vhomogeneous=False)
        cell.add_named(title, "title")
        cell.add_named(rename, "rename")
        row = Gtk.FlowBoxChild() if grid else Gtk.ListBoxRow()
        row.add(column(image, box(*checks, cell)) if grid else box(*checks, image, cell))
        self.add("file." + key, row)
        row.file_id = key

        def edit():
            self.add("rename", rename)
            cell.set_visible_child_name("rename")
            rename.grab_focus()
            rename.select_region(0, -1)

        def finish(commit):
            name = rename.get_text().strip()
            if commit and name and "/" not in name and name not in (".", "..") and not any(
                    other is not item and other["name"] == name and other["parent"] == item["parent"]
                    for other in self.files.values()):
                item["name"] = name
                title.set_label(name)
                if kind in ("folder", "locked"):
                    self.update_checks()
            rename.set_text(item["name"])
            cell.set_visible_child_name("title")
            row.grab_focus()
            return True

        key_handler(row, lambda keyval, state: keyval == Gdk.KEY_F2 and (edit() or True))
        key_handler(rename, lambda keyval, state: keyval == Gdk.KEY_Escape and finish(False))
        rename.connect("activate", lambda *_: finish(True))
        row.set_tooltip_text("按 F2 重命名")
        row.connect("button-press-event", lambda _, event: event.button == 3 and (edit() or True))
        row.drag_source_set(Gdk.ModifierType.BUTTON1_MASK, self.targets(), Gdk.DragAction.MOVE)
        self.observe_drag(row, key)
        row.connect("drag-data-get", lambda _, ctx, data, info, when: data.set_text(key, -1))
        if kind in ("folder", "locked"):
            self.drop_target(row, key)
        return row

    def refresh(self):
        previous = self.selected_file()
        self.denied.set_visible(False)
        self.location.set_label("" if self.folder == "home" else self.files[self.folder]["name"])
        for key in tuple(self.widgets):
            if key.startswith(("file.", "fileCheck.")) or key == "rename":
                del self.widgets[key]
        if self.view == "grid":
            browser = Gtk.FlowBox(activate_on_single_click=False, valign=Gtk.Align.START)
            signal = "child-activated"
        else:
            browser = Gtk.ListBox(activate_on_single_click=False)
            signal = "row-activated"
        browser.connect(signal, lambda _, row: self.activate(row.file_id))
        for item in self.files.values():
            if item["parent"] == self.folder:
                browser.add(self.make_item(item))

        def selected(*_):
            rows = browser.get_selected_children() if isinstance(browser, Gtk.FlowBox) else browser.get_selected_rows()
            self.details.set_label(self.files[rows[0].file_id]["name"] if rows else "选择文件查看详情")

        browser.connect("selected-children-changed" if self.view == "grid" else "selected-rows-changed", selected)
        if self.browser.get_child():
            self.browser.remove(self.browser.get_child())
        self.browser.add(browser)
        self.browser.show_all()
        self.restore_selection(browser, previous)
        self.update_checks()

    def values(self):
        return dict(view=self.view, choosing=self.app.dialog is not None, directory=self.folder,
                    **self.file_values(),
                    files={key: [row["name"], row["parent"]] for key, row in self.files.items()},
                    error="denied" if self.denied.get_visible() else "", chosen=self.chosen)
