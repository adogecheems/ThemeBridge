# SPDX-License-Identifier: GPL-3.0-or-later
"""双布局使用相同的页面和数据，桌面端在独立对话框中编辑首选项。"""
from datetime import datetime

import observe
from controls import Controls
from devices import Devices
from editor import Editor
from files import Files, choose
from preferences import Preferences
from transfers import Transfers
from ui import Gdk, GLib, Gtk, Page, V, box, column, icon_image, label, scroll


class Workspace(Page):
    def __init__(self, options, data, files):
        self.data = data
        super().__init__(self)
        self.options, self.files = options, files
        self.seq, self.previous = 0, None
        self.resize_frame = None
        self.loop = GLib.MainLoop()
        self.current = None
        self.modern = options.layout == "modern"
        self.narrow = False
        self.dialog = self.settings_window = None
        self.status = None
        self.window = Gtk.Window(title=data["title"])
        self.window.connect("delete-event", self.quit)
        self.window.set_default_size(*data["window"]["wide"])
        self.stack = Gtk.Stack(hhomogeneous=False, vhomogeneous=False, hexpand=True, vexpand=True)
        self.titles = {item["id"]: item for item in data["pages"]}

    def quit(self, *_):
        editor = self.pages.get("editor")
        if editor and editor.buf.get_modified():
            self.show("editor")
            editor.select("text")
            editor.prompt(exit_after=True)
            return True
        self.loop.quit()
        return False

    def start(self):
        self.preferences = self.btn("preferences", "", lambda: self.show("preferences"),
                                    icon=self.titles["preferences"]["icon"])
        self.preferences.set_tooltip_text(self.titles["preferences"]["name"])
        self.sidebar = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self.sidebar.get_style_context().add_class("sidebar")
        self.sidebar.connect("row-activated", self.navigate)
        self.links = {}
        for key, item in self.titles.items():
            row = Gtk.ListBoxRow()
            row.add(box(icon_image(item["icon"]), Gtk.Label(label=item["name"])))
            self.sidebar.add(row)
            self.links[key] = row
        self.transfers, self.prefs = Transfers(self), Preferences(self)
        self.pages = dict(transfers=self.transfers, preferences=self.prefs)
        self.categories = {}
        if self.modern:
            for category in self.data["categories"]:
                row = Gtk.ListBoxRow()
                row.add(Gtk.Label(label=category["name"]))
                self.categories[row] = category["id"]
                self.transfers.add("category." + category["id"], row)
                self.sidebar.add(row)
            self.side_content = self.sidebar
        else:
            self.category_tree = self.transfers.build_tree()
            self.side_content = column(self.sidebar, self.category_tree)
        self.devices = Devices(self)
        self.pages["devices"] = self.devices
        self.sidebar_view = self.add("sidebar", scroll(self.side_content, hscrollbar_policy=Gtk.PolicyType.NEVER))
        self.sidebar_view.set_hexpand(False)
        self.title = label()
        for key, page in self.pages.items():
            if key != "preferences" or self.modern:
                self.stack.add_named(page.root, key)
        self.window.add(self.modern_layout() if self.modern else self.classic_layout())
        self.window.get_child().show_all()
        if self.modern:
            self.drawer_button.hide()
        self.devices.select(self.data["devices"][0])
        self.transfers.refresh()
        self.show("transfers" if self.options.page == "preferences" else self.options.page)
        self.window.present()
        if self.options.page == "preferences":
            self.show("preferences")
        # 布局和绘制完毕后采样，避免首次映射时读取尚未分配的子项。
        clock = self.window.get_frame_clock()
        clock.connect_after("after-paint", lambda *_: observe.update(self))
        self.window.connect_after("key-release-event", self.key_released)
        # 慢快照可能超过定时周期。补采须让位于重排与绘制，避免反复读取未分配的行。
        GLib.timeout_add(40, observe.update, self, priority=GLib.PRIORITY_DEFAULT_IDLE)

    def key_released(self, *_):
        # 键盘焦点属于当前顶层窗口，不能等主窗口重绘后才读取独立对话框。
        observe.update(self)
        return False

    def modern_layout(self):
        self.drawer = self.add("drawer", Gtk.Popover())
        self.drawer_button = self.add("drawerButton", Gtk.MenuButton(popover=self.drawer))
        self.drawer_button.add(icon_image("sidebar-show-symbolic"))
        self.back = self.btn("back", "", self.go_back, icon="go-previous-symbolic")
        header = self.add("header", Gtk.HeaderBar())
        header.set_custom_title(self.title)
        header.pack_start(self.drawer_button)
        header.pack_start(self.back)
        header.pack_end(self.preferences)
        self.side = column(Gtk.HeaderBar(title=self.data["title"]), self.sidebar_view)
        self.divider = Gtk.Separator(orientation=V)
        return box(self.side, self.divider, column(header, self.stack))

    def go_back(self):
        self.transfers.narrow_detail = False
        self.transfers.resize(self.narrow)

    def page_menu(self):
        menu = Gtk.Menu()
        for key, item in self.titles.items():
            link = Gtk.MenuItem(label=item["name"])
            link.connect("activate", lambda *_, name=key: self.show(name))
            menu.append(link)
        menu.show_all()
        return menu

    def classic_layout(self):
        self.menu = self.page_menu()
        bar = self.add("menubar", Gtk.MenuBar())
        top = Gtk.MenuItem.new_with_mnemonic("工作区(_W)")
        top.set_submenu(self.menu)
        bar.append(top)
        self.collapse = self.btn("collapse", "", self.collapse_panel, icon="sidebar-show-symbolic", toggle=True)
        self.overflow_menu = self.add("menu", self.page_menu())
        overflow = self.add("overflow", Gtk.MenuButton(popup=self.overflow_menu))
        overflow.add(icon_image("view-more-symbolic"))
        toolbar = self.add("toolbar", Gtk.Toolbar())
        for child in (self.collapse, self.title, self.preferences, overflow):
            tool = Gtk.ToolItem()
            tool.add(child)
            tool.set_expand(child == self.title)
            toolbar.insert(tool, -1)
        self.status = self.add("statusbar", Gtk.Statusbar())
        self.side = self.sidebar_view
        self.divider = Gtk.Separator(orientation=V)
        return column(bar, toolbar, box(self.side, self.divider, self.stack), self.status)

    def collapse_panel(self):
        self.side.set_visible(not self.collapse.get_active())
        self.divider.set_visible(not self.collapse.get_active())

    def navigate(self, sidebar, row):
        if self.modern:
            self.drawer.popdown()
        for key, link in self.links.items():
            if link == row:
                self.show(key)
                return
        if row in self.devices.rows:
            self.devices.select(self.devices.rows[row])
        elif row in self.categories:
            self.transfers.category = self.categories[row]
            self.transfers.refresh()

    def show(self, key):
        if key not in self.pages:
            page = self.pages[key] = {"editor": Editor, "controls": Controls, "files": Files}[key](self)
            self.stack.add_named(page.root, key)
            page.root.show_all()
        if self.settings_window and key != "preferences":
            self.settings_window.hide()
        self.current = key
        self.sidebar.select_row(self.links[key])
        self.title.set_label(self.titles[key]["name"])
        self.preferences.set_visible(key != "preferences" or not self.modern)
        if not self.modern:
            self.category_tree.set_visible(key == "transfers")
        for row in self.categories:
            row.set_visible(key == "transfers")
        for row, device in self.devices.rows.items():
            row.set_visible(key == "devices")
            if key == "devices" and self.devices.current is device:
                self.sidebar.select_row(row)
        if key == "preferences" and not self.modern:
            if not self.settings_window:
                dialog = self.settings_window = Gtk.Dialog(title=self.titles[key]["name"],
                                                            transient_for=self.window, modal=True)
                dialog.set_default_size(*self.data["window"]["small"])
                dialog.connect("delete-event", self.close_settings)
                dialog.connect_after("key-release-event", self.key_released)
                dialog.get_content_area().add(self.prefs.root)
                dialog.get_content_area().show_all()
            self.settings_window.present()
            if measure := getattr(self, "measure_settings", None):
                measure(self.settings_window)
        else:
            self.stack.set_visible_child_name(key)
        if key == "preferences":
            self.prefs.cancel.grab_focus()
        if self.modern:
            self.show_navigation()
            self.back.hide()
        self.pages[key].resize(self.narrow)

    def choose(self, page, key, trigger):
        choose(self, page, key, trigger)

    def open_dialog(self, dialog, widgets):
        self.dialog, self.dialog_widgets = dialog, widgets
        dialog.present()

    def close_dialog(self, trigger):
        dialog = self.dialog
        self.dialog, self.dialog_widgets = None, {}
        dialog.destroy()
        trigger.grab_focus()

    def close_settings(self, *_):
        self.prefs.dismiss()
        return True

    def show_navigation(self):
        # 设置内页以自身导航取代工作区侧栏，取消和应用都返回工作区。
        visible = self.current != "preferences"
        self.drawer_button.set_visible(visible and self.narrow)
        self.side.set_visible(visible and not self.narrow)
        self.divider.set_visible(visible and not self.narrow)

    def resize(self):
        narrow = self.window.get_window().get_width() < self.data["window"]["breakpoint"]
        if narrow == self.narrow:
            return
        clock = self.window.get_frame_clock()
        self.resize_frame = clock.get_frame_counter()
        # 首选项隐藏了侧栏，跨断点时未必还有重绘。请求一次更新，让观测跨过重排帧。
        clock.request_phase(Gdk.FrameClockPhase.UPDATE)
        self.narrow = narrow
        if self.modern:
            self.show_navigation()
            self.sidebar_view.set_propagate_natural_height(narrow)
            if narrow:
                self.side.remove(self.sidebar_view)
                self.drawer.add(self.sidebar_view)
            else:
                self.drawer.popdown()
                self.drawer.remove(self.sidebar_view)
                self.side.add(self.sidebar_view)
        else:
            self.collapse.set_active(narrow)
            self.collapse_panel()
        self.pages[self.current].resize(narrow)

    def update_status(self, count):
        if self.status:
            self.status.pop(0)
            clock = datetime.fromisoformat(self.data["clock"])
            self.status.push(0, f"已选择 {count} 项    {clock:%Y-%m-%d %H:%M}")

    def objects(self):
        if self.dialog:
            return self.dialog, self.dialog_widgets
        if self.current == "preferences" and self.settings_window:
            return self.settings_window, self.prefs.widgets | {"settingsDialog": self.settings_window}
        items = self.widgets | self.pages[self.current].widgets
        if not self.modern and self.menu.get_mapped():
            items["menu"] = self.menu
        if self.current != "transfers":
            items.pop("preferences", None)
        return self.window, items

    def values(self):
        data = self.transfers.values() | self.prefs.values() | {"narrow": self.narrow}
        if self.current not in ("transfers", "preferences"):
            data.update(self.pages[self.current].values())
        return data
