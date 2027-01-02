# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from dataclasses import asdict
import json
import os
import shlex
import sys

from gi.repository import GLib

from . import __version__, capabilities, qt_login
from .core import (ACCENTS, BUNDLE, FRAMEWORKS, ROOT, SCHEMES, Desktop, validate, CATALOG,
                   STYLES, applied_theme, framework_report, import_theme)
from .diagnostics import diagnose
from .engines import ACTIONS, ENGINES, INSTALLED, QT_STYLE, STATUS
from .feedback import configured_scope, entry_text, inspect_frameworks, plan_text, summary
from .integration import ConfirmationRequired, DesktopIntegration, deployed
from .rules import identifier
from .sync import start_watcher, watch


def _pid(value):
    if not value.isascii() or not value.isdecimal() or not 0 < int(value) < 2**31:
        raise argparse.ArgumentTypeError("PID 应为 1 至 2147483647 的整数")
    return int(value)


def parser():
    p = argparse.ArgumentParser(prog="themebridge", description="在 GNOME 上预览和应用 GTK 与 Qt 主题",
                                usage="%(prog)s [选项] [命令] ...", add_help=False)
    options = p.add_argument_group("选项")
    options.add_argument("-h", "--help", action="help", help="查看帮助")
    options.add_argument("--version", action="version", version=__version__, help="显示版本号")
    commands = p.add_subparsers(dest="command", title=argparse.SUPPRESS, metavar="命令",
                                help="用 themebridge <命令> --help 查看用法")
    commands.add_parser("gui", help="打开管理器（默认）")
    commands.add_parser("styles", help="列出主题、变体标识和控件尺寸")
    frameworks = commands.add_parser("frameworks", help="查看各框架的文件状态和可用操作")
    frameworks.add_argument("--json", action="store_true", help="输出 JSON")
    query = commands.add_parser("capabilities", help="查询支持的控件效果和回退方式")
    query.add_argument("--style", choices=STYLES, default=CATALOG.default, help="要查询的变体（默认 Adwaita 标准）")
    query.add_argument("--drawing-style", help="模拟绘制模板，不修改主题")
    query.add_argument("--framework", choices=capabilities.FRAMEWORKS, help="只查指定框架")
    query.add_argument("--effect", action="append", default=[], help="检查控件效果，如 search.inset，可多次指定")
    query.add_argument("--json", action="store_true", help="输出 JSON")
    add = commands.add_parser("import", help="导入主题，不更改桌面外观")
    add.add_argument("file", metavar="FILE.tbtheme", help="版本 2 主题文件")
    status = commands.add_parser("status", help="重新检查各框架和日常入口，单列探针结果")
    status.add_argument("--terminal", action="store_true", help="确认本命令从普通终端运行，核对此终端继承的设置")
    status.add_argument("--after-login", action="store_true", help="与 --terminal 合用，确认已重新登录")
    status.add_argument("--json", action="store_true", help="输出 JSON")
    run = commands.add_parser("run", help="用已应用的主题启动 Qt 应用",
                              description="仅为本次启动设置 Qt 样式和插件路径，保留登录设置。请先退出原应用。")
    run.add_argument("program", metavar="程序", help="例如 kdeconnect-app")
    run.add_argument("arguments", nargs=argparse.REMAINDER, metavar="参数")
    preview = commands.add_parser("preview", help="在独立窗口预览控件",
                                  description="预览使用独立设置，不更改桌面外观。")
    preview.add_argument("framework", choices=FRAMEWORKS)
    apply = commands.add_parser("apply", help="为当前用户应用主题并启用桌面集成",
                                description="主题跟随系统配色。首次应用、更换程序路径或调整适配器后，请重新登录。")
    for command in (preview, apply):
        command.add_argument("--style", choices=STYLES,
                             help="默认沿用上次应用的变体，不可用时选用 Adwaita 标准")
    preview.add_argument("--accent", choices=ACCENTS, help="临时预览强调色")
    preview.add_argument("--scheme", choices=SCHEMES, help="临时预览明暗模式")
    commands.add_parser("restore", help="恢复首次应用前的设置并移除桌面集成",
                        description="恢复首次应用前的设置，移除桌面集成。保留手动更改和已导入的主题。"
                                    "请重新登录，让应用加载新的主题设置。")
    migrate = commands.add_parser("migrate", help="合并旧版 GTK 入口，移除旧版自动安装的副本及菜单入口",
                                 description="仅保留一个受管 GTK 入口，桌面设置和原恢复记录不变。"
                                             "如有旧版自动安装的程序副本，将移除该副本和菜单入口。")
    for command in (apply, migrate):
        mode = command.add_mutually_exclusive_group()
        mode.add_argument("--preflight", action="store_true", help="只看计划，不提交。取消时无需其他操作")
        mode.add_argument("--confirm", metavar="TOKEN", help="确认已查看的计划，配置变化时停止")
        command.add_argument("--json", action="store_true", help="输出 JSON，不进行交互确认")
    commands.add_parser("sync", help="按系统配色更新一次 GTK 主题",
                        description="按系统配色更新一次 GTK 主题。")
    commands.add_parser("watch", help="在前台监听系统配色变化")
    processes = commands.add_parser("processes", help="检查运行中的应用是否加载主题插件")
    processes.add_argument("--pid", type=_pid, metavar="PID", help="只检查指定进程")
    processes.add_argument("--wait", action="store_true",
                           help="等待指定的 PID 退出，最多 30 秒，不会关闭应用")
    return p


def _start_sync(app):
    if "gtk" in INSTALLED and app.autostart.is_file():
        try:
            start_watcher(app)
        except OSError as exc:
            print(f"无法跟随系统配色，重新登录时重试。{exc}", file=sys.stderr)


def main():
    command = parser()
    args = command.parse_args()
    try:
        if args.command == "status" and args.after_login and not args.terminal:
            command.error("--after-login 需要 --terminal")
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
            print(f"“{CATALOG.family_of(style)}”已在主题库中。预览时加上 --style {style}")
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
                    print(f"  {key:14} {name}，控件高度 {metrics['controlHeight']} px，圆角 {metrics['radius']} px")
            return 0
        app = DesktopIntegration(Desktop())
        current = app.desktop.current()
        if args.command == "run":
            state = app.state()
            if "qt" not in INSTALLED or "qt" not in deployed(state):
                raise RuntimeError("请先安装 Qt 适配器并应用主题。")
            if state["bundle"] != str(BUNDLE) or not applied_theme(state, current).style:
                raise RuntimeError("当前安装与已应用的主题不符，请先重新应用主题。")
            # 只用本次安装的插件，原样传递参数。无需运行 shell 或改写会话环境。
            from .qt_adapter import launch_environment
            os.execvpe(args.program, [args.program, *args.arguments], launch_environment(BUNDLE, os.environ))
        if args.command == "status" or (args.command == "preview" and args.style is None):
            try:
                state = app.state() if app.integrated and not app.legacy else None
            except (ValueError, OSError, RuntimeError):
                if args.command == "status" and not args.json:
                    print("桌面集成记录无法读取，继续诊断当前外观")
                    print(diagnose(current, app.desktop.high_contrast))
                raise
            applied = applied_theme(state, current)
        if args.command == "status":
            high_contrast = app.desktop.high_contrast
            probe = diagnose(current, high_contrast)
            rows = inspect_frameworks(app, state, current, high_contrast, terminal=args.terminal,
                                      after_login=args.after_login) if not app.legacy else None
            if args.json:
                _json(dict(style=applied.style, frameworks=rows, high_contrast=high_contrast,
                           summary=summary(rows) if rows else "旧版集成待迁移",
                           probe=probe))
                return 0
            print("GNOME", current["accent-color"], current["color-scheme"])
            print("已应用　" + (applied.name or "无"))
            if state and tuple(deployed(state)) != INSTALLED:
                print("已安装的适配器有变化，请重新应用主题或恢复桌面集成")
            if follow := applied.gtk_status(app.autostart.is_file(), high_contrast):
                print(follow)
            if rows:
                print(entry_text(rows, terminal=args.terminal))
            print("主题诊断（独立进程，不能证明日常入口生效）")
            print(probe)
            print("GTK", current["gtk-theme"])
            for label, key in (("Qt Widgets", "QT_STYLE_OVERRIDE"), ("Qt Quick", "QT_QUICK_CONTROLS_STYLE")):
                value = os.environ.get(key)
                print(label, "系统默认" if not value else QT_STYLE if value == QT_STYLE else "其他样式")
            if app.legacy:
                print("桌面集成 待迁移，请使用新版运行 themebridge migrate")
            elif applied.multiple_entries:
                print("桌面集成 已配置，旧版 GTK 入口待迁移，请运行 themebridge migrate")
            else:
                print("桌面集成", "已配置" if app.integrated else "未配置")
            validate(BUNDLE, applied.style)
            print("本地引擎", "、".join(ENGINES) or "未安装")
            print("主题包检查通过", BUNDLE)
        elif args.command == "preview":
            from .preview import launch
            return launch(BUNDLE, args.framework,
                          args.accent or current["accent-color"],
                          (args.scheme or current["color-scheme"]) == "prefer-dark",
                          args.style or applied.preview_style).wait()
        elif args.command in ("apply", "migrate"):
            return _configure(app, args)
        elif args.command == "restore":
            if app.restore():
                if app.activation == "unavailable":
                    from .session import notice
                    print("已恢复桌面配置。" + notice(app.activation))
                else:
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
        if getattr(args, "json", False) and args.command in ("apply", "migrate", "status"):
            _json(dict(status="error", message=str(exc)))
        else:
            print(f"ThemeBridge {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def _json(result):
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _review_command(args, plan):
    command = [sys.argv[0], args.command]
    if getattr(args, "style", None):
        command.extend(["--style", args.style])
    return shlex.join([*command, "--confirm", plan.token])


def _configure(app, args):
    migrate = args.command == "migrate"
    legacy = migrate and app.legacy
    plan = app.preflight(migrate=migrate, style=getattr(args, "style", None))
    if plan is None:
        if args.json:
            _json(dict(operation="migrate", status="unchanged"))
        else:
            print("没有需要迁移的旧版桌面集成。")
        return 0
    if args.preflight:
        if args.json:
            _json(asdict(plan))
        else:
            print(plan_text(plan))
            print("仅预检，未更改设置。确认后运行以下命令，取消无需操作。")
            print(_review_command(args, plan))
        return 0

    try:
        if args.confirm is not None and args.confirm != plan.token:
            raise ConfirmationRequired(plan, changed=True)
        if plan.needs_confirmation and args.confirm is None:
            if args.json or not sys.stdin.isatty() or not sys.stdout.isatty():
                raise ConfirmationRequired(plan, changed=False)
            print(plan_text(plan))
            try:
                answer = input("确认接管以上设置？输入 y 继续，回车取消　")
            except EOFError:
                answer = ""
            if answer.strip().lower() != "y":
                print("已取消，原设置不变。")
                return 1
        # 即使没有冲突，提交也只接受刚检查过的范围。
        if migrate:
            if not app.migrate(confirmation=plan.token):
                raise RuntimeError("待迁移记录已改变，请重新检查。")
        else:
            app.apply(style=args.style, confirmation=plan.token)
    except ConfirmationRequired as error:
        if args.json:
            _json(dict(status="confirmation_required", changed=error.changed, plan=asdict(error.plan)))
        else:
            print(str(error), plan_text(error.plan), "确认以上计划后运行以下命令，取消无需操作。",
                  _review_command(args, error.plan), sep="\n", file=sys.stderr)
        return 1
    frameworks, hint = configured_scope(plan)
    if args.json:
        _json(dict(operation=args.command, style=plan.style, target=plan.target, login_changed=plan.login_changed,
                   status="configured", activation=plan.activation, next_step=hint, configured_frameworks=frameworks,
                   issues=[asdict(issue) for issue in plan.issues]))
    else:
        if migrate:
            print("已迁移桌面集成，仅保留一个受管 GTK 入口。桌面设置和原恢复记录不变。")
            if legacy:
                print("已移除旧版自动安装的程序副本和菜单入口。")
        else:
            print(f"已配置 {plan.target}，尚未核实应用窗口。")
        print(hint)
        if "qt" in INSTALLED:
            session = qt_login.session_check(BUNDLE, os.environ)
            if session.has_problem:
                print("Qt 当前环境　" + session.details)
        print("用 themebridge status 复查配置，用 themebridge processes 检查常驻应用。")
    _start_sync(app)
    return 0
