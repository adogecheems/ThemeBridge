# SPDX-License-Identifier: GPL-3.0-or-later
"""Watch GNOME settings and switch between prebuilt GTK themes."""
import os
import signal
import subprocess
import sys
import time

from gi.repository import GLib, Gio


def start_watcher(app):
    # Memory/keyfile test environments launch their watcher explicitly.
    if os.environ.get("GSETTINGS_BACKEND", "dconf") != "dconf":
        return
    subprocess.Popen([app.executable, "watch"], cwd="/", start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


def watch(app):
    # 切换来源或迁移旧版时，原监听进程收到文件变化后才会释放锁。
    deadline = time.monotonic() + 2
    while True:
        try:
            with app.lock("watch"):
                return run_loop(app)
        except BlockingIOError:
            if time.monotonic() >= deadline:
                return
            time.sleep(.1)


def run_loop(app):
    loop = GLib.MainLoop()
    keyfile = os.environ.get("GSETTINGS_BACKEND") == "keyfile"
    pending = None
    stopped = False

    def active():
        with app.lock():
            return app.autostart.is_file() and app.integrated and not app.paths_changed

    def update():
        nonlocal pending
        pending = None
        try:
            if not active():
                loop.quit()
            else:
                app.sync(automatic=True)
        except (OSError, RuntimeError, ValueError) as exc:
            print(exc, file=sys.stderr)
        return GLib.SOURCE_REMOVE

    def queue(*_args):
        nonlocal pending
        if stopped or pending is not None:
            return
        # 手动启动的 keyfile 后端重写整份文件，保留原有的通知合并时间。
        # GNOME 的 dconf 按键写入，主循环空闲时就能同步最新选择。
        pending = GLib.timeout_add(120, update) if keyfile else GLib.idle_add(update)

    def stop():
        loop.quit()
        return GLib.SOURCE_CONTINUE

    if not active():
        return
    monitor = Gio.File.new_for_path(str(app.autostart)).monitor_file(Gio.FileMonitorFlags.NONE, None)
    termination = GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, stop)
    try:
        monitor.connect("changed", queue)
        app.desktop.listen(queue)
        queue()
        loop.run()
    finally:
        stopped = True
        monitor.cancel()
        GLib.source_remove(termination)
        if pending is not None:
            GLib.source_remove(pending)
