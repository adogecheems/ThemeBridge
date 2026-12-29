# SPDX-License-Identifier: GPL-3.0-or-later
"""只对本轮新建的私有 D-Bus 和 IBus 发送命令。"""
from contextlib import contextmanager
import os
from pathlib import Path
import socket
import struct
import subprocess
import time

from ..spec.validate import require


def owner(path):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(2)
        sock.connect(str(path))
        pid, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    require(uid == os.getuid() and pid > 0, "独立总线用户不符")
    return pid


def session(env):
    home = Path(env["HOME"])
    require(home.parent == Path("/tmp") and home.name.startswith("tb-workspace-")
            and home.resolve() == home and home == Path.home() and (home/"session.conf").is_file()
            and env.get("GSETTINGS_BACKEND") == "keyfile" and env.get("DBUS_SYSTEM_BUS_ADDRESS") == "disabled:"
            and not env.get("IBUS_ADDRESS"), "仅在全新的隔离会话运行输入法")
    for key, name in (("CONFIG", "config"), ("DATA", "data"), ("CACHE", "cache"), ("RUNTIME", "run")):
        require(env.get(f"XDG_{key}_HOME" if key != "RUNTIME" else "XDG_RUNTIME_DIR") == str(home/name)
                and (home/name).resolve() == home/name, "用户目录没有隔离")
    address = env["DBUS_SESSION_BUS_ADDRESS"]
    require(address.startswith("unix:path=/tmp/dbus-") and ";" not in address, "会话总线没有隔离")
    pid = owner(address.split(",")[0].removeprefix("unix:path="))
    daemon = Path(f"/proc/{pid}")
    args = (daemon/"cmdline").read_bytes().split(b"\0")
    require((daemon/"exe").resolve().name == "dbus-daemon" and b"--config-file" in args
            and args[args.index(b"--config-file")+1] == os.fsencode(home/"session.conf"), "拒绝非本轮会话总线")
    return pid


class InputMethod:
    def __init__(self, env, process, path, record):
        self.env, self.process, self.path, self.record = env, process, path, record

    def command(self, *args):
        require(self.process.poll() is None and owner(self.path) == self.process.pid
                and self.env["IBUS_ADDRESS"] == "unix:path="+str(self.path), "输入法实例已改变")
        return subprocess.run(["ibus", *args], env=self.env, capture_output=True, text=True, timeout=25)

    def check(self, name):
        result = self.command("engine")
        require(result.returncode == 0 and result.stdout.strip() == name, f"未确认输入法 {name}")
        return name

    def switch(self, name):
        result = self.command("engine", name)
        self.record["switches"].append(dict(request=name, status=result.returncode, warning=result.stderr))
        # 有的发行版在切换后设置键盘布局失败。必须另行回读当前引擎，并检查实际预编辑与正文。
        actual = self.check(name)
        self.record["switches"][-1]["actual"] = actual


@contextmanager
def private_ime(env, report):
    bus = session(env)
    path = Path(env["XDG_RUNTIME_DIR"])/"ibus-editor"
    require(not path.exists() and not path.is_symlink(), "输入法套接字已存在")
    address = "unix:path="+str(path)
    env.update(IBUS_ADDRESS=address, GTK_IM_MODULE="ibus", QT_IM_MODULE="ibus", QT_IM_MODULES="ibus")
    command = ["ibus-daemon", "--panel=disable", "--emoji-extension=disable", "--cache=none", "--address="+address]
    with subprocess.Popen(command, env=env) as process:
        record = report["ime"] = dict(provider="IBus", busPid=bus, pid=process.pid, switches=[])
        method = InputMethod(env, process, path, record)
        try:
            deadline = time.monotonic()+15
            while not path.is_socket():
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("私有输入法未启动")
                time.sleep(.05)
            require(method.command("address").stdout.strip() == address, "拒绝外部输入法")
            method.switch("xkb:us::eng")
            yield method
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
