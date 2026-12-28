#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""为当前用户管理 ThemeBridge Qt 独立安装及四个 Qt 会话变量。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

project = Path(__file__).resolve().parent
data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
target = data / "ThemeBridgeQt"
conf = config / "environment.d/98-themebridgeqt.conf"
marker = ".themebridgeqt-installed.json"
styles = {"QT_STYLE_OVERRIDE": "ThemeBridgeQt", "QT_QUICK_CONTROLS_STYLE": "ThemeBridgeQt"}
search = {"QT_PLUGIN_PATH": [str(target / "qt6"), str(target / "qt5")],
          "QML_IMPORT_PATH": [str(target / "qml")]}
keys = {*styles, *search}


def manifest(root):
    contents = {}
    for path in root.rglob("*"):
        if path.is_symlink():
            raise SystemExit(f"安装目录中存在意外的符号链接 {path}")
        if path.is_file() and path != root / marker:
            contents[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return contents


def managed_install():
    if target.is_symlink() or conf.is_symlink():
        raise SystemExit("安装目标是符号链接，已停止替换。")
    if not target.exists() and not conf.exists():
        return None
    if not (target / marker).is_file():
        raise SystemExit(f"{target} 或 {conf} 中已有其他安装，已保留。")
    state = json.loads((target / marker).read_text())
    if (manifest(target) != state["files"] or not conf.is_file()
            or conf.read_text() != state["conf"]):
        raise SystemExit(f"{target} 或 {conf} 中的文件已修改，已保留本地更改。")
    return state


def session_env():
    raw = subprocess.check_output(["systemctl", "--user", "show-environment", "-o", "json"])
    current = json.loads(raw)
    return {key: current.get(key) for key in keys}


def in_session(values):
    if not values:
        return
    subprocess.run(["dbus-update-activation-environment", "--systemd",
                    *(f"{key}={value or ''}" for key, value in values.items())], check=True)
    missing = [key for key, value in values.items() if value is None]
    if missing:
        subprocess.run(["systemctl", "--user", "unset-environment", *missing], check=True)


def install(old, current):
    if not target.is_absolute() or any(x in str(target) for x in ':\n"$\\'):
        raise SystemExit("XDG_DATA_HOME 需要使用不含特殊字符的绝对路径。")
    lines = ["# Managed by themebridge-qt/install.py"]
    active = styles.copy()
    for key, paths in search.items():
        prefix = ":".join(paths)
        lines.append(f'{key}="{prefix}' + "${" + key + ":+:$" + key + '}"')
        inherited = (current.get(key) or "").split(":")
        active[key] = ":".join(paths + [p for p in inherited if p and p not in paths])
    lines.extend(f"{key}={value}" for key, value in styles.items())
    # 缩放只在登录时按当时的环境决定，避免覆盖现有会话的手动倍率。
    settings = "\n".join(lines) + "\n" + (project / "hidpi.conf").read_text()
    previous = old["previous"] if old and old["previous"] else current
    data.mkdir(parents=True, exist_ok=True)
    conf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=data, prefix=".ThemeBridgeQt-") as tmp:
        stage = Path(tmp) / "new"
        for part in ("qt5", "qt6", "qml"):
            shutil.copytree(project / "build" / part, stage / part)
        for name in ("qt5/styles/libthemebridgeqt5.so", "qt6/styles/libthemebridgeqt6.so",
                     "qml/ThemeBridgeQt/Theme/libthemebridgeqttheme.so", "qml/ThemeBridgeQt/qmldir"):
            if not (stage / name).is_file():
                raise SystemExit(f"缺少 {name}，请先运行 ./build.sh。")
        state = {"previous": previous, "active": active,
                 "files": manifest(stage), "conf": settings}
        (stage / marker).write_text(json.dumps(state, indent=2))
        with tempfile.NamedTemporaryFile(mode="w", dir=conf.parent, delete=False) as out:
            out.write(settings)
        backup = Path(tmp) / "old"
        try:
            if old:
                target.rename(backup)
            stage.rename(target)
            Path(out.name).replace(conf)
        except BaseException:
            if not stage.exists():
                target.rename(stage)
            if backup.exists():
                backup.rename(target)
            Path(out.name).unlink(missing_ok=True)
            raise
    print(f"已安装 ThemeBridge Qt 到 {target}，配置文件为 {conf}。重新登录后启用自动缩放。")
    if current:
        in_session(active)


def remove(old, current):
    if not old:
        return
    if current and old["previous"]:
        in_session({key: old["previous"][key] for key in keys
                    if current[key] == old["active"][key]})
    conf.unlink()
    shutil.rmtree(target)
    print(f"已移除 {target} 和 {conf}。重新登录后恢复原缩放设置。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--remove", action="store_true", help="移除独立安装并恢复原有用户环境")
    parser.add_argument("--offline", action="store_true", help="仅管理文件，跳过 D-Bus 和 systemd")
    args = parser.parse_args()
    old = managed_install()
    current = {} if args.offline else session_env()
    (remove if args.remove else install)(old, current)
