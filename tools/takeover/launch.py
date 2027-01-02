# SPDX-License-Identifier: GPL-3.0-or-later
"""仅用于断网沙箱中的三种真实应用。按实际实例核对窗口与控件。"""
from contextlib import contextmanager
import ctypes as c
import os
import struct
import subprocess
import time

from gi.repository import Gio
from themebridge import core, gtk_adapter, gtk_login, gtk_state, processes, qt_login
from themebridge.custom_gtk import overlay_sheets
from themebridge.diagnostics import TakeoverTarget
from tools.visual.files import key
from tools.visual.x11 import connect

from .applications import (APPS, DIRECTORY, OBSERVATIONS, TORRENT, command, expected_css, feedback, files_ready,
                           identify_app, read_frame)
from .contract import HOME, digest
from .window import Process, Window, dismiss, instances, until


def fixture(apps, run):
    if "nautilus" in apps:
        DIRECTORY.mkdir()
        for number in range(7):
            (DIRECTORY / f"{number} 文件.txt").write_text("城市设计\n")
        run("gsettings", "set", "org.gnome.nautilus.preferences", "default-folder-viewer", "list-view")
    if "qbittorrent" in apps:
        # 仅在无网络临时用户中打开私有样本，取消添加。没有 Tracker，也不创建传输。
        TORRENT.write_bytes(b"d4:infod6:lengthi32768e4:name8:Test.pdf12:piece lengthi32768e"
                            b"6:pieces20:123456789012345678907:privatei1eee")
        config = HOME / "config/qBittorrent/qBittorrent.conf"
        config.parent.mkdir()
        config.write_text("[LegalNotice]\nAccepted=true\n[Preferences]\nGeneral\\SplashScreen=false\n"
                          "[BitTorrent]\nSession\\AddTorrentStopped=true\n")
    for app in apps:
        spec = APPS[app]
        if spec.mime:
            run("gio", "mime", spec.mime, spec.desktop + ".desktop")


@contextmanager
def opens(style):
    # 只在目标窗启动期间监听既有文件，不拦截访问。inotify 不报告读取方 PID，
    # 必须和独立显示中的唯一实例、配置归属以及可区分的控件实测并用。
    files = []
    if not style:
        yield files
        return
    overlay = gtk_state.overlay_path(core.BUNDLE, HOME / "data/themebridge", core.CATALOG, style)
    paths = [HOME / "config/gtk-4.0/gtk.css", overlay, overlay.with_name("tokens.css"),
             *(overlay.with_name(name) for name in overlay_sheets(core.CATALOG.profiles[style]))]
    libc = c.CDLL(None, use_errno=True)
    fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    if fd < 0:
        raise OSError(c.get_errno(), "无法监听样式入口")
    try:
        watched = {}
        for path in paths:
            wd = libc.inotify_add_watch(fd, os.fsencode(path), 0x20)  # IN_OPEN
            if wd < 0 or wd in watched:
                raise RuntimeError("无法区分 GTK 样式来源")
            watched[wd] = path.name
        yield files
        try:
            data = os.read(fd, 65536)
        except BlockingIOError:
            data = b""
        for wd, mask, _, size in struct.iter_unpack("iIII", data):
            if mask != 0x20 or size or wd not in watched:
                raise RuntimeError("样式监测有遗漏或文件被替换")
            if watched[wd] not in files:
                files.append(watched[wd])
    finally:
        os.close(fd)


def dialog(win, dest):
    def other():
        return next((xid for xid in win.windows() if xid != win.xid), None)

    main = win.xid
    win.xid = until(other)
    popup = win.attributes(win.xid)
    if popup.width < 500 or popup.height < 400:
        raise RuntimeError("未找到种子文件对话框")
    win.x.XSetInputFocus(win.display, win.xid, 1, 0)
    win.capture(dest / "file.png", (popup.width, popup.height))
    key(win, "Escape")
    win.xid = main
    until(lambda: win.windows() == [main])
    win.x.XSetInputFocus(win.display, main, 1, 0)


def sample(win, dest, app, entry):
    size = APPS[app].size
    win.x.XMoveResizeWindow(win.display, win.xid, 0, 0, *size)
    win.x.XSync(win.display, False)
    win.move(2, 2)
    # 文件枚举可能晚于窗口映射。capture 最多等 25 秒，内容就绪且两帧一致才继续。
    ready = files_ready if app == "nautilus" else None
    if ready is None:
        time.sleep(.8)
    if app == "qbittorrent" and entry == "file":
        dialog(win, dest)
    until(lambda: win.windows() == [win.xid], 4)
    win.capture(dest / "main.png", size, ready=ready)
    if app == "nautilus":
        key(win, "Home")
        key(win, "Shift_L", "Down")
        win.move(450, 227)
    elif app == "qbittorrent":
        win.move(18, 55)
    else:
        win.move(600, 284)
    time.sleep(.35)
    win.capture(dest / "active.png", size, ready=ready)
    win.move(2, 2)
    until(lambda: win.windows() == [win.xid], 4)
    if instances(app) != {win.process.identity}:
        raise RuntimeError("当前实例存在其他窗口或身份已变化")


def target(app, entry, style, session, previous=None):
    choice = core.CATALOG.selection(style or "standard")
    return TakeoverTarget(APPS[app].framework, entry, choice["theme"], choice["variant"],
                          str(core.BUNDLE), session, previous)


def diagnose(record, bound, mark, bus):
    from themebridge import resident

    app = record["app"]
    main = record["main"]
    actual = identify_app(app, main)
    record["observed"] = actual
    controls = feedback(app, main, record["active"])
    record["feedback"] = controls
    if not record["requested"]:
        record["status"] = "baseline"
        return
    gtk = app == "nautilus"
    checks = [(gtk_login if gtk else qt_login).entry_evidence(bound, record["environment"], after_login=True)]
    if record["probe"] == record["requested"]:
        checks.append(bound.evidence("probe", "match", "独立 Kirigami 检查已核实，仅作对照"))
    if record["configured"]:
        checks.append(bound.evidence("config", "match", "部署记录、登录文件和桌面选择已核对"))
    if actual:
        choice = core.CATALOG.selection(actual)
        checks.append(bound.evidence("window", "observed", "实窗底色及分区独立取样",
                                     observed=(choice["theme"], choice["variant"])))
    else:
        checks.append(bound.evidence("window", "unknown", "实窗色阶无法匹配已知变体"))
    name, effect = OBSERVATIONS[app]
    checks.append(bound.control(name, effect, "match" if controls else "unknown", "实际控件交互对照"))
    if app == "kdeconnect-app" and actual and controls:
        checks.append(bound.evidence("quick", "match", "侧栏、卡片、标题栏及悬停与 Quick 样式匹配"))
    if gtk:
        checks.append(gtk_adapter.config_evidence(bound, HOME / "data", HOME / "config",
                                                   {"gtk-theme": record["gtkTheme"]}))
        if actual == record["requested"] and controls and record["css"] == expected_css(actual):
            checks.append(bound.evidence("libadwaita-profile", "match", "隔离启动期间按序打开受管样式，实窗分区与选区相符"))
        result = resident.check_registered(bus, APPS[app].service, bound, before=mark, evidence=checks)
    else:
        result = processes.check_instance(bound, before=mark, evidence=checks)
    record.update(status=result.status, reason=result.reason, nextStep=result.next_step,
                  component=result.component(name, effect),
                  evidence=[[item.stage, item.outcome, item.detail] for item in result.evidence])


def finish(win, app, starter):
    if app == "qbittorrent":
        key(win, "Control_L", "q")
    else:
        dismiss(win)
    # Nautilus 关窗后仍能驻留十余秒，等待自然退出，超时不能当成已重启。
    until(lambda: win.process.poll() is not None, 35)
    if starter.wait(timeout=10) or instances(app):
        raise RuntimeError("入口未正常退出或仍在后台运行")


def capture_app(folder, row, report, env, previous=None):
    from themebridge import resident

    phase, app, entry, mode = row
    request = report["request"]
    spec = APPS[app]
    style = None if phase in ("before", "after") else phase
    step = report["steps"][-1] if style else {}
    dest = folder / "-".join(row)
    dest.mkdir()
    action = command(app, entry, request["profile"])
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None) if spec.service else None
    if entry == "file":
        default = Gio.AppInfo.get_default_for_type(spec.mime, False)
        if not default or default.get_id() != spec.desktop + ".desktop":
            raise RuntimeError("默认文件关联不符")
    expected = set()
    prior = None
    if previous:
        old, old_starter = previous
        dismiss(old)
        until(lambda: not old.windows())
        expected = {old.process.identity}
        prior = target(app, entry, report["entries"][-1]["phase"], report["session"], old.process.identity)
        old.x.XCloseDisplay(old.display)
    if instances(app) != expected or (bus and resident.registered_instance(bus, spec.service)
                                      != (prior.instance if prior else None)):
        raise RuntimeError("启动前已有意外实例或旧实例已退出")
    base = target(app, entry, style, report["session"])
    mark = processes.launch_mark(prior or base)
    # 上一刻度结束后再启动，避免误判处于同一刻度的快速启动。
    time.sleep(2 / os.sysconf("SC_CLK_TCK"))
    with (dest / "application.log").open("wb") as log, opens(style if bus else None) as css:
        starter = subprocess.Popen(action, stdout=log, stderr=log, env=env)
        # 普通终端重开时，第二个命令进程可能先把请求转交给后台实例。
        if prior and starter.wait(timeout=15):
            raise RuntimeError("入口没有完成对原实例的激活")

        def current():
            found = instances(app)
            if starter.poll() not in (0, None) or len(found) > 1:
                raise RuntimeError("启动失败或出现多个应用进程")
            return next(iter(found), None)

        process = Process(until(current), app)
        conn = connect()
        try:
            win = Window(conn, process, 1)
            sample(win, dest, app, entry)
        except BaseException:
            conn[0].XCloseDisplay(conn[1])
            raise
    try:
        bound = processes.bind_instance(base, process.pid)
        if (bound.instance != process.identity or prior and prior.instance != bound.instance
                or bus and resident.registered_instance(bus, spec.service) != bound.instance):
            raise RuntimeError("无法核实应用窗口、总线和实例的归属")
        record = dict(phase=phase, app=app, entry=entry, mode=mode, requested=style,
                      configured=step.get("configured"), probe=step.get("probe"), css=css,
                      gtkTheme=step.get("gtkTheme"), command=action, desktop=spec.desktop,
                      busInstance=bound.instance if bus else None, mime=spec.mime if entry == "file" else None,
                      instance=bound.instance, xid=win.xid, startedAfter=mark.ticks, build=request["build"],
                      environment=process.environment(), plugins=process.plugins(), exited=False,
                      hashes={p.stem: digest(p) for p in dest.glob("*.png")},
                      main=read_frame(dest / "main.png", app), active=read_frame(dest / "active.png", app))
        if bus:
            # 只留激活方式，避免保存完整进程参数。相同的登录环境不能证明启动入口。
            args = (process.path / "cmdline").read_bytes().split(b"\0")
            record["serviceActivation"] = b"--gapplication-service" in args
        report["entries"].append(record)
        diagnose(record, bound, mark, bus)
        if mode == "hold":
            return win, starter
        finish(win, app, starter)
        record["exited"] = True
        if previous:
            if old_starter.wait(timeout=10):
                raise RuntimeError("原入口退出异常")
            report["entries"][-2]["exited"] = True
    finally:
        if mode != "hold":
            conn[0].XCloseDisplay(conn[1])
