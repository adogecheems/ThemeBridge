# SPDX-License-Identifier: GPL-3.0-or-later
"""逐阶段核对 X11 测试账号的登录生成器、真实入口与恢复提示。"""
from pathlib import Path
import re

from . import NEGATIVE
from ..contract import HOME, OLD
from ..faults.audit import require


def private_restore(output):
    require(isinstance(output, str) and "已恢复" in output and "完整注销" in output
            and "重新登录" in output, "私有总线恢复后未说明需要完整注销并重新登录")


def check_login(report, profile, root):
    """两种账号只预置一份用户样式，已有设置账号另有四个 Qt 键。"""
    private_restore(report["restore"])
    existing = profile in ("existing", "combined")
    prior = dict(QT_PLUGIN_PATH=f"{HOME}/other tools:{HOME}/plugins", QML_IMPORT_PATH=f"{HOME}/modules",
                 QT_STYLE_OVERRIDE="Fusion", QT_QUICK_CONTROLS_STYLE="Basic") if existing else {}
    initial = report["before"]
    original = "config/environment.d/80-existing.conf"
    filenames = {"config/gtk-4.0/gtk.css"} | ({original} if existing else set())
    require(initial["generated"] == prior and initial["gtk"] == "'Adwaita'" and not initial["entries"]
            and initial["files"].keys() == filenames and initial == report["after"]
            and all(re.fullmatch("[0-9a-f]{64}", h) for h in initial["files"].values()),
            "原有 GTK 选择、第三方登录配置或恢复结果不符")
    bundle = Path(root) / "build/bundle"
    require(bundle.is_absolute(), "缺少受测构建的原始位置")
    managed = dict(QT_PLUGIN_PATH=f"{bundle}/qt/qt6:{bundle}/qt/qt5", QML_IMPORT_PATH=f"{bundle}/qt/qml",
                   QT_STYLE_OVERRIDE="ThemeBridgeQt", QT_QUICK_CONTROLS_STYLE="ThemeBridgeQt",
                   GTK3_MODULES=f"{bundle}/gtk3/libthemebridge-gtk3.so",
                   GIO_EXTRA_MODULES=f"{bundle}/gtk4/modules")
    if existing:
        for key in ("QT_PLUGIN_PATH", "QML_IMPORT_PATH"):
            managed[key] += ":" + prior[key]
    required = filenames | {"config/autostart/themebridge-sync.desktop",
                            "data/themebridge/.themebridge-integration.json"}
    for step in report["steps"]:
        config = step["config"]
        require(required <= config["files"].keys()
                and config["files"].get(original) == initial["files"].get(original)
                and config["generated"] == managed | {"QML2_IMPORT_PATH": ""},
                f'{step["style"]} 受管配置、原有路径或登录生成器结果不符')
    for row in report["entries"]:
        check_entry(row, profile, prior if row["phase"] in ("before", "after") else managed)


def check_entry(row, profile, expected):
    # 桌面文件与关联会激活 Nautilus 的 D-Bus 服务。直接从终端启动时由命令进程打开。
    app, entry = row["app"], row["entry"]
    if app == "nautilus":
        require(row.get("serviceActivation") is (entry != "terminal"), "文件管理器实际激活方式与入口不符")
    env = expected.copy()
    plugins = []
    if profile in NEGATIVE and entry in ("terminal", "run"):
        for key, path in (("QT_PLUGIN_PATH", f"{OLD}/qt6:{OLD}/qt5"), ("QML_IMPORT_PATH", f"{OLD}/qml")):
            env[key] = f"{env[key]}:{path}" if key in env else path
        if entry == "terminal":
            env.update(QT_STYLE_OVERRIDE="QtAdwaita", QT_QUICK_CONTROLS_STYLE="QtAdwaita")
            plugins = ["libqtadwaita6.so"]
            if app == "kdeconnect-app":
                plugins.append("libqtadwaitatheme.so")
    require(row["environment"] == env and row["plugins"]["old"] == plugins,
            f'{row["phase"]} {app} {entry} 的实际环境或旧插件与入口不符')
