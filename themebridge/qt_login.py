# SPDX-License-Identifier: GPL-3.0-or-later
"""共享 Qt 登录文件、本次启动和会话诊断的样式键与插件路径。"""
import os
from pathlib import Path

from .engines import QT_QML, QT_STYLE, REGISTRY, ThemeCheck, plan

# 发行包由核心保存登录文件模板，卸载 Qt 适配器后仍可验证并恢复。
_ROOT = Path(__file__).resolve().parents[1]
_HIDPI = (_ROOT / "engines/themebridge-qt" if (_ROOT / "engines").is_dir() else _ROOT) / "hidpi.conf"


def _widgets_path(bundle, target):
    return (bundle / target.files[0]).parent.parent


def _settings(bundle, keys):
    items = [REGISTRY[key] for key in keys]
    widgets = [str(_widgets_path(bundle, item)) for item in reversed(items) if item.preview == "widgets"]
    paths, styles = {}, {}
    if widgets:
        paths["QT_PLUGIN_PATH"] = widgets
        styles["QT_STYLE_OVERRIDE"] = QT_STYLE
    if any(item.preview == "quick" for item in items):
        paths["QML_IMPORT_PATH"] = [str((bundle / QT_QML).parent)]
        styles["QT_QUICK_CONTROLS_STYLE"] = QT_STYLE
    return paths, styles


def login_environment(bundle, *, hidpi=True):
    """保留旧部署的路径顺序及字节内容，交接时可按原来源核对归属。"""
    keys = plan("deploy").get("qt", ())
    paths, styles = _settings(bundle, keys)
    lines = ["# Managed by ThemeBridge"]
    for key, values in paths.items():
        prefix = os.pathsep.join(values)
        lines.append(f'{key}="{prefix}${{{key}:+:${key}}}"')
    lines.extend(f"{key}={value}" for key, value in styles.items())
    if hidpi and "qt5" in keys:
        lines.extend(_HIDPI.read_text().splitlines())
    return "\n".join(lines) + "\n"


def application_environment(bundle, env):
    """只给目标应用调整 Qt 的搜索顺序和样式，保留平台、缩放和其他插件。"""
    paths, styles = _settings(bundle, plan("deploy").get("qt", ()))
    child = dict(env, **styles)
    for key, values in paths.items():
        existing = env.get(key, "").split(os.pathsep)
        child[key] = os.pathsep.join(dict.fromkeys(item for item in values + existing if item))
    return child


def session_check(bundle, env):
    """探针会自行设置路径，不能用它推断按当前进程环境启动的应用。"""
    paths, styles = _settings(bundle, plan("deploy").get("qt", ()))
    wrong = [key for key, value in styles.items() if env.get(key) != value]
    changed = [key for key, values in paths.items()
               if env.get(key, "").split(os.pathsep)[:len(values)] != values]
    if not wrong and not changed:
        return ThemeCheck("样式和插件路径与登录配置相符")
    keys = "、".join(wrong + changed)
    if not any(env.get(key) for key in styles) and len(changed) == len(paths):
        return ThemeCheck("尚未继承 Qt 登录设置，请重新登录")
    return ThemeCheck(f"{keys} 与已应用的配置不符。请重新登录，若仍异常请检查登录脚本。"
                      "也可用 themebridge run 启动应用。", has_problem=True)
