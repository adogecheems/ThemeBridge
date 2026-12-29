# SPDX-License-Identifier: GPL-3.0-or-later
"""两组图文导航共享设置草稿，应用时才修改已提交的值。"""
from ui import Gdk, Gtk, H, Page, box, column, key_handler, label, scroll


class Preferences(Page):
    def __init__(self, app):
        super().__init__(app)
        self.saved = self.data["preferences"]
        self.section = "general"
        self.selecting = False
        self.nav = {}
        horizontal = column(style="sidebar")
        vertical = box(style="linked", halign=Gtk.Align.START)
        for prefix, group in (("nav", horizontal), ("stacked", vertical)):
            for entry in self.data["navigation"]:
                key = entry["id"]
                control = self.btn(f"{prefix}.{key}", entry["name"], lambda k=key: self.select(k),
                                   icon=entry["icon"], toggle=True, vertical=prefix == "stacked")
                group.add(control)
                self.nav[prefix, key] = control
        self.notify = self.add("notify", Gtk.CheckButton(label="传输完成后通知"))
        self.auto = self.add("auto", Gtk.RadioButton.new_with_label_from_widget(None, "自动"))
        self.manual = self.add("manual", Gtk.RadioButton.new_with_label_from_widget(self.auto, "手动"))
        self.protocol = self.add("protocol", Gtk.ComboBoxText())
        for name in self.saved["protocols"]:
            self.protocol.append_text(name)
        self.connections = self.add("connections", Gtk.SpinButton.new_with_range(1, 64, 1))
        self.volume = self.add("volume", Gtk.Scale.new_with_range(H, 0, 100, 1))
        self.volume.set_hexpand(True)
        self.volume.set_draw_value(False)
        percent = Gtk.Label()
        self.volume.connect("value-changed", lambda scale: percent.set_label(f"{scale.get_value():.0f}%"))
        percent.set_label(f"{self.volume.get_value():.0f}%")
        self.path = self.add("path", Gtk.Entry(hexpand=True))
        self.browse = self.btn("browse", "浏览", lambda: app.choose(self, "pathDialog", self.browse))
        self.invalid = self.add("invalid", Gtk.Label(label=self.data["errors"]["invalid"], no_show_all=True))
        self.invalid.get_style_context().add_class("error")
        self.path.connect("changed", lambda *_: self.invalid.hide())
        self.group = self.add("group", Gtk.Frame())
        self.heading = label()
        self.group.set_label_widget(self.heading)
        form = column(self.notify)
        for title, child, stretch in (("传输模式", box(self.auto, self.manual), False),
                                      ("传输协议", self.protocol, False), ("并发连接", self.connections, False),
                                      ("通知音量", box(self.volume, percent), True),
                                      ("保存路径", box(self.path, self.browse), True)):
            child.set_hexpand(stretch)
            form.add(box(Gtk.Label(label=title, xalign=0, hexpand=not stretch), child))
        self.group.add(form)
        self.cancel = self.btn("cancel", "取消", self.dismiss)
        self.apply = self.btn("apply", "应用", self.commit)
        self.apply.get_style_context().add_class("suggested-action")
        footer = self.add("footer", Gtk.ActionBar())
        footer.pack_end(self.apply)
        footer.pack_end(self.cancel)
        self.root = column(box(horizontal, scroll(column(vertical, self.group, self.invalid)), vexpand=True), footer)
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
        self.protocol.set_active(self.saved["protocols"].index(self.saved["protocol"]))
        self.invalid.hide()
        self.select("general")

    def select(self, name):
        if self.selecting:
            return
        self.selecting = True
        self.section = name
        for (_, key), widget in self.nav.items():
            widget.set_active(key == name)
        self.selecting = False
        title = next(entry["name"] for entry in self.data["navigation"] if entry["id"] == name)
        self.heading.set_label(title + "设置")

    def commit(self):
        path = self.path.get_text().strip()
        if not path:
            self.invalid.show()
            self.path.grab_focus()
            return
        self.saved.update(notify=self.notify.get_active(), mode="auto" if self.auto.get_active() else "manual",
                          connections=self.connections.get_value_as_int(), volume=self.volume.get_value(),
                          protocol=self.protocol.get_active_text(), path=path)
        self.dismiss()

    def dismiss(self):
        self.reset()
        self.app.show("transfers")
        self.app.preferences.grab_focus()

    def values(self):
        return dict(section=self.section, notify=self.saved["notify"], draftNotify=self.notify.get_active(),
                    draftPath=self.path.get_text(), draftProtocol=self.protocol.get_active_text(),
                    draftMode="auto" if self.auto.get_active() else "manual",
                    draftConnections=self.connections.get_value_as_int(), draftVolume=self.volume.get_value())
