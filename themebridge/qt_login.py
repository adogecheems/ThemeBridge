# SPDX-License-Identifier: GPL-3.0-or-later
"""共享 Qt 登录文件、本次启动和会话诊断的样式键与插件路径。"""
from dataclasses import dataclass
import os
from pathlib import Path

from .engines import QT_QML, QT_STYLE, REGISTRY, ThemeCheck, plan

# 发行包由核心保存登录文件模板，卸载 Qt 适配器后仍可验证并恢复。
_ROOT = Path(__file__).resolve().parents[1]
_HIDPI = (_ROOT / "engines/themebridge-qt" if (_ROOT / "engines").is_dir() else _ROOT) / "hidpi.conf"


def _widgets_path(bundle, target):
    return (bundle / target.files[0]).parent.parent


def _settings(bundle, keys, env=None):
    items = [REGISTRY[key] for key in keys]
    widgets = [str(_widgets_path(bundle, item)) for item in reversed(items) if item.preview == "widgets"]
    paths, styles = {}, {}
    if widgets:
        paths["QT_PLUGIN_PATH"] = widgets
        styles["QT_STYLE_OVERRIDE"] = QT_STYLE
    if any(item.preview == "quick" for item in items):
        paths["QML_IMPORT_PATH"] = [str((bundle / QT_QML).parent)]
        styles["QT_QUICK_CONTROLS_STYLE"] = QT_STYLE
        if env and env.get("QML2_IMPORT_PATH"):
            paths["QML2_IMPORT_PATH"] = paths["QML_IMPORT_PATH"]
    return paths, styles


def login_environment(bundle, *, hidpi=True, qml2=False):
    """保留旧部署的路径顺序及字节内容，交接时可按原来源核对归属。"""
    keys = plan("deploy").get("qt", ())
    paths, styles = _settings(bundle, keys)
    lines = ["# Managed by ThemeBridge"]
    for key, values in paths.items():
        prefix = os.pathsep.join(values)
        lines.append(f'{key}="{prefix}${{{key}:+:${key}}}"')
    # Qt 6 可能先查旧版导入路径。仅在原有路径非空时前置本次目录。
    if qml2 and "QML_IMPORT_PATH" in paths:
        prefix = paths["QML_IMPORT_PATH"][0]
        lines.append(f'QML2_IMPORT_PATH="${{QML2_IMPORT_PATH:+{prefix}:${{QML2_IMPORT_PATH}}}}"')
    lines.extend(f"{key}={value}" for key, value in styles.items())
    if hidpi and "qt5" in keys:
        lines.extend(_HIDPI.read_text().splitlines())
    return "\n".join(lines) + "\n"


def application_environment(bundle, env):
    """只给目标应用调整 Qt 的搜索顺序和样式，保留平台、缩放和其他插件。"""
    paths, styles = _settings(bundle, plan("deploy").get("qt", ()), env)
    child = dict(env, **styles)
    for key, values in paths.items():
        existing = env.get(key, "").split(os.pathsep)
        child[key] = os.pathsep.join(dict.fromkeys(item for item in values + existing if item))
    return child


def session_check(bundle, env):
    """探针会自行设置路径，不能用它推断按当前进程环境启动的应用。"""
    paths, styles = _settings(bundle, plan("deploy").get("qt", ()), env)
    wrong = [key for key, value in styles.items() if env.get(key) != value]
    changed = [key for key, values in paths.items()
               if env.get(key, "").split(os.pathsep)[:len(values)] != values]
    if not wrong and not changed:
        return ThemeCheck("样式和插件路径与登录配置相符")
    keys = "、".join(wrong + changed)
    if not any(env.get(key) for key in (*styles, *paths)):
        return ThemeCheck("尚未继承 Qt 登录设置，请重新登录")
    return ThemeCheck(f"{keys} 与已应用的配置不符。请重新登录并从原入口复查。"
                      "themebridge run 仅用于排障。", has_problem=True)


LOGIN_FILE = "99-themebridge.conf"
LATE_LOGIN_FILE = "zz-themebridge.conf"


def managed_login(config, state):
    """只从受限的文件名和已知模板重建旧文件，不采纳状态文件提供的任意路径或内容。"""
    filename = state.get("qt_login", LOGIN_FILE)
    if filename not in (LOGIN_FILE, LATE_LOGIN_FILE):
        raise RuntimeError("Qt 登录文件记录无效，已保留原配置")
    bundle = Path(state["bundle"])
    if not bundle.is_absolute() or any(ch in str(bundle) for ch in '\n\r:"`$%\\'):
        raise RuntimeError("Qt 搜索路径无效，已保留原配置")
    text = login_environment(bundle, hidpi=state.get("qt_hidpi", False), qml2="qt_login" in state)
    return config / "environment.d" / filename, text


def entry_mismatch(bundle, framework, env):
    """返回此框架需要且未匹配的键，不向报告复制路径或用户设置值。"""
    if framework not in plan("deploy").get("qt", ()):
        raise ValueError("未知 Qt 框架")
    paths, styles = _settings(bundle, (framework,), env)
    if framework in ("qt5", "kirigami"):
        # Qt 5 可在 Qt 6 之后。Kirigami 平台插件位于 Qt 6 的插件目录。
        qt6 = str(_widgets_path(bundle, REGISTRY["qt6"]))
        if framework == "kirigami":
            paths["QT_PLUGIN_PATH"] = [qt6]
        elif env.get("QT_PLUGIN_PATH", "").split(os.pathsep)[0] == qt6:
            paths["QT_PLUGIN_PATH"].insert(0, qt6)
    wrong = [key for key, value in styles.items() if env.get(key) != value]
    wrong.extend(key for key, values in paths.items()
                 if env.get(key, "").split(os.pathsep)[:len(values)] != values)
    return tuple(wrong)


def entry_evidence(target, env, *, after_login=False):
    """env 须来自该入口。应用前的推演、当前管理器和独立探针不能替代实际入口。"""
    if env is None or target.entry == "unknown":
        return target.evidence("entry", "unknown", "未能核实此入口继承的 Qt 设置")
    wrong = entry_mismatch(Path(target.bundle), target.framework, env)
    if not wrong:
        return target.evidence("entry", "match", "此入口的 Qt 样式和搜索路径符合部署设置")
    if not after_login and not any(env.get(key) for key in wrong):
        return target.evidence("entry", "relogin", "此入口暂未继承新的 Qt 设置")
    scope = "重新登录后，普通终端的 " if after_login and target.entry == "terminal" else "此入口的 "
    return target.evidence("entry", "conflict", scope + "、".join(wrong) + " 与部署不符")


# 用户管理器可读写自身环境。仅规划后续服务激活的变化，不代替普通入口复查。
ACTIVATION_KEYS = ("QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE", "QT_PLUGIN_PATH",
                    "QML_IMPORT_PATH", "QML2_IMPORT_PATH")


@dataclass(frozen=True)
class ActivationPlan:
    scope: str
    changes: tuple[tuple[str, str | None, str], ...]

    def parameters(self, scope, current, *, restore=False):
        """为 systemd 用户管理器的 UnsetAndSetEnvironment 生成两个字符串数组。"""
        if scope != self.scope:
            raise RuntimeError("用户管理器或会话已改变，请重新检查")
        unset, assignments = [], []
        for key, before, after in self.changes:
            if key not in ACTIVATION_KEYS:
                raise ValueError("不能修改无关的激活环境")
            if restore:
                if current.get(key) != after:
                    continue
                value = before
            else:
                if current.get(key) != before:
                    raise RuntimeError("Qt 激活环境已改变，请重新检查")
                value = after
            if value is None:
                unset.append(key)
            else:
                assignments.append(f"{key}={value}")
        return unset, assignments


def activation_plan(bundle, scope, current):
    """只保留改变的 Qt 键。scope 由调用方绑定到本次会话和用户管理器实例。"""
    if not isinstance(scope, str) or not scope.strip():
        raise ValueError("缺少会话或用户管理器标识")
    original = {key: current[key] for key in ACTIVATION_KEYS if key in current}
    desired = application_environment(bundle, original)
    changes = tuple((key, original.get(key), desired[key]) for key in ACTIVATION_KEYS
                    if desired.get(key) != original.get(key))
    return ActivationPlan(scope, changes)
