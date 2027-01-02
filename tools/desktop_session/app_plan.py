# SPDX-License-Identifier: GPL-3.0-or-later
"""隔离桌面固定的测试项。只有这些动作可以通过串口传给虚拟显示。"""
from hashlib import sha256
import json

DESKTOP = {"kdeconnect-app": "org.kde.kdeconnect.app.desktop",
           "qbittorrent": "org.qbittorrent.qBittorrent.desktop", "nautilus": "org.gnome.Nautilus.desktop"}
MIME = {"qbittorrent": "application/x-bittorrent", "nautilus": "inode/directory"}
ROUTES = [("qbittorrent", "menu"), ("qbittorrent", "file"), ("kdeconnect-app", "menu"),
          ("nautilus", "menu"), ("nautilus", "file"), ("nautilus", "dbus"),
          *((name, "terminal") for name in DESKTOP)]
PERSONAL = "user-harbor-dawn"
TARGETS = {"soft": "ThemeBridge-soft-pink", "enhanced": "ThemeBridge-pink",
           "standard": "ThemeBridge-standard-pink", PERSONAL: "ThemeBridge-user-harbor-dawn-pink"}
PHASES = {"apply": ("before",), "active": tuple(TARGETS), "restored": ("restored",)}


def personal_evidence(source, saved=None):
    """原件保留格式，导入副本按主题库的紧凑格式核对。"""
    raw = source.read_bytes()
    content = json.dumps(json.loads(raw), ensure_ascii=False, separators=(",", ":")).encode()
    if saved is not None and (saved.is_symlink() or not saved.is_file() or saved.read_bytes() != content):
        raise ValueError("个人主题丢失或与导入前的定义不符")
    return dict(source=sha256(raw).hexdigest(), saved=sha256(content).hexdigest())


def valid_action(index, action, data):
    name, entry, phase = data["application"], data["entry"], data["phase"]
    operation = data["operation"]
    allowed = {"main", "active", "exit", "focus"}
    if entry == "menu":
        allowed.add("menu")
        if name == "nautilus":
            allowed.update(("folder", "retry"))
    if (name, entry) == ("qbittorrent", "file"):
        allowed.update(("cycle", "dialog", "cancel"))
    if (type(index) is not int or not 0 <= index < 6 or (name, entry) not in ROUTES
            or phase not in tuple(PHASES.values())[index % 3] or operation not in allowed
            or action != f"{phase}-{name}-{entry}-{operation}"):
        raise ValueError("无效应用或桌面动作")


def invocation(account, app, entry):
    root = f"/home/{account}"
    if entry == "menu":
        return []
    if entry == "terminal":
        return [app, f"{root}/archive"] if app == "nautilus" else [app]
    if entry == "file":
        return ["gio", "open", f"{root}/archive" if app == "nautilus" else f"{root}/sample.torrent"]
    if entry == "dbus":
        return ["gdbus", "call", "--session", "--dest", "org.gnome.Nautilus",
                "--object-path", "/org/gnome/Nautilus", "--method", "org.freedesktop.Application.Open",
                str([f"file://{root}/archive"]), "{}"]
    raise ValueError("入口未知")
