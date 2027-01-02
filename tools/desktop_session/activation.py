# SPDX-License-Identifier: GPL-3.0-or-later
"""只记录本次会话新激活的服务和 Shell 主进程中的主题键。"""
import os
from pathlib import Path
import time


NAME = "org.themebridge.TestActivation"


def executable_files(process):
    """只接受进程实际执行映射的当前文件，排除旧版本、同名替换和只读映射。"""
    paths = set()
    for line in (process / "maps").read_text().splitlines():
        fields = line.split(None, 5)
        if len(fields) != 6 or "x" not in fields[1] or not fields[5].startswith("/"):
            continue
        name = fields[5]
        try:
            stat = Path(name).stat()
        except (FileNotFoundError, PermissionError):
            continue
        device = tuple(int(n, 16) for n in fields[3].split(":"))
        if int(fields[4]) == stat.st_ino and device == (os.major(stat.st_dev), os.minor(stat.st_dev)):
            paths.add(name)
    return paths


def service_file(executable):
    return f"[D-BUS Service]\nName={NAME}\nExec=/usr/bin/python3 {executable} activation\n"


def bus(method, signature, *values):
    from gi.repository import Gio, GLib
    conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    result = conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                            method, GLib.Variant(signature, values), None,
                            Gio.DBusCallFlags.NONE, 30000, None)
    return result.unpack()[0], conn


def serve():
    # 仅在客体内注册临时名称，采集结束后自然释放。
    result, conn = bus("RequestName", "(su)", NAME, 4)
    if result != 1:
        raise RuntimeError("测试激活服务已有所有者")
    until = time.monotonic() + 35
    done = Path.home() / "activation.done"
    while not done.exists() and time.monotonic() < until:
        time.sleep(.1)
    conn.close_sync(None)


def environment(path, keys):
    allowed = {key.encode() for key in keys}
    entries = dict(pair.split(b"=", 1) for pair in (path / "environ").read_bytes().split(b"\0")
                   if pair.partition(b"=")[0] in allowed)
    return {name: entries[name.encode()].decode() if name.encode() in entries else None for name in keys}


def inspect_process(pid, keys):
    path = Path("/proc") / str(pid)
    if pid <= 1 or path.stat().st_uid != os.getuid():
        raise ValueError("测试进程不属于当前账号")

    def ticks():
        return int((path / "stat").read_text().rpartition(") ")[2].split()[19])

    start = ticks()
    info = dict(pid=pid, ticks=start, exe=(path / "exe").readlink().name, env=environment(path, keys))
    if ticks() != start:
        raise ValueError("读取期间实例发生变化")
    return info


def activated(keys):
    done = Path.home() / "activation.done"
    done.unlink(missing_ok=True)
    try:
        if bus("StartServiceByName", "(su)", NAME, 0)[0] != 1:
            raise ValueError("没有取得新激活的总线进程")
        pid = bus("GetConnectionUnixProcessID", "(s)", NAME)[0]
        return inspect_process(pid, keys)
    finally:
        done.touch()
