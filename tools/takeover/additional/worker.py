# SPDX-License-Identifier: GPL-3.0-or-later
"""隔离启动普通程序，逐窗采集控件反馈并确认正常退出。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

from gi.repository import Gio
from tools.visual.files import key
from tools.visual.x11 import connect

from . import hover
from .images import item_center, measure
from .plan import PHASES, PLUGINS, SIZES, command, folder, plan, sources
from .routes import _fixtures, describe
from ..contract import HOME, ROOT, build_id, digest, write
from ..desktop import config, isolated, login, prepare, run, verify_selection
from ..faults.switch import publish
from ..faults.worker import mapped
from ..launch import opens
from ..review import apply_reviewed
from ..window import Process, Window, dismiss, instances, until

BUNDLE = ROOT / "build/bundle"
CLIPBOARD = """import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk
print(Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text())
"""


def saved_tasks(done):
    # Settings 会合并写入，等磁盘中的任务更新后再发下一次操作。
    expected = [{"name": "abc", "done": done}]

    def stored():
        if not (HOME / "config/daily-checklist.ini").is_file():
            return None
        return expected if checklist() == expected else None

    return until(stored, 5)


def checklist():
    raw = (HOME / "config/daily-checklist.ini").read_text()
    value = raw.split("tasks=", 1)[1].splitlines()[0]
    return json.loads(json.loads(value)) if value.startswith('"') else json.loads(value)


def properties(win):
    # 只查本次 Xvfb 的目标窗口，不读取其他进程的命令行。
    return run("xprop", "-id", str(win.xid), "WM_CLASS", "_NET_WM_NAME").splitlines()


def main_window(win, app):
    # Qt 5 编辑器会先显示一个小工具窗。等最大主窗稳定后再取焦点。
    def target():
        windows = win.windows()
        minimum = 1280 if app == "qmleasing-qt5" else 360
        candidates = [x for x in windows if win.attributes(x).width >= minimum]
        if not candidates or app != "qmleasing-qt5" and len(windows) != 1:
            return None
        return max(candidates, key=lambda x: win.attributes(x).width)

    win.xid = until(target)
    size = SIZES[app]
    win.x.XMoveResizeWindow(win.display, win.xid, 0, 0, *size)
    win.x.XRaiseWindow(win.display, win.xid)
    win.x.XSetInputFocus(win.display, win.xid, 1, 0)
    win.move(1, 1)
    time.sleep(.6)
    if target() != win.xid:
        raise RuntimeError("主窗口已更换")
    return size


def capture_main(win, dest, row, size):
    # 两帧相同不保证正文已出现。例如 Xournal++ 可先画出缩略图，再按最终缩放渲染纸张。
    # 只等待同一窗口的内容，不根据观察到的变体重试。留下每张未就绪的原图和原因。
    path = dest / "main.png"
    deadline = time.monotonic() + 8
    attempt = 0
    while True:
        win.capture(path, size)
        try:
            measure(path, row["application"], row["entry"], [0, 0, *size])
            return
        except ValueError as reason:
            if time.monotonic() >= deadline:
                raise
            attempt += 1
            interim = dest / f"loading-{attempt:02d}.png"
            path.rename(interim)
            print(interim.name, reason, flush=True)
            time.sleep(.25)


def interact(win, dest, row):
    app = row["application"]
    size = main_window(win, app)
    action = {}
    if app == "checklist":
        if row["phase"] == "before":
            for letter in "abc":
                key(win, letter)
            key(win, "Return")
        action["tasks"] = saved_tasks(False)
    capture_main(win, dest, row, size)
    action["before"] = properties(win)
    if app == "mediawriter":
        from .mediawriter import option_point
        point = option_point(dest / "main.png")
        # 只切换来源单选项，不进入下一页或触发下载、文件选择和写盘。
        win.click(*point)
        win.move(1, 1)
        action["option"] = point
    elif app == "qmleasing-qt5":
        win.click(1210, 50)
        key(win, "Control_L", "a")
        for digit in "730":
            key(win, digit)
        key(win, "Tab")
        win.click(1210, 50)
        key(win, "Control_L", "a")
        key(win, "Control_L", "c")
        action["duration"] = run(sys.executable, "-c", CLIPBOARD)
    elif app == "checklist":
        # 不同系统控件的高度有差别，第一行文字与复选框垂直居中。
        point = (31, item_center(dest / "main.png"))
        win.click(*point)
        action["checked"] = saved_tasks(True)
    else:
        action["hover"] = hover.capture(win, dest, app)
    if app not in hover.TARGETS:
        time.sleep(.24)
        win.capture(dest / "active.png", size)
    action["after"] = properties(win)
    if app == "checklist":
        win.click(*point)
        action["reset"] = saved_tasks(False)
    if win.property(win.xid, b"_NET_WM_PID") != [win.process.pid]:
        raise RuntimeError("目标窗口不再属于本次实例")
    return action


def collect(root, row, session, build):
    app, entry = row["application"], row["entry"]
    dest = root / folder(row)
    dest.mkdir()
    spec = describe(app, entry, HOME)
    exe = spec["exe"]
    if entry == "file":
        source = Gio.File.new_for_path(spec["file"])
        mime = source.query_info("standard::content-type", 0, None).get_content_type()
        default = Gio.AppInfo.get_default_for_type(mime, False)
        if mime != spec["mime"] or not default or default.get_id() != spec["appId"]:
            raise ValueError("文件类型或默认关联不符")
    if instances(exe):
        raise RuntimeError("普通启动前已存在旧实例")
    launch = command(app, entry)
    env = login()
    ticks = os.sysconf("SC_CLK_TCK")
    mark = time.clock_gettime_ns(time.CLOCK_BOOTTIME) * ticks // 1_000_000_000
    time.sleep(2 / ticks)
    style = row["style"] if app == "rygel-preferences" else None
    with (dest / "application.log").open("xb") as log, opens(style) as css:
        starter = subprocess.Popen(launch, stdout=log, stderr=log, env=env)

        def current():
            found = instances(exe)
            if starter.poll() not in (None, 0) or len(found) > 1:
                raise RuntimeError("普通入口启动失败或应用实例不唯一")
            return next(iter(found), None)

        process = Process(until(current), exe)
        conn = connect()
        try:
            win = Window(conn, process, 1)
            action = interact(win, dest, row)
            if instances(exe) != {process.identity}:
                raise RuntimeError("应用实例在截屏期间发生变化")
            libs = sorted({Path(parts[5]).name for line in (process.path / "maps").read_text().splitlines()
                           if len(parts := line.split(None, 5)) == 6 and "x" in parts[1]
                           and Path(parts[5]).name.startswith(("libQt", "libgtk-", "libadwaita", "libKF6Kirigami"))})
            plugins = {name: match for name, path in PLUGINS.items() if (match := mapped(process, BUNDLE / path))}
            record = dict(row, command=launch, session=session, manager=None, build=build,
                          pid=process.pid, ticks=process.identity[1], startedAfter=mark, xid=win.xid,
                          exe=(process.path / "exe").readlink().name, env=process.environment(),
                          mime=spec["mime"], desktop=spec["appId"], libraries=libs,
                          plugins=plugins, css=css, action=action, image=folder(row) + "/main.png",
                          hashes={name: digest(dest / (name + ".png")) for name in ("main", "active")})
            if app in ("vlc", "xournalpp"):
                key(win, "Control_L", "q")
            else:
                dismiss(win)
            until(lambda: process.poll() is not None, 20)
            if starter.wait(timeout=10) or instances(exe):
                raise RuntimeError("未正常关闭或存在后台实例")
            record["exited"] = True
        finally:
            conn[0].XCloseDisplay(conn[1])
    return record


def main(root):
    isolated()
    request = json.loads((root / "request.json").read_text())
    rows = plan(request["profile"], request["apps"], request["entries"])
    if (rows != request["plan"] or build_id(BUNDLE) != request["build"]
            or sources(request["apps"]) != request["sources"]):
        raise ValueError("构建或采集计划已改变")
    if "mediawriter" in request["apps"]:
        from .mediawriter import check_isolation
        check_isolation()
    prepare(request["profile"])
    _fixtures(HOME, HOME / "config")
    report = dict(request=request, session=uuid4().hex, before=config(), steps=[], rows=[])
    active = False
    try:
        for phase, style in PHASES.items():
            if style:
                step = {"style": style}
                apply_reviewed(run, login(), step, request["profile"], not active)
                active = True
                step["config"] = config()
                if not verify_selection(step["config"], style):
                    raise ValueError("部署与目标变体不符")
                report["steps"].append(step)
            if phase == "restored":
                report["restore"] = run(ROOT / "bin/themebridge", "restore", env=login())
                active = False
                report["after"] = config()
                if report["after"] != report["before"]:
                    raise ValueError("恢复后的配置与原设置不同")
            connection = connect()
            try:
                publish(connection, config()["gtk"].strip("'"))
                for row in rows:
                    if row["phase"] == phase:
                        print(folder(row), flush=True)
                        record = collect(root, row, report["session"], request["build"])
                        report["rows"].append(record)
                        write(root / "result.json", report)
            finally:
                connection[0].XCloseDisplay(connection[1])
        if build_id(BUNDLE) != request["build"] or sources(request["apps"]) != request["sources"]:
            raise ValueError("采集期间构建已改变")
        report["completed"] = True
        write(root / "result.json", report)
    finally:
        if active:
            run(ROOT / "bin/themebridge", "restore", env=login())


if __name__ == "__main__":
    main(Path(sys.argv[1]))
