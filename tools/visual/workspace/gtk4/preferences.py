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
        vertical = box(style="linked", halign=Gtk.Align.START)
        for prefix, group in (("nav", horizontal), ("stacked", vertical)):
            for entry in self.data["navigation"]:
                key = entry["id"]
                control = self.btn(f"{prefix}.{key}", entry["name"], lambda k=key: self.select(k),
                                   icon=entry["icon"], toggle=True, vertical=prefix == "stacked")
                group.append(control)
                self.nav[prefix, key] = control
        self.notify = self.add("notify", Gtk.CheckButton(label="传输完成后通知"))
        self.auto = self.add("auto", Gtk.CheckButton(label="自动"))
        self.manual = self.add("manual", Gtk.CheckButton(label="手动", group=self.auto))
        self.protocol = self.add("protocol", Gtk.DropDown.new_from_strings(self.saved["protocols"]))
        popup = next((w for w in descend(self.protocol) if isinstance(w, Gtk.Popover)), None)
        if popup:
            self.add("protocolMenu", popup)
        self.connections = self.add("connections", Gtk.SpinButton.new_with_range(1, 64, 1))
        self.volume = self.add("volume", Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1))
        self.volume.set_hexpand(True)
        self.volume.set_draw_value(False)
        percent = Gtk.Label()
        self.volume.connect("value-changed", lambda scale: percent.set_label(f"{scale.get_value():.0f}%"))
        percent.set_label(f"{self.volume.get_value():.0f}%")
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
        for title, child, stretch in (("传输模式", box(self.auto, self.manual), False),
                                      ("传输协议", self.protocol, False), ("并发连接", self.connections, False),
                                      ("通知音量", box(self.volume, percent), True),
                                      ("保存路径", box(self.path, self.browse), True)):
            child.set_hexpand(stretch)
            if app.adw:
                row = app.adw.ActionRow(title=title)
                child.set_valign(Gtk.Align.CENTER)
                row.add_suffix(child)
            else:
                row = box(Gtk.Label(label=title, xalign=0, hexpand=not stretch), child)
            self.group.append(row)
        self.cancel = self.btn("cancel", "取消", self.dismiss)
        self.apply = self.btn("apply", "应用", self.commit)
        self.apply.add_css_class("suggested-action")
        footer = self.add("footer", Gtk.ActionBar())
        footer.pack_end(self.apply)
        footer.pack_end(self.cancel)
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
                self.nav["nav", self.section].grab_focus()
                return True
            if self.nav["nav", self.section].has_focus():
                target = self.notify if self.section == "network" else self.nav["stacked", self.section]
                target.grab_focus()
                return True
            if self.nav["stacked", self.section].has_focus():
                self.notify.grab_focus()
                return True
        # 和列表的方向键操作一致。上下切换左列，左右切换上方图标。
        rtl = self.root.get_direction() == Gtk.TextDirection.RTL
        for prefix, previous, following in (
                ("nav", Gdk.KEY_Up, Gdk.KEY_Down),
                ("stacked", Gdk.KEY_Right if rtl else Gdk.KEY_Left, Gdk.KEY_Left if rtl else Gdk.KEY_Right)):
            if key in (previous, following) and any(
                    control.has_focus() for (kind, _), control in self.nav.items() if kind == prefix):
                name = "general" if key == previous else "network"
                self.select(name)
                self.nav[prefix, name].grab_focus()
                return True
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
        title = next(entry["name"] for entry in self.data["navigation"] if entry["id"] == name)
        self.heading.set_label(title + "设置")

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
                    draftPath=self.path.get_text(), draftProtocol=self.protocol.get_selected_item().get_string(),
                    draftMode="auto" if self.auto.get_active() else "manual",
                    draftConnections=self.connections.get_value_as_int(), draftVolume=self.volume.get_value(),
                    path=self.path.get_text(), protocol=self.protocol.get_selected_item().get_string(),
                    connections=self.connections.get_value_as_int(), volume=self.volume.get_value())
