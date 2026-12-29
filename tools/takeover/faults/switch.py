# SPDX-License-Identifier: GPL-3.0-or-later
"""独立 GTK 3 进程。按住真实开关并读取模块添加的样式类，释放后再核实一次。"""
import json
from pathlib import Path
import struct
import subprocess
import sys

from ..contract import HOME, digest, write

OBSERVATION = HOME / "switch.json"


def application():
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    window = Gtk.Window()
    window.set_default_size(320, 180)
    switch = Gtk.Switch(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
    window.add(switch)
    window.connect("destroy", Gtk.main_quit)

    def report(event):
        context = switch.get_style_context()
        marker, color = context.lookup_color("tb_tab_checked_active")
        rect = switch.get_allocation()
        write(OBSERVATION, dict(event=event, pressed=context.has_class("themebridge-pressed"),
                               marked=marker, color=color.to_string() if marker else None,
                               theme=switch.get_settings().get_property("gtk-theme-name"),
                               center=[rect.x + rect.width // 2, rect.y + rect.height // 2],
                               xid=window.get_window().get_xid()))

    def event_after(widget, event):
        if event.type in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):
            GLib.idle_add(report, "press" if event.type == Gdk.EventType.BUTTON_PRESS else "release")

    switch.connect_after("event-after", event_after)
    window.show_all()
    GLib.idle_add(report, "ready")
    Gtk.main()


def publish(connection, name):
    # Xvfb 没有 GNOME 设置守护进程，按 XSettings 协议转发实测 GSettings 的主题名。
    x, display, _ = connection
    selection = x.XInternAtom(display, b"_XSETTINGS_S0", False)
    atom = x.XInternAtom(display, b"_XSETTINGS_SETTINGS", False)
    if x.XGetSelectionOwner(display, selection):
        raise RuntimeError("测试显示已有设置管理器")
    owner = x.XCreateSimpleWindow(display, x.XDefaultRootWindow(display), -3, -3, 1, 1, 0, 0, 0)
    x.XSetSelectionOwner(display, selection, owner, 0)
    encoded = name.encode()
    data = (struct.pack("<B3xII", 0, 1, 1) + struct.pack("<BxH", 1, 13) + b"Net/ThemeName\0\0\0"
            + struct.pack("<II", 1, len(encoded)) + encoded + bytes(-len(encoded) % 4))
    x.XChangeProperty(display, owner, atom, atom, 8, 0, data, len(data))
    x.XSync(display, False)
    if x.XGetSelectionOwner(display, selection) != owner:
        raise RuntimeError("无法转发 GTK 设置")


def capture(dest, state, mapped):
    from themebridge import core, processes
    from themebridge.engines import GTK3_MODULE
    from tools.visual.x11 import connect
    from ..desktop import login
    from ..window import Process, Window, close, until

    def observation(event):
        data = json.loads(OBSERVATION.read_text()) if OBSERVATION.exists() else {}
        return data if data.get("event") == event and data.get("xid") == win.xid else None

    OBSERVATION.unlink(missing_ok=True)
    conn = connect()
    action = ["bash", "--noprofile", "--norc", "-c", 'exec "$@"', "bash",
              sys.executable, "-m", "tools.takeover.faults.switch"]
    try:
        publish(conn, state["gtk"].strip("'"))
        with (dest / "application.log").open("wb") as log:
            starter = subprocess.Popen(action, env=login(), stdout=log, stderr=log)
            until(lambda: OBSERVATION.exists() or starter.poll() is not None)
            identity = processes.process_identity(starter.pid)
            if not identity:
                raise RuntimeError("开关实例未启动或无法识别")
            process = Process(identity, Path(sys.executable).resolve().name)
            win = Window(conn, process, 1)
            ready = until(lambda: observation("ready"))
            win.x.XMoveWindow(win.display, win.xid, 0, 0)
            win.move(*ready["center"])
            win.capture(dest / "main.png", (320, 180))
            win.button(True)
            pressed = until(lambda: observation("press"))
            win.capture(dest / "active.png", (320, 180))
            win.button(False)
            released = until(lambda: observation("release"))
            module = mapped(process, core.BUNDLE / GTK3_MODULE)
            environment = process.environment()
            close(win)
            if starter.wait(timeout=8):
                raise RuntimeError("开关窗口未正常结束")
            return dict(instance=process.identity, xid=win.xid, command=action, environment=environment,
                        ready=ready, press=pressed, release=released, module=module, exited=True,
                        hashes={p.stem: digest(p) for p in dest.glob("*.png")})
    finally:
        conn[0].XCloseDisplay(conn[1])


if __name__ == "__main__":
    from ..desktop import isolated
    isolated()
    application()
