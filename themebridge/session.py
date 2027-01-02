# SPDX-License-Identifier: GPL-3.0-or-later
"""在桌面部署事务内更新当前用户服务管理器。旧进程和传统总线的激活表保持原状。"""
from dataclasses import dataclass
import os
from pathlib import Path
import pwd
import re
import shlex
import subprocess
import tempfile

from gi.repository import Gio, GLib

from . import gtk_login, qt_login
from .engines import GTK3_MODULE, GTK4_LOADER


_BUS = "org.freedesktop.DBus"
_SYSTEMD = "org.freedesktop.systemd1"
_INTERFACE = _SYSTEMD + ".Manager"
_GENERATOR = "/usr/lib/systemd/user-environment-generators/30-systemd-environment-d-generator"
_KEYS = frozenset((*qt_login.ACTIVATION_KEYS, "GTK3_MODULES", "GIO_EXTRA_MODULES", "GTK_THEME"))
_UNAVAILABLE = "无法核实用户服务管理器，快速重新登录可能仍沿用旧设置。请保存工作，完整注销并重新登录，再从原入口复查。"


def notice(status):
    if status == "unavailable":
        return _UNAVAILABLE
    if status == "refresh":
        return ("用户服务管理器将重读用户单元和登录设置。已运行的桌面和终端可能仍沿用旧设置。"
                "其他总线激活入口需单独复查。")
    return ""


class UserManager:
    """锁定本用户总线上的唯一所有者，禁止自动激活和转发给替换后的实例。"""
    def __init__(self, bus, config, data):
        self.bus = bus
        self.config = config
        self.data = data
        self.owner = self._lookup("GetNameOwner", _SYSTEMD, "(s)")
        if (not Gio.dbus_is_unique_name(self.owner)
                or self._lookup("GetConnectionUnixUser", self.owner, "(u)") != os.getuid()):
            raise RuntimeError("无法核对用户服务管理器归属")
        self.scope = self._lookup("GetId", None, "(s)") + self.owner
        self.initial = self.read()

    def _lookup(self, name, value, result):
        arg = GLib.Variant("(s)", (value,)) if value is not None else None
        reply = self.bus.call_sync(_BUS, "/org/freedesktop/DBus", _BUS, name, arg,
                                   GLib.VariantType.new(result),
                                   Gio.DBusCallFlags.NO_AUTO_START, 3000, None)
        return reply.unpack()[0]

    def _call(self, method, args=None, *, properties=False):
        if self._lookup("GetNameOwner", _SYSTEMD, "(s)") != self.owner:
            raise RuntimeError("用户服务管理器已更换，请重新检查")
        return self.bus.call_sync(self.owner, "/org/freedesktop/systemd1",
                                  _BUS + ".Properties" if properties else _INTERFACE, method, args,
                                  GLib.VariantType.new("(v)" if properties else "()"),
                                  Gio.DBusCallFlags.NO_AUTO_START, 15000 if method == "Reload" else 3000, None)

    def read(self):
        reply = self._call("Get", GLib.Variant("(ss)", (_INTERFACE, "Environment")), properties=True)
        allowed = _KEYS | {"HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR"}
        env = {name: value for item in reply.unpack()[0]
               for name, sep, value in (item.partition("="),) if sep and name in allowed}
        home = Path.home()
        if (env.get("HOME") != str(home)
                or env.get("XDG_RUNTIME_DIR") != os.environ.get("XDG_RUNTIME_DIR")
                or Path(env.get("XDG_CONFIG_HOME") or home / ".config") != self.config
                or Path(env.get("XDG_DATA_HOME") or home / ".local/share") != self.data):
            raise RuntimeError("用户服务管理器与当前配置目录不符")
        return {key: env[key] for key in _KEYS if key in env}

    def reload(self):
        self._call("Reload")

    def update(self, unset, assignments):
        if not set(unset) <= _KEYS or any(item.partition("=")[0] not in _KEYS for item in assignments):
            raise ValueError("不会改写无关的用户服务环境")
        self._call("UnsetAndSetEnvironment", GLib.Variant("(asas)", (unset, assignments)))


def connect(config, data):
    """仅接受本机当前账号的标准用户总线，临时家目录、私有总线和隔离设置后端不连接。"""
    uid = os.getuid()
    runtime = f"/run/user/{uid}"
    address = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
    if (not uid or uid != os.geteuid() or os.environ.get("GSETTINGS_BACKEND", "dconf") != "dconf"
            or os.environ.get("XDG_RUNTIME_DIR") != runtime
            or not re.fullmatch(f"unix:path={runtime}/bus(,guid=[a-fA-F0-9]{{32}})?", address)):
        return None
    try:
        if pwd.getpwuid(uid).pw_dir != str(Path.home()):
            return None
        flags = Gio.DBusConnectionFlags
        bus = Gio.DBusConnection.new_for_address_sync(
            address, flags.AUTHENTICATION_CLIENT | flags.MESSAGE_BUS_CONNECTION, None, None)
        return UserManager(bus, config, data)
    except (GLib.Error, KeyError, OSError, RuntimeError, ValueError):
        return None


def _keys(state):
    keys = set()
    if state:
        if "qt" in state.get("providers", ("qt",)):
            keys.update(qt_login.ACTIVATION_KEYS)
            if "qt_login" not in state:
                keys.discard("QML2_IMPORT_PATH")
        if state.get("gtk3_module"):
            keys.add("GTK3_MODULES")
        if state.get("gtk4_module"):
            keys.add("GIO_EXTRA_MODULES")
        if state.get("gtk_clear_theme"):
            keys.add("GTK_THEME")
    return keys


def check_record(state):
    if "activation" not in state:
        return
    record = state["activation"]
    if (not isinstance(record, dict) or set(record) != {"scope", "last", "overrides"}
            or not isinstance(record["scope"], str) or not record["scope"]
            or not all(isinstance(record[name], dict) and record[name].keys() <= _keys(state)
                       and all(isinstance(v, str) and "\0" not in v for v in record[name].values())
                       for name in ("last", "overrides"))):
        raise RuntimeError("用户服务环境的恢复记录无效，已保留原配置")


def _generated(files):
    # 恢复时适配器可能已卸载。仅运行固定的系统生成器，保留真实 HOME 用于路径展开。
    with tempfile.TemporaryDirectory(prefix="themebridge-session-") as tmp:
        folder = Path(tmp) / "environment.d"
        folder.mkdir()
        for name, text in files.items():
            path = folder / name
            if text is None:
                path.symlink_to("/dev/null")
            else:
                path.write_text(text)
        try:
            result = subprocess.run([_GENERATOR], env={"XDG_CONFIG_HOME": tmp, "HOME": str(Path.home())},
                                    check=True, text=True, capture_output=True, timeout=5)
            return {name: value for item in shlex.split(result.stdout)
                    for name, sep, value in (item.partition("="),) if sep and name in _KEYS}
        except (OSError, ValueError, subprocess.SubprocessError):
            raise RuntimeError("无法核实用户服务的登录设置，已保留原配置") from None


def _without_prefix(state, key, value):
    """保留接管后追加的其他路径。只剥离本次部署已知的完整前缀。"""
    if not value:
        return value
    bundle = Path(state["bundle"])
    if key == "GTK3_MODULES":
        prefix = str(bundle / GTK3_MODULE)
    elif key == "GIO_EXTRA_MODULES":
        prefix = str((bundle / GTK4_LOADER).parent)
    elif key in ("QT_PLUGIN_PATH", "QML_IMPORT_PATH", "QML2_IMPORT_PATH"):
        env = qt_login.application_environment(bundle, {})
        prefix = env["QML_IMPORT_PATH" if key == "QML2_IMPORT_PATH" else key]
    else:
        return value
    return None if value == prefix else value.removeprefix(prefix + ":")


def _base(manager, old, keys, generated, unmanaged):
    # 上次目标只用于判断归属。完整登录后，恢复时采用当前第三方文件，不能套用旧实例的覆盖。
    previous = (old or {}).get("activation", {})
    overrides = previous["overrides"] if previous.get("scope") == manager.scope else {}
    last = previous.get("last", generated)
    owned = _keys(old)
    base = {}
    for key in keys:
        current = manager.initial.get(key)
        if key in owned and current == last.get(key, generated.get(key)):
            value = overrides.get(key, unmanaged.get(key))
        elif key in owned and current == generated.get(key):
            value = unmanaged.get(key)
        elif key in owned:
            value = _without_prefix(old, key, current)
        else:
            value = manager.initial.get(key, unmanaged.get(key))
        if value is not None:
            base[key] = value
    return base


@dataclass
class Activation:
    manager: UserManager
    keys: set
    desired: dict
    generated: dict
    previous: dict
    refresh: bool
    started: bool = False

    def _change(self, current, target, generated):
        unset, assign = [], []
        for key in sorted(self.keys):
            if current.get(key) == target.get(key):
                continue
            # 能由生成器提供的值只需撤下覆盖。否则保留本管理器原有的临时设置。
            if key not in target or target.get(key) == generated.get(key):
                unset.append(key)
            else:
                assign.append(f"{key}={target[key]}")
        if unset or assign:
            latest = self.manager.read()
            if any(latest.get(k) != current.get(k) for k in self.keys):
                raise RuntimeError("写入前用户服务的环境已改变，请重新检查")
            self.manager.update(unset, assign)
        self.verify(target)

    def verify(self, target=None):
        target = self.desired if target is None else target
        actual = self.manager.read()
        if any(actual.get(k) != target.get(k) for k in self.keys):
            raise RuntimeError("用户服务的登录设置未按预期更新，请重新检查")

    def commit(self):
        if self.manager.read() != self.manager.initial:
            raise RuntimeError("预检后用户服务的环境已改变，请重新检查")
        if not self.refresh:
            return
        self.started = True
        self.manager.reload()
        current = self.manager.read()
        if any(current.get(k) not in (self.manager.initial.get(k), self.generated.get(k), self.desired.get(k))
               for k in self.keys):
            raise RuntimeError("刷新期间用户服务的环境已改变，请重新检查")
        self._change(current, self.desired, self.generated)

    def undo(self):
        if not self.started:
            return
        try:
            current = self.manager.read()
            self.manager.reload()
            # 文件已回滚。重读前后都可能发生外部改选，只撤回仍与此次写入相符的键。
            refreshed = self.manager.read()
            before = {}
            for key in self.keys:
                if refreshed.get(key) not in (current.get(key), self.previous.get(key)):
                    value = refreshed.get(key)
                elif current.get(key) not in (self.desired.get(key), self.generated.get(key)):
                    value = current.get(key)
                else:
                    value = self.manager.initial.get(key)
                if value is not None:
                    before[key] = value
            self._change(refreshed, before, self.previous)
        except (GLib.Error, RuntimeError):
            raise RuntimeError("无法核实用户服务环境已撤回，请保存工作并完整注销后重新登录") from None


def prepare(manager, old, new, original, changes):
    """只在用户明确应用、迁移或恢复时调用。自动同步不刷新会话。"""
    if manager is None:
        # 暂时无法核实时也保留仍在接管范围内的恢复值。重连时还需核对原实例和当前值。
        previous = (old or {}).get("activation")
        if previous and new:
            active = _keys(new)
            new["activation"] = {"scope": previous["scope"], **{
                name: {k: v for k, v in previous[name].items() if k in active}
                for name in ("last", "overrides")}}
        return None
    files = original.copy()
    final = original.copy()
    changed = False
    for path, before, after in changes:
        if path.parent.name == "environment.d":
            files.pop(path.name, None)
            if after is None:
                final.pop(path.name, None)
            else:
                final[path.name] = after
        elif path.name != "themebridge-sync.desktop":
            continue
        changed |= before != after
    keys = _keys(old) | _keys(new)
    unmanaged = _generated(files)
    generated = _generated(final) if final != files else unmanaged
    previous = (generated if original == final else unmanaged if original == files else _generated(original))
    base = _base(manager, old, keys, previous, unmanaged)
    desired = base.copy()
    if new:
        active = _keys(new)
        overrides = {k: base[k] for k in active if k in base and base[k] != unmanaged.get(k)}
        bundle = Path(new["bundle"])
        desired.update({k: generated[k] for k in active if k in generated})
        if "qt" in new["providers"]:
            qt = qt_login.activation_plan(bundle, manager.scope, base)
            adjusted = {key: value for key, _, value in qt.changes}
            for key in overrides.keys() & set(qt_login.ACTIVATION_KEYS):
                desired[key] = adjusted.get(key, overrides[key])
        if "GTK3_MODULES" in overrides:
            module = str(bundle / GTK3_MODULE)
            desired["GTK3_MODULES"] = module + (":" + overrides["GTK3_MODULES"] if overrides["GTK3_MODULES"] else "")
            if gtk_login.entry_mismatch(bundle, "gtk3", desired):
                raise RuntimeError("用户服务环境中的 GTK 3 模块与接管设置冲突，已保留原配置")
        if "GIO_EXTRA_MODULES" in overrides:
            folder = str((bundle / GTK4_LOADER).parent)
            existing = overrides["GIO_EXTRA_MODULES"]
            desired["GIO_EXTRA_MODULES"] = folder + (":" + existing if existing else "")
            if gtk_login.entry_mismatch(bundle, "gtk4", desired):
                raise RuntimeError("用户服务环境中的 GTK 4 模块与接管设置冲突，已保留原配置")
        new["activation"] = dict(scope=manager.scope, overrides=overrides,
                                 last={k: desired[k] for k in active if k in desired})
    refresh = changed or any(manager.initial.get(k) != desired.get(k) for k in keys)
    return Activation(manager, keys, desired, generated, previous, refresh)
