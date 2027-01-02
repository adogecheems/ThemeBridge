# SPDX-License-Identifier: GPL-3.0-or-later
"""在管理器和命令行共用的接管说明。只展示冲突项，不复制用户的配置值。"""
import os

from . import gtk_login, qt_login, session
from .core import BUNDLE, CATALOG, applied_style
from .diagnostics import TAKEOVER_LABELS, TakeoverTarget, assess_takeover
from .engines import INSTALLED, REGISTRY, present
from .integration import deployed, read

_SOURCES = {"session": "当前环境", "existing": "已有登录设置", "login": "后加载的配置",
            "desktop": "当前桌面", "component": "本地组件", "manager": "用户服务管理器"}
_ACTIONS = {
    "confirm": "下次登录优先使用所选样式",
    "prepend": "保留已有路径和模块，优先加载主题桥",
    "late": "调整受管设置的加载顺序",
    "verify": "其他程序可能覆盖此项，请重新登录后检查",
    "absent": "缺少扩展。请安装对应组件后重新应用主题",
}


def next_step(login_changed):
    if login_changed:
        return "请保存工作，重新登录后从原入口打开应用。"
    return "若外观未更新，请保存工作，完全退出相关应用后重开。"


def _provider_scope():
    if "gtk" not in INSTALLED:
        return "仅应用于 Qt"
    if "qt" not in INSTALLED:
        return "仅应用于 GTK"
    return ""


def configured_scope(plan):
    """只说明本次确认的配置范围，避免提交后重读文件造成前后混用。"""
    absent = {issue.framework for issue in plan.issues if issue.action == "absent"}
    frameworks = [key for key, target in REGISTRY.items()
                  if target.provider in INSTALLED and "deploy" in target.actions and key not in absent]
    notes = []
    if scope := _provider_scope():
        notes.append(f"本次{scope}。")
    if absent:
        names = "、".join(REGISTRY[key].name for key in sorted(absent))
        notes.append(f"{names} {_ACTIONS['absent']}。")
    if plan.login_changed and plan.activation == "unavailable":
        notes.append(session.notice(plan.activation))
    else:
        notes.append(next_step(plan.login_changed))
    return frameworks, "".join(notes)


def plan_text(plan):
    name = CATALOG.styles.get(plan.style, {}).get("name", plan.style)
    if scope := _provider_scope():
        name += "，" + scope
    lines = [name]
    if plan.operation == "migrate":
        lines.append("将移除旧版自动安装的程序副本和菜单入口，保留恢复记录。")
    if plan.needs_confirmation:
        lines.append("保留原配置和登录脚本。恢复时移除主题桥的设置。")
    groups = {}
    for issue in plan.issues:
        names, sources, actions = groups.setdefault(issue.keys, ([], [], []))
        names.append(REGISTRY[issue.framework].name)
        sources.append(_SOURCES[issue.source])
        actions.append(issue.action)
    for keys, (names, sources, actions) in groups.items():
        reasons = [_ACTIONS[action] for action in dict.fromkeys(actions)]
        if "gtk-theme" in keys:
            reasons = ["将 GTK 切回所选主题"]
        elif "GTK_THEME" in keys:
            reasons = ["新登录时清空强制主题，让 GTK 跟随桌面"]
        elif "late" in actions and "confirm" not in actions and (
                {"QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE"}.intersection(keys)):
            reasons.append("让所选样式优先")
        setting = "（" + "、".join(keys) + "）" if keys else ""
        affected = "、".join(dict.fromkeys(names))
        source = "、".join(dict.fromkeys(sources))
        lines.append(f"{affected}\n{source}{setting}，{'，'.join(reasons)}。")
    if plan.login_changed and plan.activation != "unchanged":
        lines.append(session.notice(plan.activation))
    if not plan.login_changed or plan.activation != "unavailable":
        lines.append(next_step(plan.login_changed))
    return "\n\n".join(lines)


ENTRIES = {"menu": "应用菜单", "terminal": "普通终端", "file": "文件关联", "dbus": "总线激活"}


def _config(store, state, current, high_contrast, target):
    engine = REGISTRY[target.framework]
    if high_contrast:
        return target.evidence("limit", "high-contrast", "系统高对比度优先")
    if engine.provider not in INSTALLED or engine.uninstalled(BUNDLE):
        return target.evidence("limit", "absent", "未安装对应适配器或扩展")
    if engine.provider not in deployed(state):
        return target.evidence("config", "conflict", "当前配置未包含新安装的适配器")
    if state["bundle"] != str(BUNDLE):
        return target.evidence("config", "conflict", "当前程序与上次部署的路径不同")
    if engine.provider == "gtk":
        from .gtk_adapter import config_evidence
        return config_evidence(target, store.data, store.config, current)
    if not all(present(path) for path in engine.paths(BUNDLE, "")):
        return target.evidence("config", "conflict", "缺少主题引擎文件，请修复安装")
    try:
        path, text = qt_login.managed_login(store.config, state)
        if path.parent.is_symlink() or read(path) != text:
            return target.evidence("config", "conflict", "Qt 登录设置与受管内容不符")
    except (RuntimeError, OSError, ValueError):
        return target.evidence("config", "unknown", "无法核对 Qt 登录设置")
    return target.evidence("config", "match", "Qt 变体、登录文件和插件路径已核对")


def _result(status, reason, next_step):
    return dict(status=status, label=TAKEOVER_LABELS[status], reason=reason, next_step=next_step)


def _assess(target, *evidence):
    report = assess_takeover(target, evidence)
    return _result(report.status, report.reason, report.next_step)


def _framework(store, state, selection, current, contrast, engine, terminal, after_login):
    unknown = _result("unknown", "未检查此启动方式", "请从原入口打开应用检查外观。")
    entries = dict.fromkeys(ENTRIES, unknown)
    if not state:
        config = _result("unknown", "未配置桌面集成", "请先选择变体并应用。")
    elif not selection:
        config = _result("unknown", "无法识别上次应用的变体", "请重新应用主题。")
    else:
        target = TakeoverTarget(engine.key, "terminal" if terminal else "unknown",
                                selection["theme"], selection["variant"], state["bundle"], None)
        evidence = _config(store, state, current, contrast, target)
        config = _assess(target, evidence)
        if config["status"] == "configured":
            login = gtk_login if engine.provider == "gtk" else qt_login
            if terminal:
                observed = login.entry_evidence(target, os.environ, after_login=after_login)
                entries["terminal"] = _assess(target, evidence, observed)
                environment = entries["terminal"]
            else:
                # 管理器自身的环境只用于说明潜在影响，不能推测菜单或其他入口的实际继承。
                keys = login.entry_mismatch(BUNDLE, engine.key, os.environ)
                if not keys:
                    environment = _result("configured", "当前环境与配置一致", "仍需核实应用窗口。")
                elif any(os.environ.get(key) for key in keys):
                    environment = _result("conflict", "当前环境与配置不符（" + "、".join(keys) + "）",
                                          "请重新登录。若仍有冲突，请重新应用主题。")
                else:
                    environment = _result("pending", "登录设置尚未生效", next_step(True))
            return dict(name=engine.name, config=config, environment=environment, entries=entries)
    return dict(name=engine.name, config=config, environment=None, entries=entries)


def inspect_frameworks(store, state, current, contrast, *, terminal=False, after_login=False):
    """每次都从本次部署重新取证。只有用户指定普通终端时才归入该入口。"""
    style = applied_style(state, current)
    selection = None
    if style and state["style"] == style and state.get("selection") == CATALOG.selection(style):
        selection = state["selection"]
    rows = {key: _framework(store, state, selection, current, contrast, engine, terminal, after_login)
            for key, engine in REGISTRY.items()}
    if (store.state() != state or store.desktop.current() != current
            or store.desktop.high_contrast != contrast):
        raise RuntimeError("桌面设置已变更，请重试。")
    return rows


def summary(rows):
    configured = sum(row["config"]["status"] == "configured" for row in rows.values())
    issues = sum(row["environment"] is not None and row["environment"]["status"] != "configured"
                 for row in rows.values())
    text = f"{configured}/{len(rows)} 项已配置"
    if issues:
        text += f"，{issues} 项待处理"
    return text + "。尚未核实应用窗口。"


def describe(row):
    config, env = row["config"], row["environment"]
    if env is None:
        return f"{config['reason']}。{config['next_step']}"
    if env["status"] == "configured":
        return "已配置，环境一致"
    if env["status"] == "pending":
        return "已配置，请重新登录"
    return f"已配置，{env['reason']}。{env['next_step']}"


def entry_text(rows, *, terminal=False):
    names = "、".join(name for key, name in ENTRIES.items() if not terminal or key != "terminal")
    lines = [summary(rows), f"未检查的启动方式　{names}"]
    # 仅合并结论和处理办法完全相同的框架。JSON 仍按框架和入口分别提供结果。
    groups = {}
    for row in rows.values():
        text = describe(row)
        if terminal and row["environment"] is None:
            text += "普通终端未检查。"
        elif terminal:
            result = row["entries"]["terminal"]
            text = f"{row['config']['label']}，普通终端"
            if result["status"] == "configured":
                text += "环境一致"
            else:
                text += f"{result['label']}。{result['reason']}。{result['next_step']}"
        groups.setdefault(text, []).append(row["name"])
    for text, frameworks in groups.items():
        lines.append("、".join(frameworks) + "　" + text)
    return "\n".join(lines)
