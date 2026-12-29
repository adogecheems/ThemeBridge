# SPDX-License-Identifier: GPL-3.0-or-later
"""配对计时跟随发起操作的设备，切换页面后也会收到结果。"""
from ui import GLib, GObject, Gtk, Page, box, column, label, scroll


STATUS = {"paired": "已配对", "new": "未配对", "offline": "已离线", "pairing": "正在配对", "timeout": "配对超时"}


class Devices(Page):
    def __init__(self, app):
        super().__init__(app)
        self.rows = {}
        self.sent = {}
        for device in self.data["devices"]:
            row = Gtk.ListBoxRow()
            row.add(Gtk.Label(label=device["name"], xalign=0))
            self.rows[row] = device
            self.add("device." + device["id"], row)
            app.sidebar.add(row)

        self.card = self.add("card", Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE))
        self.card.get_style_context().add_class("boxed-list")
        self.name = label()
        self.name.get_style_context().add_class("heading")
        self.status = label()
        self.pair = self.btn("pair", "配对", self.pair_device)
        self.reconnect = self.btn("reconnect", "重新连接", self.connect_device)
        self.retry = self.btn("retry", "重试", self.connect_device)
        self.timeout = self.add("timeout", label(self.data["errors"]["timeout"]))
        self.timeout.get_style_context().add_class("error")
        self.card.add(box(column(self.name, self.status, self.timeout, hexpand=True),
                             self.pair, self.reconnect, self.retry))
        self.battery = self.add("battery", Gtk.ProgressBar(show_text=True, hexpand=True))
        self.card.add(box(Gtk.Label(label="电量"), self.battery))

        self.share = self.add("share", Gtk.Switch(valign=Gtk.Align.CENTER))
        self.share.connect("notify::active", self.toggle)
        self.send = self.btn("send", "发送", self.send_file)
        self.notice = label(hexpand=True)
        actions = column(box(label("共享文件", hexpand=True), self.share), box(self.notice, self.send))
        self.expand = self.btn("expand", "设备操作", icon="pan-down-symbolic", toggle=True)
        self.expand.set_hexpand(True)
        self.card.add(self.expand)
        self.card.add(actions)
        actions.get_parent().set_no_show_all(True)
        actions.show_all()
        self.expand.bind_property("active", actions.get_parent(), "visible", GObject.BindingFlags.SYNC_CREATE)
        self.root = scroll(column(self.card))
        self.select(self.data["devices"][0])

    def select(self, device):
        self.current = device
        self.name.set_label(device["name"])
        self.battery.set_fraction(device["battery"] / 100)
        self.share.set_active(device["share"])
        self.expand.set_active(False)
        self.refresh()

    def refresh(self):
        status = self.current["status"]
        self.status.set_label(STATUS[status])
        self.timeout.set_visible(status == "timeout")
        self.retry.set_visible(status == "timeout")
        self.pair.set_visible(status == "new")
        self.reconnect.set_visible(status == "offline")
        self.expand.set_sensitive(status == "paired")
        self.send.set_sensitive(self.share.get_active() and status == "paired")
        self.notice.set_label("已发送" if self.sent.get(self.current["id"]) else "发送文件")

    def toggle(self, *_):
        self.current["share"] = self.share.get_active()
        self.refresh()

    def send_file(self):
        self.sent[self.current["id"]] = True
        self.refresh()

    def pair_device(self):
        device = self.current
        device["status"] = "pairing"
        self.refresh()

        def expired():
            if device["status"] == "pairing":
                device["status"] = "timeout"
                if device is self.current:
                    self.refresh()
            return GLib.SOURCE_REMOVE

        GLib.timeout_add(self.data["pairTimeoutMs"], expired)

    def connect_device(self):
        self.current["status"] = "paired"
        self.refresh()

    def values(self):
        expanded = self.expand.get_active()
        return dict(device=self.current["id"], deviceStatus=self.current["status"], expanded=expanded,
                    share=self.share.get_active(), sent=bool(self.sent.get(self.current["id"])))
