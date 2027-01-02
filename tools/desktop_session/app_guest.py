# SPDX-License-Identifier: GPL-3.0-or-later
"""在临时客体内按普通菜单、文件、总线和终端依次启动应用。"""
from contextlib import contextmanager
import ctypes as c
import os
import struct
from pathlib import Path
import subprocess as sp
import tempfile
import time

import activation
from app_focus import acquire, await_process, console_command, console_ready, foreground, mapped_dialog
from app_geometry import SOURCE, read_layout
from app_plan import DESKTOP, MIME, PERSONAL, PHASES, ROUTES, TARGETS, invocation, personal_evidence
from protocol import KEYS, check, write

HOME = Path.home()
FOLDER = HOME / "archive"
TORRENT = HOME / "sample.torrent"


def prepare(g):
    g.run("gsettings", "set", "org.gnome.desktop.session", "idle-delay", "0")
    g.run("gsettings", "set", "org.gnome.desktop.search-providers", "disabled", "['org.gnome.Nautilus.desktop']")
    g.run("gsettings", "set", "org.gnome.nautilus.preferences", "default-folder-viewer", "list-view")
    FOLDER.mkdir()
    for i in range(7):
        (FOLDER / f"{i} sample.txt").write_text("Document\n")
    TORRENT.write_bytes(b"d4:infod6:lengthi32768e4:name8:Test.pdf12:piece lengthi32768e"
                        b"6:pieces20:123456789012345678907:privatei1eee")
    config = HOME / ".config/qBittorrent/qBittorrent.conf"
    config.parent.mkdir()
    config.write_text("[LegalNotice]\nAccepted=true\n[Preferences]\nGeneral\\SplashScreen=false\n"
                      "[BitTorrent]\nSession\\AddTorrentStopped=true\n")
    for app, mime in MIME.items():
        g.run("gio", "mime", mime, DESKTOP[app])


def instances(app):
    result = []
    for path in Path("/proc").iterdir():
        if not path.name.isdigit():
            continue
        try:
            if path.stat().st_uid == os.getuid() and (path / "exe").readlink().name == app:
                result.append(int(path.name))
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return result


@contextmanager
def watch_css(g, phase, app):
    """只观察实际加载时间段内的文件访问。结合唯一进程和控件读数复核。"""
    files = []
    if app != "nautilus" or phase not in TARGETS:
        yield files
        return
    folder = TARGETS[phase].removesuffix("-pink") + "-blue"
    root = g.MARKER.parent if phase == PERSONAL else g.BUNDLE
    source = root / "themes" / folder / "gtk-4.0"
    sheets = ["accent-widgets.css", "tokens.css"]
    if phase in ("soft", "enhanced"):
        sheets.extend(["surfaces.css", "tinted.css"])
    if phase == "soft":
        sheets.append("relaxed.css")
    css = HOME / ".config/gtk-4.0/gtk.css"
    check((source / sheets[0]).as_uri() in css.read_text(), "GTK 导入目标不匹配")
    libc = c.CDLL(None, use_errno=True)
    fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    check(fd >= 0, "GTK 读取事件监听失败")
    try:
        watched = {}
        for path in [css, *(source / name for name in sheets)]:
            wd = libc.inotify_add_watch(fd, os.fsencode(path), 0x20)
            check(wd >= 0 and wd not in watched, "GTK 读取来源不明")
            watched[wd] = path.name
        yield files
        try:
            raw = os.read(fd, 65536)
        except BlockingIOError:
            return
        for wd, mask, _, size in struct.iter_unpack("iIII", raw):
            check(wd in watched and mask == 0x20 and size == 0, "GTK 事件有遗漏")
            if watched[wd] not in files:
                files.append(watched[wd])
    finally:
        os.close(fd)


def exercise_apps(g, phase):
    try:
        service = g.ready_service()
        if phase == "apply":
            check(not g.MARKER.exists() and not g.watching(), "初始账号已部署")
            prepare(g)
            g.change("accent-color", "pink")
            g.change("color-scheme", "default")
        g.run("gnome-extensions", "enable", "foreground@themebridge.test")
        g.wait(g.recent, "观察器未启动", timeout=130)
        if phase == "active":
            g.wait(g.watching, "未见登录同步服务")
            g.chosen("ThemeBridge-soft-pink")
        windows, switches = [], {}
        source = g.ROOT / "tools/takeover/harbor.tbtheme"
        saved = HOME / ".config/themebridge/themes" / source.name
        for stage in PHASES[phase]:
            if stage == PERSONAL:
                check(not saved.exists() and not saved.is_symlink(), "初始账号已有同名个人主题")
                g.run(g.CLI, "import", source)
                result["imported"] = personal_evidence(source, saved)
            if stage in TARGETS and stage != "soft":
                _, switches[stage] = g.apply_style(stage, TARGETS[stage], first=False)
                g.chosen(TARGETS[stage])
            check((g.preference("accent-color"), g.preference("color-scheme")) == ("pink", "default"),
                  "测试账号外观偏好变化")
            for app, entry in ROUTES:
                windows.append(one(g, stage, app, entry))
                write(HOME / "entry.json", windows[-1])
            if stage == PHASES[phase][0]:
                terminal = next(w["terminal"] for w in windows if w["entry"] == "terminal")
                result = g.session_info(service, phase, terminal)
        result["windows"] = windows
        if phase == "apply":
            result["confirmed"], result["apply"] = g.apply_style("soft", "ThemeBridge-soft-pink", first=True)
            result["entry"] = g.chosen("ThemeBridge-soft-pink")
        elif phase == "active":
            result.update(watching=g.watching(), apply=switches.pop("enhanced"), switches=switches,
                          restore=dict(output=g.run(g.CLI, "restore"), userManager=g.user_environment()))
            result["retained"] = personal_evidence(source, saved)
        else:
            g.check_restored(result)
            result["retained"] = personal_evidence(source, saved)
        write(HOME / "result.json", result)
    except Exception:
        print(g.run("journalctl", "--user", "-b", "--no-pager", "-n", "25"))
        print("前台", g.foreground(), {app: instances(app) for app in DESKTOP})
        raise


def process(g, app, pid):
    proc = activation.inspect_process(pid, (*KEYS, "GTK_THEME", "QML2_IMPORT_PATH"))
    path = Path("/proc") / str(pid)
    mapped = activation.executable_files(path)
    proc["plugins"] = sorted(key for key, name in g.PLUGINS.items() if str(g.BUNDLE / name) in mapped)
    if str(g.GTK4_MODULE) in mapped:
        proc["plugins"].append("gtk4")
    libs = ("libgtk-4.so", "libadwaita-1.so", "libQt6Widgets.so", "libQt6Quick.so")
    proc["libraries"] = sorted(lib for lib in libs if any(Path(s).name.startswith(lib) for s in mapped))
    proc["parent"] = int((path / "stat").read_text().rpartition(") ")[2].split()[1])
    if app == "nautilus":
        proc["owner"] = activation.bus("GetConnectionUnixProcessID", "(s)", "org.gnome.Nautilus")[0]
    check(instances(app) == [pid] and proc["exe"] == app, "前台应用不是唯一实例")
    return proc


def console(g, args):
    # 交互式 Bash 可能先于 Console 映射就绪。每次单独握手，不能拿前一个终端的焦点放行。
    with tempfile.TemporaryDirectory(dir=HOME, prefix=".console-") as folder:
        ready, gate = Path(folder) / "pid", Path(folder) / "launch"
        os.mkfifo(gate, 0o600)
        start = time.monotonic_ns() // 1000
        sp.Popen(["kgx", "--", "bash", "-ic", console_command(args, ready, gate)])
        g.wait(lambda: ready.is_file() and ready.stat().st_size, "GNOME Console 未打开", timeout=145)
        pid = int(ready.read_text())
        path = Path("/proc") / str(pid)
        info = activation.inspect_process(pid, KEYS)
        parent = int((path / "stat").read_text().rpartition(") ")[2].split()[1])
        owner = activation.inspect_process(parent, ())
        check(info["exe"] == "bash" and owner["exe"] == "kgx", "交互式 Bash 不属于 Console")
        view = g.wait(lambda: console_ready(g.recent(), parent, start), "Console 未稳定映射至前台", timeout=60)
        check(activation.inspect_process(pid, KEYS) == info and activation.inspect_process(parent, ()) == owner,
              "等待期间终端进程变化")
        info.update(tty=str((path / "fd/0").readlink()), parent=parent, console=owner, view=view)
        with os.fdopen(os.open(gate, os.O_WRONLY | os.O_NONBLOCK), "w") as stream:
            sent = time.monotonic_ns() // 1000
            check(0 <= sent - view["stamp"] < 2000000, "终端前台证据过期")
            stream.write(f"{pid}\n")
        info.update(dispatched=sent, elapsed=round((sent - start) / 1e6, 3))
        return info


def one(g, phase, app, entry):
    def request(op, **extra):
        g.request(f"{phase}-{app}-{entry}-{op}", app=dict(application=app, entry=entry, phase=phase,
                                                          operation=op, **extra))

    def focused():
        view = g.recent()
        if foreground(view, pid, DESKTOP[app]):
            return view

    def identity():
        data = activation.inspect_process(pid, ())
        check(instances(app) == [pid] and data["exe"] == app, "切窗前后目标进程已变化")
        return {k: data[k] for k in ("pid", "ticks", "exe")}

    def after_input():
        now = time.monotonic() * 1e6
        return g.wait(lambda: v if (v := focused()) and v["stamp"] >= now else None,
                      "操作后未取得前台", timeout=25)

    g.wait(lambda: not instances(app), "已有实例没有退出", timeout=35)
    args = invocation(HOME.name, app, entry)
    record = dict(application=app, entry=entry, phase=phase, command=args, gtk=g.preference("gtk-theme"))
    if app == "qbittorrent":
        record["geometry"] = dict(SOURCE, prior=read_layout(HOME), priorAt=time.monotonic_ns() // 1000)
    if app == "nautilus":
        record["owned"] = activation.bus("NameHasOwner", "(s)", "org.gnome.Nautilus")[0]
        check(not record["owned"], "已有 Nautilus 总线实例")
    if entry == "file":
        from gi.repository import Gio
        path = FOLDER if app == "nautilus" else TORRENT
        mime = Gio.File.new_for_path(str(path)).query_info("standard::content-type", 0, None).get_content_type()
        record.update(mime=mime, association=Gio.AppInfo.get_default_for_type(mime, False).get_id())
        check(record["association"] == DESKTOP[app] and mime == MIME[app], "文件关联不符")
    with watch_css(g, phase, app) as opened:
        record.update(start=int(time.monotonic() * 1e6), hz=os.sysconf("SC_CLK_TCK"), prior=instances(app))
        check(not record["prior"], "触发入口之前已有实例")
        if entry == "menu":
            request("menu")
        elif entry == "terminal":
            record["terminal"] = console(g, args)
        elif entry == "file":
            # 某些文件处理器会继承 gio 的标准输出。等 gio 返回，不能等仍打开的窗口关闭管道。
            record["returncode"] = sp.run(args, check=True, timeout=50).returncode
        else:
            record["output"] = g.run(*args)
        pid = await_process(g.wait, instances, app)
        view, switched = acquire(g.wait, g.recent, identity, request, pid, DESKTOP[app], record["start"])
        if switched:
            record["switch"] = switched
    record.update(css=opened)
    if app == "nautilus" and entry == "menu":
        for op in ("folder", "retry"):
            request(op, view=view)
            try:
                view = g.wait(lambda: v if (v := focused()) and v["title"] == FOLDER.name else None,
                              "未从菜单新窗进入样例目录", timeout=6)
                break
            except TimeoutError:
                if op == "retry":
                    raise
                view = after_input()
    if app == "nautilus":
        check(view["title"] == FOLDER.name, "没有打开样例目录")
    if app == "qbittorrent" and entry == "file":
        if view["title"].startswith("qBittorrent"):
            view = g.wait(lambda: v if (v := focused()) and (v["title"] == "Test.pdf" or mapped_dialog(v)) else None,
                          "未见已映射的种子弹窗", timeout=25)
            target = mapped_dialog(view)
            if target:
                request("cycle", view=view, process=identity())
                view = g.wait(lambda: v if (v := focused()) and v["sequence"] == target else None,
                              "没有切到已映射的种子弹窗", timeout=25)
        check(view["title"] == "Test.pdf", "没有取得本地私有样本的添加窗口")
        record["dialog"] = view
        request("dialog", view=view)
        record["cancel"] = after_input()
        check(record["cancel"]["since"] == view["since"], "取消前种子窗口已变化")
        request("cancel", view=record["cancel"])
        view = g.wait(lambda: v if (v := focused()) and v["sequence"] != view["sequence"] else None,
                      "未返回主窗口")
    record.update(before=view, **process(g, app, pid))
    request("main", view=view)
    record["middle"] = after_input()
    request("active", view=record["middle"])
    record["after"] = after_input()
    record["last"] = process(g, app, pid)
    request("exit", view=record["after"])
    g.wait(lambda: not instances(app), "目标应用未退出", timeout=40)
    record.update(remaining=instances(app), exited=int(time.monotonic() * 1e6))
    if app == "qbittorrent":
        record["geometry"].update(saved=read_layout(HOME), savedAt=time.monotonic_ns() // 1000)
    return record
