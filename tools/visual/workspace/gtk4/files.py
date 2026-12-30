# SPDX-License-Identifier: GPL-3.0-or-later
"""文件树和拖放只操作数据副本。文件对话框指向本轮临时样本。"""
from pathlib import Path

from tools.visual.workspace.filemodel import FileListing

from ui import Gdk, Gio, Gtk, Page, box, column, key_handler, label, once, scroll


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
    dialog.set_current_folder(Gio.File.new_for_path(str(app.files)))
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
        self.list_button.set_active(True)
        self.grid_button.set_group(self.list_button)
        self.choose = self.btn("choose", "选择文件", lambda: choose(app, self, "chooser", self.choose))
        self.checking = False
        self.branches = {}
        self.drop_target(self.home, "home")
        self.tree = column()
        self.tree_signature = None
        self.browser = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
        self.browser.set_overlay_scrolling(False)
        self.add("scrollbar", self.browser.get_vscrollbar())
        self.denied = self.add("denied", label(self.data["errors"]["denied"], visible=False))
        self.denied.add_css_class("error")
        self.root = column(box(self.home, self.location, box(self.list_button, self.grid_button, style="linked"),
                               self.choose, style="toolbar"), box(self.tree, self.browser), self.denied)
        self.refresh()

    def directory(self, key, title):
        check = self.branches[key] = Gtk.CheckButton(label=title)
        check.connect("toggled", self.toggle_directory, key)
        children = [row for row in self.children(key) if row["kind"] in ("folder", "locked")]
        heading = box(check)
        if key != "home":
            enter = Gtk.Button(icon_name="go-next-symbolic", tooltip_text="打开目录")
            enter.connect("clicked", lambda *_: self.open(key))
            heading.append(enter)
            self.drop_target(heading, key)
        if not children:
            return heading
        group = Gtk.Expander(label_widget=heading, expanded=True)
        group.set_child(column(*(self.directory(row["id"], row["name"]) for row in children)))
        return group

    def toggle_directory(self, widget, key):
        if not self.checking:
            self.toggle_branch(key)
            self.refresh()

    def update_checks(self):
        signature = [(r["id"], r["parent"], r["name"]) for r in self.files.values()
                     if r["kind"] in ("folder", "locked")]
        if signature != self.tree_signature:
            self.tree_signature = signature
            if self.tree.get_first_child():
                self.tree.remove(self.tree.get_first_child())
            self.branches.clear()
            self.tree.append(self.directory("home", "主目录"))
        states = self.check_states()
        self.checking = True
        for key, check in self.branches.items():
            self.add("tree" if key == "home" else "fileCheck." + key, check)
            check.set_active(states[key] == 2)
            check.set_inconsistent(states[key] == 1)
        self.checking = False

    def set_view(self, mode):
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
        self.folder = key
        self.refresh()

    def drop_target(self, target, folder):
        def drop(_, key, x, y):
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
        controller = Gtk.DropTarget.new(str, Gdk.DragAction.MOVE)
        controller.connect("drop", drop)
        target.add_controller(controller)

    def make_item(self, item):
        key = item["id"]
        kind = item["kind"]
        icon = {"folder": "folder", "locked": "changes-prevent", "document": "x-office-document",
                "text": "text-x-generic", "image": "image-x-generic"}[kind]
        grid = self.view == "grid"
        image = Gtk.Image(icon_name=icon + "-symbolic")
        if grid:
            image.set_icon_size(Gtk.IconSize.LARGE)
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
        row.set_child(column(image, box(*checks, cell)) if grid else box(*checks, image, cell))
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
            rename.set_text(item["name"])
            cell.set_visible_child_name("title")
            row.grab_focus()
            return True

        key_handler(row, lambda keyval, state: keyval == Gdk.KEY_F2 and (edit() or True))
        key_handler(rename, lambda keyval, state: keyval == Gdk.KEY_Escape and finish(False))
        rename.connect("activate", lambda *_: finish(True))
        row.set_tooltip_text("按 F2 重命名")
        action = Gtk.GestureClick(button=3)
        action.connect("pressed", lambda *_: edit())
        row.add_controller(action)
        source = Gtk.DragSource(actions=Gdk.DragAction.MOVE)
        self.observe_drag(source, key)
        source.connect("prepare", lambda *_: Gdk.ContentProvider.new_for_value(key))
        row.add_controller(source)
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
                browser.append(self.make_item(item))
        self.browser.set_child(browser)
        self.restore_selection(browser, previous)
        self.update_checks()

    def values(self):
        return dict(view=self.view, choosing=self.app.dialog is not None, directory=self.folder,
                    **self.file_values(),
                    files={key: [row["name"], row["parent"]] for key, row in self.files.items()},
                    error="denied" if self.denied.get_visible() else "", chosen=self.chosen)
