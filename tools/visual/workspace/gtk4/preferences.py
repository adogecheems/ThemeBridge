# SPDX-License-Identifier: GPL-3.0-or-later
"""设置页在经典布局使用独立窗口，两个导航方向共享分区和草稿。"""
from ui import Gdk, Gtk, Page, box, column, descend, key_handler, label, scroll


class Preferences(Page):
    def __init__(self, app):
        super().__init__(app)
        self.saved = self.data["preferences"]
        self.section = "general"
        self.nav = {}
        horizontal = column(style="navigation-sidebar")
        vertical = box(style="linked")
        for prefix, group in (("nav", horizontal), ("stacked", vertical)):
            for entry in self.data["navigation"]:
                key = entry["id"]
                control = self.btn(f"{prefix}.{key}", entry["name"], lambda k=key: self.select(k),
                                   icon=entry["icon"], toggle=True, vertical=prefix == "stacked")
                group.append(control)
                self.nav[prefix, key] = control
        self.notify = self.add("notify", Gtk.CheckButton(label="完成时通知"))
        self.auto = self.add("auto", Gtk.CheckButton(label="自动"))
        self.manual = self.add("manual", Gtk.CheckButton(label="手动", group=self.auto))
        self.protocol = self.add("protocol", Gtk.DropDown.new_from_strings(self.saved["protocols"]))
        popup = next((w for w in descend(self.protocol) if isinstance(w, Gtk.Popover)), None)
        if popup:
            self.add("protocolMenu", popup)
        self.connections = self.add("connections", Gtk.SpinButton.new_with_range(1, 64, 1))
        self.volume = self.add("volume", Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1))
        self.volume.set_hexpand(True)
        self.volume.set_draw_value(True)
        self.path = self.add("path", Gtk.Entry(hexpand=True))
        self.browse = self.btn("browse", "浏览", lambda: app.choose(self, "pathDialog", self.browse))
        self.invalid = self.add("invalid", Gtk.Label(label=self.data["errors"]["invalid"], visible=False))
        self.invalid.add_css_class("error")
        self.path.connect("changed", lambda *_: self.invalid.set_visible(False))
        self.group = self.add("group", Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE))
        self.group.add_css_class("boxed-list")
        self.heading = label()
        self.heading.add_css_class("heading")
        self.group.append(self.notify)
        self.group.append(box(self.auto, self.manual))
        for title, child in (("传输协议", self.protocol), ("并行连接", self.connections),
                             ("通知音量", self.volume), ("保存路径", box(self.path, self.browse))):
            if app.adw:
                row = app.adw.ActionRow(title=title)
                child.set_valign(Gtk.Align.CENTER)
                row.add_suffix(child)
            else:
                row = box(label(title, hexpand=True), child)
            self.group.append(row)
        self.cancel = self.btn("cancel", "取消", self.dismiss)
        self.apply = self.btn("apply", "应用", self.commit)
        self.apply.add_css_class("suggested-action")
        footer = self.add("footer", box(self.cancel, self.apply, style="toolbar", halign=Gtk.Align.END))
        self.form = column(vertical, self.heading, self.group, self.invalid)
        self.root = column(box(horizontal, scroll(self.form), vexpand=True), footer)
        key_handler(self.root, self.keys)
        self.reset()

    def keys(self, key, state):
        if key == Gdk.KEY_Escape:
            self.dismiss()
            return True
        if key == Gdk.KEY_Tab and not state & Gdk.ModifierType.SHIFT_MASK:
            if self.apply.has_focus():
                return self.nav["nav", "general"].grab_focus()
            if self.nav["nav", "network"].has_focus():
                # 两种文字方向都先经过导航，再进入实际表单。
                target = self.notify if self.section == "network" else self.nav["stacked", "general"]
                return target.grab_focus()
        return False

    def reset(self):
        self.notify.set_active(self.saved["notify"])
        (self.auto if self.saved["mode"] == "auto" else self.manual).set_active(True)
        self.connections.set_value(self.saved["connections"])
        self.volume.set_value(self.saved["volume"])
        self.path.set_text(self.saved["path"])
        self.protocol.set_selected(self.saved["protocols"].index(self.saved["protocol"]))
        self.invalid.set_visible(False)
        self.select("general")

    def select(self, name):
        self.section = name
        for (_, key), widget in self.nav.items():
            widget.set_active(key == name)
        self.heading.set_label("常规设置" if name == "general" else "网络设置")

    def commit(self):
        path = self.path.get_text().strip()
        if not path:
            self.invalid.set_visible(True)
            self.path.grab_focus()
            return
        self.saved.update(notify=self.notify.get_active(), mode="auto" if self.auto.get_active() else "manual",
                          connections=self.connections.get_value_as_int(), volume=self.volume.get_value(),
                          protocol=self.protocol.get_selected_item().get_string(), path=path)
        self.dismiss()

    def dismiss(self):
        self.reset()
        self.app.show("transfers")
        self.app.preferences.grab_focus()

    def values(self):
        return dict(section=self.section, notify=self.saved["notify"], draftNotify=self.notify.get_active(),
                    path=self.path.get_text(), protocol=self.protocol.get_selected_item().get_string(),
                    connections=self.connections.get_value_as_int(), volume=self.volume.get_value())
