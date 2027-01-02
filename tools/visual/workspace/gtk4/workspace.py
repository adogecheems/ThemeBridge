# SPDX-License-Identifier: GPL-3.0-or-later
"""同一组业务页面共享两种布局，按窗口实际宽度切换导航。"""
from datetime import datetime

import observe
from controls import Controls
from devices import Devices
from editor import Editor
from files import Files, choose
from preferences import Preferences
from transfers import Transfers
from ui import Gdk, Gio, GLib, Gtk, Page, box, column, descend, label, scroll


class Workspace(Page):
    def __init__(self, options, data, adw, files):
        self.data = data
        super().__init__(self)
        self.options, self.adw, self.files = options, adw, files
        self.seq, self.previous = 0, None
        self.resize_frame = None
        self.loop = GLib.MainLoop()
        self.current = None
        self.modern = options.layout == "modern"
        self.narrow = False
        self.dialog = None
        self.dialog_widgets = {}
        self.settings_window = None
        self.status = None
        self.window = self.new_window(data["title"])
        self.window.connect("close-request", self.quit)
        self.window.set_default_size(*data["window"]["wide"])
        self.pages = {}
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

    def new_window(self, title, **kwargs):
        kind = self.adw.Window if self.adw else Gtk.Window
        return kind(title=title, **kwargs)

    def content(self, window, body):
        if self.adw:
            window.set_content(body)
        else:
            window.set_child(body)

    def start(self):
        self.preferences = self.btn("preferences", "", lambda: self.show("preferences"),
                                    icon=self.titles["preferences"]["icon"])
        self.preferences.set_tooltip_text(self.titles["preferences"]["name"])
        self.sidebar = self.add("sidebar", Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE))
        self.sidebar.add_css_class("navigation-sidebar")
        self.sidebar.connect("row-activated", self.navigate)
        self.links = {}
        self.categories = {}
        for key, item in self.titles.items():
            row = Gtk.ListBoxRow(child=box(Gtk.Image(icon_name=item["icon"]), Gtk.Label(label=item["name"])))
            self.sidebar.append(row)
            self.links[key] = row
        self.transfers = Transfers(self)
        self.prefs = Preferences(self)
        self.pages.update(transfers=self.transfers, preferences=self.prefs, files=Files(self))
        self.category_view = self.sidebar
        if not self.modern:
            self.category_view = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
            self.category_view.connect("row-activated", self.navigate)
            self.group = Gtk.Expander(label="传输分类", expanded=True, child=self.category_view)
            self.sidebar.append(Gtk.ListBoxRow(child=self.group, activatable=False, selectable=False))
        for item in self.data["categories"]:
            key = item["id"]
            row = Gtk.ListBoxRow(child=Gtk.Label(label=item["name"]))
            self.categories[key] = row
            self.transfers.add("category." + key, row)
            self.category_view.append(row)
        self.devices = Devices(self)
        self.pages["devices"] = self.devices
        self.sidebar_view = scroll(self.sidebar, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.sidebar_view.set_hexpand(False)
        self.title = label()
        self.title.add_css_class("heading")
        for key, page in self.pages.items():
            if key != "preferences" or self.modern:
                self.stack.add_named(page.root, key)
        self.content(self.window, self.modern_layout() if self.modern else self.classic_layout())
        self.show("transfers" if self.options.page == "preferences" else self.options.page)
        self.window.present()
        if self.options.page == "preferences":
            self.show("preferences")
        GLib.timeout_add(16, observe.update, self, priority=GLib.PRIORITY_DEFAULT_IDLE)

    def modern_layout(self):
        self.drawer = self.add("drawer", Gtk.Popover())
        self.drawer_button = self.add("drawerButton", Gtk.MenuButton(icon_name="sidebar-show-symbolic",
                                                                     popover=self.drawer, visible=False))
        self.back = self.btn("back", "", self.go_back, icon="go-previous-symbolic")
        self.back.set_visible(False)
        kind = self.adw.HeaderBar if self.adw else Gtk.HeaderBar
        header = self.add("header", kind())
        header.set_title_widget(self.title)
        header.pack_start(self.drawer_button)
        header.pack_start(self.back)
        header.pack_end(self.preferences)
        side = kind()
        side.set_title_widget(Gtk.Label(label=self.data["title"]))
        if self.adw:
            side.set_show_end_title_buttons(False)
            self.side = self.adw.ToolbarView(content=self.sidebar_view)
            self.side.add_top_bar(side)
            content = self.adw.ToolbarView(content=self.stack)
            content.add_top_bar(header)
        else:
            side.set_show_title_buttons(False)
            self.side = column(side, self.sidebar_view)
            content = column(header, self.stack)
        self.divider = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        return box(self.side, self.divider, content)

    def go_back(self):
        self.transfers.narrow_detail = False
        self.transfers.resize(self.narrow)

    def classic_layout(self):
        menu = Gio.Menu()
        group = Gio.SimpleActionGroup()
        for key, item in self.titles.items():
            action = Gio.SimpleAction.new(key, None)
            action.connect("activate", lambda *_, name=key: self.show(name))
            group.add_action(action)
            menu.append(item["name"], "workspace." + key)
        self.window.insert_action_group("workspace", group)
        main = Gio.Menu()
        main.append_submenu("工作区", menu)
        bar = self.add("menubar", Gtk.PopoverMenuBar.new_from_model(main))
        self.collapse = self.btn("collapse", "", self.collapse_panel, icon="sidebar-show-symbolic", toggle=True)
        overflow = self.add("overflow", Gtk.MenuButton(icon_name="view-more-symbolic", menu_model=menu))
        self.add("menu", overflow.get_popover())
        self.bar = bar
        self.title.set_hexpand(True)
        toolbar = self.add("toolbar", box(self.collapse, self.title, self.preferences, overflow, style="toolbar"))
        self.status = self.add("statusbar", label())
        self.update_status(0)
        self.side = self.sidebar_view
        return column(bar, toolbar, box(self.side, Gtk.Separator(orientation=Gtk.Orientation.VERTICAL),
                                        self.stack), self.status)

    def collapse_panel(self):
        self.side.set_visible(not self.collapse.get_active())

    def navigate(self, sidebar, row):
        if self.modern:
            self.drawer.popdown()
        for key, link in self.links.items():
            if link == row:
                self.show(key)
                return
        if row in self.devices.rows:
            self.devices.select(self.devices.rows[row])
            return
        for key, link in self.categories.items():
            if link == row:
                self.transfers.category = key
                self.transfers.refresh()
                self.show("transfers")
                sidebar.select_row(row)

    def show(self, key):
        if key in ("editor", "controls") and key not in self.pages:
            self.pages[key] = Editor(self) if key == "editor" else Controls(self)
            self.stack.add_named(self.pages[key].root, key)
        if key not in self.pages:
            raise ValueError(f"无法打开页面 {key}")
        if self.settings_window and key != "preferences":
            # 保留业务表单。再次打开时创建新的模态窗口，避免复用隐藏后失去活动状态的表面。
            self.content(self.settings_window, None)
            self.settings_window.destroy()
            self.settings_window = None
        self.current = key
        self.sidebar.select_row(self.links[key])
        self.title.set_label(self.titles[key]["name"])
        self.preferences.set_visible(key != "preferences" or not self.modern)
        if not self.modern:
            self.group.get_parent().set_visible(key == "transfers")
        for widget in self.categories.values():
            widget.set_visible(key == "transfers")
        for row, device in self.devices.rows.items():
            row.set_visible(key == "devices")
            if key == "devices" and self.devices.current is device:
                self.sidebar.select_row(row)
        if key == "preferences" and not self.modern:
            if not self.settings_window:
                self.settings_window = self.new_window(self.titles[key]["name"], transient_for=self.window,
                                                        modal=True)
                self.settings_window.set_default_size(*self.data["window"]["small"])
                self.settings_window.connect("close-request", self.close_settings)
                self.content(self.settings_window, self.prefs.root)
            self.settings_window.present()
            if measure := getattr(self, "measure_settings", None):
                measure(self.settings_window)
        else:
            self.stack.set_visible_child_name(key)
        if key == "preferences":
            self.prefs.cancel.grab_focus()
        elif key == "transfers":
            self.transfers.changed()
        if self.modern:
            self.show_navigation()
            self.back.set_visible(False)
        self.pages[key].resize(self.narrow)

    def choose(self, page, key, trigger):
        choose(self, page, key, trigger)

    def open_dialog(self, dialog, widgets):
        self.dialog, self.dialog_widgets = dialog, widgets
        dialog.present()
        # 字体样本等持续排版时，主循环可能一直没有空闲期。绘制后再读弹窗。
        clock = dialog.get_frame_clock()
        self.dialog_frame = clock, clock.connect_after("after-paint", lambda *_: observe.update(self))

    def close_dialog(self, trigger):
        dialog = self.dialog
        clock, handler = self.dialog_frame
        clock.disconnect(handler)
        self.dialog_frame = None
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
        narrow = self.window.get_surface().get_width() < self.data["window"]["breakpoint"]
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
                if self.adw:
                    self.side.set_content(None)
                else:
                    self.side.remove(self.sidebar_view)
                self.drawer.set_child(self.sidebar_view)
            else:
                self.drawer.popdown()
                self.drawer.set_child(None)
                if self.adw:
                    self.side.set_content(self.sidebar_view)
                else:
                    self.side.append(self.sidebar_view)
        else:
            self.collapse.set_active(narrow)
            self.collapse_panel()
        self.pages[self.current].resize(narrow)

    def update_status(self, count):
        if self.status:
            clock = datetime.fromisoformat(self.data["clock"])
            self.status.set_label(f"已选择 {count} 项    {clock:%Y-%m-%d %H:%M}")

    def objects(self):
        if self.dialog:
            return self.dialog, self.dialog_widgets
        if self.current == "preferences" and self.settings_window:
            return self.settings_window, self.prefs.widgets | {"settingsDialog": self.settings_window}
        page = self.pages[self.current]
        items = self.widgets | (page.visible_objects() if hasattr(page, "visible_objects") else page.widgets)
        if not self.modern:
            for popup in descend(self.bar):
                if isinstance(popup, Gtk.Popover) and popup.get_mapped():
                    items["menu"] = popup
                    break
        if self.current != "transfers":
            items.pop("preferences", None)
        return self.window, items

    def values(self):
        values = self.transfers.values() | self.prefs.values()
        if self.current not in ("transfers", "preferences"):
            values.update(self.pages[self.current].values())
        return dict(values, narrow=self.narrow)
