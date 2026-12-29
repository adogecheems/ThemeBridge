# SPDX-License-Identifier: GPL-3.0-or-later
"""在管理器和命令行共用的接管说明。只展示冲突项，不复制用户的配置值。"""
from .core import CATALOG
from .engines import INSTALLED, REGISTRY

_SOURCES = {"session": "当前环境", "existing": "已有登录设置", "login": "后加载的配置",
            "desktop": "当前桌面", "component": "本地组件"}
_ACTIONS = {
    "confirm": "新登录时优先采用所选样式",
    "prepend": "保留已有路径和模块，优先加载主题桥",
    "late": "调整受管设置的加载顺序",
    "verify": "重新登录后复查，其他程序仍可能覆盖此项",
    "absent": "未安装可选扩展，此框架暂不可用",
}


def next_step(login_changed):
    if login_changed:
        return "请保存工作并重新登录，再从原入口打开应用复查。"
    return "若仍显示旧外观，请保存工作，完全退出相关应用后从原入口重开。"


def plan_text(plan):
    name = CATALOG.styles[plan.style]["name"]
    if plan.operation == "migrate":
        name += "，迁移旧版集成并保留原恢复记录"
    if "gtk" not in INSTALLED:
        name += "，仅应用于 Qt"
    elif "qt" not in INSTALLED:
        name += "，仅应用于 GTK"
    lines = [name]
    groups = {}
    for issue in plan.issues:
        key = issue.source, issue.keys, issue.action
        groups.setdefault(key, []).append(REGISTRY[issue.framework].name)
    for (source, keys, action), names in groups.items():
        reason = _ACTIONS[action]
        if source == "desktop":
            reason = "暂停跟随的 GTK 将切回所选主题"
        elif "GTK_THEME" in keys:
            reason = "新登录时清空强制主题，让 GTK 跟随桌面"
        elif action == "late" and {"QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE"}.intersection(keys):
            reason += "，让所选样式优先"
        setting = "（" + "、".join(keys) + "）" if keys else ""
        lines.append(f"{'、'.join(names)}　{_SOURCES[source]}{setting}，{reason}。")
    if plan.needs_confirmation:
        lines.append("保留第三方配置和登录脚本。恢复桌面集成时撤下受管设置。")
    lines.append(next_step(plan.login_changed))
    return "\n\n".join(lines)
