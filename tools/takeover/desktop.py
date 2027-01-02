# SPDX-License-Identifier: GPL-3.0-or-later
"""只在一次性账户内部运行。以实际登录生成器输出作为新入口的环境。"""
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys
import traceback
from uuid import uuid4

from .contract import (HOME, KEYS, OLD, PERSONAL, ROOT, SOURCE, SYSTEM, audit, build_id,
                       digest, plan, saved_theme, write)


def isolated():
    if (Path.home() != HOME or Path.cwd() != ROOT or not (HOME / "session.conf").is_file()
            or os.environ.get("GSETTINGS_BACKEND") != "keyfile"
            or any(os.getenv(f"XDG_{name.upper()}_HOME") != str(HOME / name)
                   for name in ("config", "data", "cache", "state"))
            or not os.getenv("DISPLAY") or any(name != "lo" for _, name in socket.if_nameindex())
            or not str(Path("/proc/1/exe").readlink()).endswith("/bwrap")):
        raise RuntimeError("必须在隔离桌面中运行")
    from tools.visual.x11 import connect
    x, display, _ = connect()
    x.XCloseDisplay(display)


def run(*command, env=None):
    result = subprocess.run(command, capture_output=True, text=True, env=env, timeout=50)
    if result.returncode:
        detail = result.stderr.strip()
        if "--confirm" in command and result.stdout:
            error = json.loads(result.stdout)
            if error.get("status") == "confirmation_required":
                detail = "确认计划已改变，停止应用" if error.get("changed") else "仍有未确认的冲突"
        raise RuntimeError(f"{Path(command[0]).name} 退出码 {result.returncode}，{detail}")
    return result.stdout.strip()


def login():
    output = run(SYSTEM)
    result = os.environ.copy()
    for line in shlex.split(output):
        key, _, value = line.partition("=")
        if key in KEYS:
            result[key] = value
    return result


def activation_values(config, previous):
    # GTK_THEME 即使为空也会覆盖应用默认样式。没有设置过的键必须保持缺省。
    old = previous["generated"] if previous else {}
    current = config["generated"]
    return {key: current.get(key, "") for key in KEYS if key in current or key in old}


def activate_login(config, previous=None):
    """私有总线先于模拟登录启动，让新激活的服务继承本轮登录生成器的结果。"""
    values = activation_values(config, previous)
    if not values:
        return
    isolated()
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    # D-Bus 不提供移除键的接口。退出接管后清空上一阶段才有的键。
    bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                  "UpdateActivationEnvironment", GLib.Variant("(a{ss})", (values,)), None,
                  Gio.DBusCallFlags.NONE, 5000, None)


def prepare(profile):
    for key, value in [("gtk-theme", "Adwaita"), ("accent-color", "pink"), ("color-scheme", "default"),
                       ("font-name", "Adwaita Sans 11"), ("enable-animations", "false"), ("cursor-blink", "false")]:
        run("gsettings", "set", "org.gnome.desktop.interface", key, value)
    if profile in ("existing", "combined"):
        directory = HOME / "config/environment.d"
        directory.mkdir(exist_ok=True)
        (directory / "80-existing.conf").write_text(
            'QT_PLUGIN_PATH="/tmp/ThemeBridge/other tools:/tmp/ThemeBridge/plugins"\n'
            'QML_IMPORT_PATH="/tmp/ThemeBridge/modules"\nQT_STYLE_OVERRIDE=Fusion\nQT_QUICK_CONTROLS_STYLE=Basic\n')
    if profile in ("override", "combined"):
        # 专用负例，不执行或改写任何用户登录脚本。
        (HOME / "override.sh").write_text(
            'export QT_STYLE_OVERRIDE=QtAdwaita QT_QUICK_CONTROLS_STYLE=QtAdwaita\n'
            f'export QT_PLUGIN_PATH="${{QT_PLUGIN_PATH:+$QT_PLUGIN_PATH:}}{OLD}/qt6:{OLD}/qt5"\n'
            f'export QML_IMPORT_PATH="${{QML_IMPORT_PATH:+$QML_IMPORT_PATH:}}{OLD}/qml"\n')
    (HOME / "config/gtk-4.0").mkdir(exist_ok=True)
    (HOME / "config/gtk-4.0/gtk.css").write_text("/* 保留用户原有样式 */\n")


def config():
    folder = HOME / "config"
    files = [folder / "gtk-4.0/gtk.css", folder / "autostart/themebridge-sync.desktop",
             HOME / "data/themebridge/.themebridge-integration.json", *folder.glob("environment.d/*.conf")]
    return dict(gtk=run("gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"),
                files={str(p.relative_to(HOME)): digest(p) for p in files if p.is_file()},
                entries=sorted(p.name for p in (HOME / "data/themes").glob("ThemeBridge-*")),
                generated={key: value for key, value in login().items() if key in KEYS})


def probe(env, dest):
    from themebridge import core, qt_adapter
    from themebridge.engines import REGISTRY
    # 仅对独立探针指定插件。其成功与否不能替代任一实际窗口记录。
    child = qt_adapter.environment(core.BUNDLE, REGISTRY["kirigami"], env)
    result = subprocess.run(["qml6", ROOT / "themebridge/samples/DiagnoseKirigami.qml"],
                            env=child, capture_output=True, text=True, timeout=30)
    (dest / "probe.log").write_text(result.stdout + result.stderr)
    result.check_returncode()
    for line in (result.stdout + result.stderr).splitlines():
        if "ThemeBridge:" in line:
            data = json.loads(line.split("ThemeBridge:", 1)[1])
            if data["loaded"] and not data["fallbackReason"] and not data["drawingFallbackReason"]:
                return data["styleId"]
    return None


def verify_selection(stage, style):
    from themebridge import core, qt_login
    marker = json.loads((HOME / "data/themebridge/.themebridge-integration.json").read_text())
    theme = core.theme_name("pink", False, style)
    path, text = qt_login.managed_login(HOME / "config", marker)
    return (marker["bundle"] == str(core.BUNDLE) and not path.is_symlink() and path.read_text() == text
            and marker["selection"] == core.CATALOG.selection(style) and stage["entries"] == [theme]
            and stage["gtk"] == repr(theme))


def exercise(folder, report):
    from .review import apply_reviewed
    from .window import capture
    request = report["request"]
    session = uuid4().hex
    cli = ROOT / "bin/themebridge"
    if build_id(ROOT / "build/bundle") != request["build"]:
        raise ValueError("构建已改变")
    prepare(request["profile"])
    if PERSONAL in request["styles"]:
        from themebridge import core
        if request.get("personal") != digest(SOURCE):
            raise ValueError("个人主题与采集计划不符")
        run(cli, "import", SOURCE)
        core.reload_themes()
        if not core.is_imported(PERSONAL):
            raise ValueError("导入后没有找到海港主题的清晨变体")
        saved = core.theme_folder() / SOURCE.name
        report["personal"] = {"imported": saved_theme(saved)}
        (folder / "imported.tbtheme").write_bytes(saved.read_bytes())
    extended = request["version"] == 2
    if extended:
        from .applications import matrix
        from .launch import capture_app, fixture
        rows = list(matrix(request["profile"], request["styles"], request["apps"], request["entries"]))
        if rows != request["plan"]:
            raise ValueError("运行计划不符")
        fixture(request["apps"], run)
    else:
        rows = plan(request["profile"], request["styles"])
    before = config()
    if extended:
        activate_login(before)
    report.update(session=session, before=before, steps=[])
    current = previous = None
    try:
        for row in rows:
            phase = row[0]
            style = None if phase in ("before", "after") else phase
            if extended:
                report["checking"] = row
            if phase == "after" and current:
                report["restore"] = run(cli, "restore", env=login())
                current = None
                report["after"] = config()
                if extended:
                    activate_login(report["after"], report["steps"][-1]["config"])
                if report["after"] != before:
                    raise ValueError("未恢复原有 GTK 入口、样式、登录文件或自启动配置")
                if PERSONAL in request["styles"]:
                    report["personal"]["restored"] = saved_theme(saved)
                    (folder / "restored.tbtheme").write_bytes(saved.read_bytes())
            if style and current != style:
                step = {"style": style}
                report["steps"].append(step)
                apply_reviewed(run, login(), step, request["profile"], current is None)
                current = style
                step["config"] = config()
                if extended:
                    activate_login(step["config"], report["steps"][-2]["config"] if len(report["steps"]) > 1 else before)
                step["configured"] = verify_selection(step["config"], style)
                if not step["configured"]:
                    raise ValueError("所选变体、本次部署或 Qt 登录文件不符")
                step["gtkTheme"] = step["config"]["entries"][0]
                dest = folder / style
                dest.mkdir()
                step["probe"] = probe(login(), dest)
                step["probeDigest"] = digest(dest / "probe.log")
            if extended:
                previous = capture_app(folder, row, report, login(), previous)
                record = report["entries"][-1]
                report.pop("checking")
            else:
                active = report["steps"][-1] if style else {}
                record = capture(folder, phase, row[1], style, login(), request,
                                 active.get("configured"), active.get("probe"), session)
                report["entries"].append(record)
            write(folder / "result.json", report)
            print(*row, record["instance"], record["status"], flush=True)
        if build_id(ROOT / "build/bundle") != request["build"]:
            raise ValueError("采集过程中构建已改变")
        report["restored"] = True
    finally:
        if current:
            report["cleanup"] = run(cli, "restore", env=login())


def main(folder):
    isolated()
    report = dict(request=json.loads((folder / "request.json").read_text()), entries=[], restored=False)
    try:
        exercise(folder, report)
        write(folder / "result.json", report)
        audit(folder)
    except Exception as error:
        if report.get("checking"):
            report["incomplete"] = dict(row=report["checking"], status="unknown", reason=str(error))
        report.update(error=str(error) or type(error).__name__)
        traceback.print_exc()
        write(folder / "result.json", report)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
