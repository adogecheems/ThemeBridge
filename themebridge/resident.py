# SPDX-License-Identifier: GPL-3.0-or-later
"""用户打开检查窗口后，跟踪本次会话中已注册的桌面应用。"""
from threading import Thread

from gi.repository import Adw, Gio, GLib, Gtk

from . import APP_ID


def _registered_apps(bus):
    # 只向总线自身查询，不调用应用的方法，也不激活尚未启动的服务。
    reply = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
                          "org.freedesktop.DBus", "ListNames", None,
                          GLib.VariantType.new("(as)"), Gio.DBusCallFlags.NO_AUTO_START, 3000, None)
    names = set(reply.unpack()[0]) - {APP_ID}
    apps = {}
    for entry in Gio.AppInfo.get_all():
        name = (entry.get_id() or "").removesuffix(".desktop")
        if name in names and entry.should_show():
            apps[name] = entry
    return sorted(apps.items(), key=lambda item: item[1].get_display_name())


class RunningApps(Adw.AlertDialog):
    """按桌面入口和会话名称匹配。连接状态无法证明窗口已加载某个主题。"""

    def __init__(self, bus):
        super().__init__(heading="检查常驻应用", body="请保存工作，退出仍显示旧外观的应用。"
                         "只关窗可能让应用留在后台。")
        self.add_response("close", "关闭")
        self._watches = []
        self._closed = False
        self.connect("closed", self._cleanup)
        unavailable = "无法连接桌面会话。请用 themebridge processes 检查进程。"
        if bus is None or bus.is_closed():
            self._message(unavailable)
            return

        def load():
            try:
                apps = _registered_apps(bus)
            except GLib.Error:
                GLib.idle_add(self._message, unavailable)
            else:
                GLib.idle_add(self._show_apps, bus, apps)

        self._message("正在检查桌面会话…")
        Thread(target=load, daemon=True).start()

    def _message(self, text):
        if not self._closed:
            self.set_extra_child(Gtk.Label(label=text, wrap=True, justify=Gtk.Justification.CENTER,
                                           css_classes=["dim-label"]))

    def _show_apps(self, bus, apps):
        if self._closed:
            return
        if not apps:
            self._message("未找到已注册的桌面应用。其他程序可能仍在后台运行。")
            return
        self.set_body("请保存工作，退出仍显示旧外观的应用。等状态变为“已断开”再打开。")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        for name, entry in apps:
            row = Adw.ActionRow(title=entry.get_display_name(), use_markup=False, tooltip_text=name,
                                subtitle="正在检查")
            if entry.get_icon():
                row.add_prefix(Gtk.Image.new_from_gicon(entry.get_icon()))
            rows.append(row)

            def changed(connection, _name, owner=None, *, item=row):
                if self._closed:
                    return
                if connection is None or connection.is_closed():
                    item.set_subtitle("连接状态未知")
                else:
                    item.set_subtitle("仍在运行" if owner else "已断开")

            self._watches.append(Gio.bus_watch_name_on_connection(
                bus, name, Gio.BusNameWatcherFlags.NONE, changed, changed))
        box.append(Gtk.ScrolledWindow(child=rows, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      propagate_natural_height=True, max_content_height=220))
        box.append(Gtk.Label(label="仅显示打开此窗口时已注册的部分应用，无法判断实际外观。",
                             wrap=True, justify=Gtk.Justification.CENTER, css_classes=["dim-label"]))
        self.set_extra_child(box)

    def _cleanup(self, *_):
        self._closed = True
        for watch in self._watches:
            Gio.bus_unwatch_name(watch)
        self._watches.clear()
