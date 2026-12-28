# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import json
import os
import sys

from gi.repository import GLib

from . import __version__, capabilities
from .core import (ACCENTS, BUNDLE, FRAMEWORKS, ROOT, SCHEMES, Desktop, validate, CATALOG,
                   STYLES, applied_theme, framework_report, import_theme)
from .diagnostics import diagnose
from .engines import ACTIONS, ENGINES, INSTALLED, STATUS
from .integration import DesktopIntegration, deployed
from .rules import identifier
from .sync import start_watcher, watch


def _pid(value):
    if not value.isascii() or not value.isdecimal() or not 0 < int(value) < 2**31:
        raise argparse.ArgumentTypeError("PID 应为 1 至 2147483647 的整数")
    return int(value)


def parser():
    p = argparse.ArgumentParser(prog="themebridge", description="ThemeBridge GNOME 桌面主题管理器")
    p.add_argument("--version", action="version", version=__version__)
    commands = p.add_subparsers(dest="command")
    commands.add_parser("gui", help="打开图形管理器（默认）")
    commands.add_parser("styles", help="列出内置和已导入的风格及控件尺寸")
    frameworks = commands.add_parser("frameworks", help="列出框架、文件状态及可用操作")
    frameworks.add_argument("--json", action="store_true", help="输出 JSON")
    query = commands.add_parser("capabilities", help="应用前查看引擎 API、绘制风格和效果回退")
    query.add_argument("--style", choices=STYLES, default=CATALOG.default, help="查询变体，默认标准")
    query.add_argument("--drawing-style", help="模拟指定绘制风格，不改变变体")
    query.add_argument("--framework", choices=capabilities.FRAMEWORKS, help="只查看指定框架")
    query.add_argument("--effect", action="append", default=[], help="检查控件效果，可重复，例如 search.inset")
    query.add_argument("--json", action="store_true", help="输出 JSON")
    add = commands.add_parser("import", help="导入主题配置，不更改桌面外观")
    add.add_argument("file", metavar="FILE.tbtheme", help="ThemeBridge 主题文件")
    commands.add_parser("status", help="查看桌面设置、主题诊断和主题包状态")
    preview = commands.add_parser("preview", help="在隔离环境中预览原生控件")
    preview.add_argument("framework", choices=FRAMEWORKS)
    apply = commands.add_parser("apply", help="为当前用户应用主题并配置桌面集成")
    for command in (preview, apply):
        command.add_argument("--style", choices=STYLES,
                             help="省略时沿用当前 ThemeBridge 变体，无法识别时使用 Adwaita 标准")
        command.add_argument("--accent", choices=ACCENTS, help="强调色，省略时保留 GNOME 设置")
        command.add_argument("--scheme", choices=SCHEMES, help="外观模式，省略时保留 GNOME 设置")
    apply.add_argument("--no-sync", action="store_true", help="关闭自动切换 GTK 主题")
    commands.add_parser("restore", help="恢复之前的主题并移除桌面集成")
    migration = "将旧版 GTK 入口合并为一个，保留当前桌面设置。如有旧版自动安装的副本，同时移除该副本和菜单入口"
    commands.add_parser("migrate", help=migration, description=migration)
    commands.add_parser("sync", help="同步 GTK 主题和 GTK 4 强调色导入")
    commands.add_parser("watch", help="在前台监听 GNOME 设置（由 GNOME 自动启动）")
    processes = commands.add_parser("processes", help="检查当前用户运行中的应用是否加载主题引擎")
    processes.add_argument("--pid", type=_pid, metavar="PID", help="只检查指定进程")
    processes.add_argument("--wait", action="store_true",
                           help="等待指定的 PID 退出，最多 30 秒，不会关闭应用")
    return p


def _start_sync(app):
    if "gtk" in INSTALLED and app.autostart.is_file():
        try:
            start_watcher(app)
        except OSError as exc:
            print(f"暂时无法启动自动同步，重新登录时将重试。{exc}", file=sys.stderr)


def main():
    command = parser()
    args = command.parse_args()
    try:
        if args.command == "processes" and args.wait:
            if args.pid is None:
                command.error("--wait 需要用 --pid 指定一个进程")
            from .processes import wait_for_exit

            def ready():
                print(f"正在等待 PID {args.pid} 退出。请先保存工作，再自行退出应用。", flush=True)

            wait_for_exit(args.pid, ready)
            print(f"PID {args.pid} 对应的原进程已退出，可以重新打开应用。")
            return 0
        if args.command in (None, "gui"):
            if not (ROOT / "themebridge/gui.py").is_file():
                raise RuntimeError("未安装图形管理器，请安装 themebridge-manager 或使用命令行。")
            from .gui import Manager
            return Manager().run([sys.argv[0]])
        if args.command == "import":
            style = import_theme(args.file)
            print(f"主题库已包含“{CATALOG.family_of(style)}”。预览可使用 --style {style}")
            return 0
        if args.command == "frameworks":
            report = framework_report(BUNDLE)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                for key, item in report.items():
                    actions = "、".join(ACTIONS[action] for action in item["actions"]) or "暂无可用操作"
                    print(key, item["name"], STATUS[item["status"]], actions)
            return 0
        if args.command == "capabilities":
            profile = CATALOG.profiles[args.style]
            if args.drawing_style is not None:
                profile = profile | {"drawingStyle": identifier(args.drawing_style, "drawingStyle")}
            report = capabilities.query(profile, args.framework, args.effect)
            print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else capabilities.describe(report))
            return 0
        if args.command == "styles":
            for family, variants in CATALOG.families.items():
                print(family)
                for key, name in variants.items():
                    metrics = CATALOG.resolve(key)["metrics"]
                    print(f"  {key:14} {name}，控件 {metrics['controlHeight']} px，圆角 {metrics['radius']} px")
            return 0
        app = DesktopIntegration(Desktop())
        current = app.desktop.current()
        if args.command == "status" or (args.command == "preview" and args.style is None):
            try:
                state = app.state() if app.integrated and not app.legacy else None
            except (ValueError, OSError, RuntimeError):
                if args.command == "status":
                    print("桌面集成记录无法读取，继续诊断当前外观")
                    print(diagnose(current, app.desktop.high_contrast))
                raise
            applied = applied_theme(state, current)
        if args.command == "status":
            print("GNOME", current["accent-color"], current["color-scheme"])
            print("已应用　" + (applied.name or "无"))
            if state and tuple(deployed(state)) != INSTALLED:
                print("已安装的适配器有变化，请重新应用主题或恢复桌面集成")
            if state and applied.gtk_enabled and not applied.gtk_managed:
                print("当前使用其他 GTK 主题，GTK 同步已暂停")
            print("主题诊断（独立进程，按当前桌面设置检查）")
            print(diagnose(current, app.desktop.high_contrast))
            print("GTK", current["gtk-theme"])
            print("Qt Widgets", os.environ.get("QT_STYLE_OVERRIDE", "系统默认"))
            print("Qt Quick", os.environ.get("QT_QUICK_CONTROLS_STYLE", "系统默认"))
            if app.legacy:
                print("桌面集成 待迁移，请使用新版运行 themebridge migrate")
            elif applied.multiple_entries:
                print("桌面集成 已配置，旧版 GTK 入口待迁移，请运行 themebridge migrate")
            else:
                print("桌面集成", "已配置" if app.integrated else "未配置")
            print("自动同步", "已配置" if state and state["auto"] and app.autostart.is_file() else "未配置")
            validate(BUNDLE, applied.style)
            print("本地引擎", "、".join(ENGINES) or "未安装")
            print("主题包检查通过", BUNDLE)
        elif args.command == "preview":
            from .preview import launch
            return launch(BUNDLE, args.framework,
                          args.accent or current["accent-color"],
                          (args.scheme or current["color-scheme"]) == "prefer-dark",
                          args.style or applied.preview_style).wait()
        elif args.command == "apply":
            relogin = app.paths_changed
            target = app.apply(args.accent, args.scheme, auto=not args.no_sync, style=args.style)
            hint = "请重新登录，让应用加载新的主题设置。" if relogin else "若仍显示旧外观，请完全退出相关应用后再打开。"
            print(f"已应用 {target}。{hint}")
            print("用 themebridge processes 检查关窗后仍在运行的应用。")
            _start_sync(app)
        elif args.command == "migrate":
            legacy = app.legacy
            relogin = legacy or (app.integrated and app.paths_changed)
            if app.migrate():
                print("已迁移桌面集成，仅保留一个受管 GTK 入口，已保留当前桌面设置和最初的恢复记录。")
                if legacy:
                    print("已移除旧版自动安装的程序副本和菜单入口。")
                if relogin:
                    print("请重新登录，让 Qt 设置生效。")
                _start_sync(app)
            else:
                print("没有需要迁移的旧版桌面集成。")
        elif args.command == "restore":
            if app.restore():
                print("已恢复。请重新登录，让应用读取原有设置。")
                print("用 themebridge processes 检查关窗后仍在运行的应用。")
            else:
                print("没有需要恢复的桌面集成。")
        elif args.command == "sync":
            print("已更新 GTK 主题配置" if app.sync() else "未更改 GTK 主题配置")
        elif args.command == "watch":
            watch(app)
        elif args.command == "processes":
            from .processes import report
            print(report(app, current, args.pid))
        return 0
    except (RuntimeError, ValueError, OSError, GLib.Error, ImportError) as exc:
        print(f"ThemeBridge {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
