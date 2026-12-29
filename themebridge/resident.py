# SPDX-License-Identifier: GPL-3.0-or-later
"""用户打开检查窗口后，跟踪本次会话中已注册的桌面应用。"""
import os
from threading import Thread

import gi
gi.require_version("Adw", "1")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gio, GLib, Gtk

from . import APP_ID
from .diagnostics import assess_takeover
from .processes import check_instance, process_identity


def _registration(bus, name, owner=None):
    """只向总线自身查询。名称被转交或进程更换时，不把旧结果归给新所有者。"""
    if (bus is None or bus.is_closed() or not isinstance(name, str) or not name.isprintable()
            or not Gio.dbus_is_name(name) or Gio.dbus_is_unique_name(name)):
        return None

    def lookup(method, key, result):
        return bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                             method, GLib.Variant("(s)", (key,)), GLib.VariantType.new(result),
                             Gio.DBusCallFlags.NO_AUTO_START, 3000, None).unpack()[0]

    try:
        current = lookup("GetNameOwner", name, "(s)")
        if not Gio.dbus_is_unique_name(current) or owner is not None and owner != current:
            return None
        if lookup("GetConnectionUnixUser", current, "(u)") != os.getuid():
            return None
        pid = lookup("GetConnectionUnixProcessID", current, "(u)")
        identity = process_identity(pid)
        if (identity and lookup("GetNameOwner", name, "(s)") == current
                and process_identity(pid) == identity):
            return current, identity
    except GLib.Error:
        pass
    return None


def registered_instance(bus, name, *, owner=None):
    """返回可供 TakeoverTarget 使用的 PID 与启动刻度。"""
    record = _registration(bus, name, owner)
    return record[1] if record else None


def check_registered(bus, name, target, *, before=None, evidence=(), owner=None):
    """先绑定总线所有者的实例，在检查两侧复核它仍然属于给定的会话名称。"""
    record = _registration(bus, name, owner) if target.instance else None
    if record and record[1] == target.instance:
        result = check_instance(target, before=before, evidence=evidence)
        if _registration(bus, name, record[0]) == record:
            return result
    return assess_takeover(target, [target.evidence(
        "instance", "unknown", "会话名称已断开、所有者已更换或无法核实目标进程")])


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
        self._owners = {}
        self._instances = {}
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
        self.set_body("点击应用核对进程。若仍显示旧外观，请保存工作后完全退出再重开。关窗或断开会话连接后，进程仍可能在后台运行。")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        rows = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE, css_classes=["boxed-list"])
        for name, entry in apps:
            row = Adw.ActionRow(title=entry.get_display_name(), use_markup=False, tooltip_text=name,
                                subtitle="正在检查")
            if entry.get_icon():
                row.add_prefix(Gtk.Image.new_from_gicon(entry.get_icon()))
            rows.append(row)
            row.connect("activated", self._inspect, bus, name)

            def changed(connection, _name, owner=None, *, item=row):
                if self._closed:
                    return
                self._owners[_name] = (owner, object())
                item.set_activatable(bool(owner))
                if connection is None or connection.is_closed():
                    item.set_subtitle("连接状态未知")
                else:
                    item.set_subtitle("已连接，点击核对实例" if owner else "已断开")

            self._watches.append(Gio.bus_watch_name_on_connection(
                bus, name, Gio.BusNameWatcherFlags.NONE, changed, changed))
        box.append(Gtk.ScrolledWindow(child=rows, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                      propagate_natural_height=True, max_content_height=220))
        box.append(Gtk.Label(label="仅显示打开此窗口时已注册的部分应用，无法判断实际外观。",
                             wrap=True, justify=Gtk.Justification.CENTER, css_classes=["dim-label"]))
        self.set_extra_child(box)

    def _inspect(self, item, bus, name):
        watch = self._owners.get(name)
        if not watch or not watch[0]:
            return
        item.set_activatable(False)
        item.set_subtitle("正在核对进程")

        def show(identity):
            if self._closed or self._owners.get(name) != watch:
                return
            item.set_activatable(True)
            if not identity:
                item.set_subtitle("所有者已变更或无法核对进程")
                return
            previous = self._instances.get(name)
            status = "当前进程" if not previous else "仍为原实例" if identity == previous else "已换为另一实例"
            self._instances[name] = identity
            item.set_subtitle(f"{status}，PID {identity[0]}")

        def load():
            GLib.idle_add(show, registered_instance(bus, name, owner=watch[0]))

        Thread(target=load, daemon=True).start()

    def _cleanup(self, *_):
        self._closed = True
        for watch in self._watches:
            Gio.bus_unwatch_name(watch)
        self._watches.clear()
