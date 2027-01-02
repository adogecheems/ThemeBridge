# SPDX-License-Identifier: GPL-3.0-or-later
"""在专用 PID 命名空间中追踪目标实例，按窗口号、加载和实际操作核对。"""
import ctypes as c
import os
from pathlib import Path
import select
import subprocess
import time
import weakref

from themebridge import core, processes, qt_login
from themebridge.diagnostics import TakeoverTarget, assess_takeover
from themebridge.engines import GTK4_MODULE, REGISTRY
from tools.visual.x11 import Window as XWindow, connect

from .contract import HOME, KEYS, OLD, ROOT, color_delta, digest, identify, sample


def until(fn, limit=20):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        result = fn()
        if result:
            return result
        time.sleep(.08)
    raise TimeoutError(f"等待目标应用超时 {fn.__name__}")


def instance(path, app="kdeconnect-app"):
    try:
        if path.stat().st_uid != os.getuid() or (path / "exe").readlink().name != app:
            return None
        return processes.process_identity(int(path.name), proc=path.parent)
    except (FileNotFoundError, PermissionError, ProcessLookupError):
        return None


def instances(app="kdeconnect-app"):
    return {identity for path in Path("/proc").iterdir() if path.name.isdecimal()
            and (identity := instance(path, app))}


class Process:
    def __init__(self, identity, app="kdeconnect-app"):
        self.identity = identity
        self.pid = identity[0]
        self.path = Path("/proc") / str(self.pid)
        self.returncode = None
        # 先固定进程，再复核归属。退出时 exe 链接可能先消失，只有原 pidfd 可读才确认退出。
        fd = os.pidfd_open(self.pid)
        self._close = weakref.finalize(self, os.close, fd)
        if instance(self.path, app) != identity:
            self._close()
            raise RuntimeError("无法核实目标进程，权限或实例已改变")
        self._poller = select.poll()
        self._poller.register(fd, select.POLLIN)

    def poll(self):
        if self.returncode is None:
            events = self._poller.poll(0)
            if events:
                if not events[0][1] & select.POLLIN:
                    raise RuntimeError("无法确认原进程退出")
                self._close()
                self.returncode = 0
        return self.returncode

    def environment(self):
        allowed = {key.encode() for key in KEYS}
        return {key.decode(): value.decode() for field in (self.path / "environ").read_bytes().split(b"\0")
                if (key := field.partition(b"=")[0]) in allowed and (value := field.partition(b"=")[2])}

    def plugins(self):
        mapped = {Path(fields[-1]) for row in (self.path / "maps").read_text().splitlines()
                  if len(fields := row.split(None, 5)) == 6 and "x" in fields[1]}
        current = {key: REGISTRY[key].paths(core.BUNDLE, "")[0] for key in ("qt6", "quick", "kirigami")}
        current["gtk4-module"] = core.BUNDLE / GTK4_MODULE
        return dict(managed=sorted(k for k, lib in current.items() if lib in mapped),
                    old=sorted(p.name for p in mapped if p.is_relative_to(OLD) and p.suffix == ".so"))


class Window(XWindow):
    def windows(self):
        # gtk-launch 的辅助窗口可能在枚举和取属性之间销毁。只在读取窗口列表时锁定独立 Xvfb。
        children, count = c.POINTER(c.c_ulong)(), c.c_uint()
        root, parent = c.c_ulong(), c.c_ulong()
        self.x.XGrabServer(self.display)
        try:
            self.x.XQueryTree(self.display, self.root, c.byref(root), c.byref(parent),
                              c.byref(children), c.byref(count))
            return [xid for xid in children[:count.value] if self.attributes(xid).map_state == 2
                    and self.attributes(xid).width > 100
                    and self.property(xid, b"_NET_WM_PID") == [self.process.pid]]
        finally:
            if children:
                self.x.XFree(children)
            self.x.XUngrabServer(self.display)
            self.x.XFlush(self.display)

    def find(self):
        return next(iter(self.windows()), None)


class _Message(c.Structure):
    # XClientMessageEvent，XSendEvent 从 XEvent 联合体读取。
    _fields_ = [("type", c.c_int), ("serial", c.c_ulong), ("send", c.c_int),
                ("display", c.c_void_p), ("window", c.c_ulong), ("kind", c.c_ulong),
                ("format", c.c_int), ("data", c.c_long * 5), ("padding", c.c_long * 24)]


def dismiss(win):
    x, d = win.x, win.display
    if win.process.poll() is not None:
        raise RuntimeError("取样结束前目标进程已退出")
    event = _Message(type=33, window=win.xid, format=32, kind=x.XInternAtom(d, b"WM_PROTOCOLS", False))
    event.data[0] = x.XInternAtom(d, b"WM_DELETE_WINDOW", False)
    if not x.XSendEvent(d, win.xid, False, 0, c.byref(event)):
        raise RuntimeError("无法正常关闭临时窗口")
    x.XSync(d, False)


def close(win):
    dismiss(win)
    until(lambda: win.process.poll() is not None, 12)


def assess(record, session):
    theme = record["requested"]
    if theme is None:
        return "baseline", []
    choice = core.CATALOG.selection(theme)
    target = TakeoverTarget("kirigami", record["entry"], choice["theme"], choice["variant"],
                            str(core.BUNDLE), session, tuple(record["instance"]))
    evidence = [target.evidence("config", "match" if record["configured"] else "unknown", "核对应用记录和 GTK 入口"),
                target.evidence("instance", "new", "在本次操作后启动，窗口属于新实例"),
                qt_login.entry_evidence(target, record["environment"], after_login=True)]
    if record["probe"] == theme:
        evidence.append(target.evidence("probe", "match", "独立检查命中所选变体"))
    for component in ("quick", "kirigami"):
        loaded = component in record["plugins"]["managed"]
        evidence.append(target.evidence(component, "match" if loaded else "unknown", f"{component} 进程映射检查"))
    actual = identify(record["devices"])
    if actual:
        selected = core.CATALOG.selection(actual)
        evidence.append(target.evidence("window", "observed", "侧栏两处、标题栏、窗口、卡片取色",
                                        observed=(selected["theme"], selected["variant"])))
    else:
        evidence.append(target.evidence("window", "unknown", "取色无法匹配目标变体"))
    changed = color_delta(record["devices"]["card"], record["hover"]["card"]) > 1
    evidence.append(target.evidence("control", "match" if changed else "unknown", "卡片悬停反馈核对"))
    result = assess_takeover(target, evidence)
    return result.status, [[item.stage, item.outcome] for item in evidence]


def capture(folder, phase, entry, style, login, request, configured, probe, session):
    if instances():
        raise RuntimeError("已有实例仍在运行，不能用作重开证据")
    dest = folder / f"{phase}-{entry}"
    dest.mkdir()
    if entry == "menu":
        command = ["gtk-launch", "org.kde.kdeconnect.app"]
    else:
        # 与正对照共用原生生成器输出。负例在生成器之后模拟旧工具强制改选样式。
        override = ""
        if request["profile"] in ("override", "combined"):
            override = f'. "{HOME}/override.sh"\n'
        program = 'exec "$1" run kdeconnect-app' if entry == "run" else "exec kdeconnect-app"
        command = ["bash", "--noprofile", "--norc", "-c", override + program, "bash", ROOT / "bin/themebridge"]
    with (dest / "application.log").open("wb") as log:
        starter = subprocess.Popen(command, stdout=log, stderr=log, env=login)
        try:
            def new_app():
                if starter.poll() not in (None, 0):
                    raise RuntimeError(f"入口启动失败，见 {dest}")
                current = instances()
                if len(current) > 1:
                    raise RuntimeError("多实例无法确认")
                return next(iter(current), None)

            process = Process(until(new_app))
            connection = connect()
            try:
                win = Window(connection, process, 1)
                size = (945, 685)
                win.x.XMoveResizeWindow(win.display, win.xid, 0, 0, *size)
                win.x.XSync(win.display, False)
                win.move(2, 2)
                time.sleep(.6)
                win.capture(dest / "devices.png", size)
                win.move(600, 284)
                time.sleep(.35)
                win.capture(dest / "hover.png", size)
                if win.property(win.xid, b"_NET_WM_PID") != [process.pid]:
                    raise RuntimeError("所属窗口已更换")
                record = dict(phase=phase, entry=entry, requested=style, configured=configured, probe=probe,
                              instance=process.identity, xid=win.xid, executable=(process.path / "exe").readlink().name,
                              environment=process.environment(), plugins=process.plugins(), build=request["build"],
                              hashes={part: digest(dest / f"{part}.png") for part in ("devices", "hover")},
                              devices=sample(dest / "devices.png"), hover=sample(dest / "hover.png"))
                record["status"], record["evidence"] = assess(record, session)
                close(win)
                record["exited"] = True
            finally:
                connection[0].XCloseDisplay(connection[1])
            if starter.wait(timeout=10):
                raise RuntimeError("启动进程异常退出")
            return record
        finally:
            # 只在专属沙箱内测试。未正常退出时保留失败，由命名空间统一清理。
            starter.poll()
