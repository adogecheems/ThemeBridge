# SPDX-License-Identifier: GPL-3.0-or-later
"""Qt 插件、登录环境、独立预览和加载检查。桌面文件由部署事务统一写入。"""
from dataclasses import dataclass
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile

from . import qt_login
from .engines import KIRIGAMI_PLUGIN, QT_QML, QT_STYLE, REGISTRY, SAMPLES, ThemeCheck, plan, present
from .qt_login import _widgets_path, application_environment, login_environment
from .rules import field_path, valid_id

QT_REASONS = {
    "missing": "已应用记录缺少变体或绘制参数",
    "unreadable": "桌面集成记录无法读取或是符号链接",
    "invalid": "桌面集成记录的格式或字段无效",
    "mismatch": "桌面集成记录中的变体标识与请求不符",
    "unsupported-version": "不支持此版本的桌面集成记录",
}


def targets(action):
    return tuple(REGISTRY[key] for key in plan(action).get("qt", ()))


def launch_environment(bundle, env):
    for target in targets("deploy"):
        if not target.optional and not all(present(path) for path in target.paths(bundle, "")):
            raise RuntimeError(f"{target.name} 的插件文件不完整，请先修复安装。")
    return application_environment(bundle, env)


def environment(bundle, target, env):
    """预览和探针只使用本次构建，忽略用户选择的样式及旧版 QML 路径。"""
    widgets = REGISTRY["qt6"] if target.preview == "quick" else target
    child = dict(env, QT_QPA_PLATFORMTHEME="generic", QT_STYLE_OVERRIDE=QT_STYLE,
                 QT_QUICK_CONTROLS_STYLE=QT_STYLE,
                 QT_PLUGIN_PATH=str(_widgets_path(bundle, widgets)),
                 QML_IMPORT_PATH=str((bundle / QT_QML).parent))
    for key in ("QML2_IMPORT_PATH", "QT_QUICK_CONTROLS_CONF"):
        child.pop(key, None)
    return child


def preview_command(bundle, target):
    target.require("preview")
    if target.uninstalled(bundle):
        raise RuntimeError(f"未安装 {target.name} 扩展，请安装后重试。")
    if target.preview == "quick":
        qml = shutil.which("qml6")
        if not qml:
            raise RuntimeError("未找到 qml6，请安装 Qt 6 声明式工具。")
        command = [qml, SAMPLES / target.qml_samples[0]]
    elif target.preview == "widgets":
        command = [bundle / target.sample]
    else:
        raise RuntimeError(f"没有可用的预览程序：{target.name}")
    if "preview" not in target.probe(bundle, "")["actions"]:
        raise RuntimeError(f"{target.name} 的预览文件不完整，请重新构建主题。")
    return command


def diagnose(bundle, target, env, name, probe, style):
    # 用实际插件解析已应用记录。Quick 另查未限定样式的 Controls 按钮使用哪个实现。
    target.require("diagnose")
    if target.uninstalled(bundle):
        return ThemeCheck("未安装可选插件，沿用应用默认外观")
    for path in target.paths(bundle, ""):
        if not present(path):
            if path == bundle / KIRIGAMI_PLUGIN:
                return ThemeCheck("平台插件文件损坏，请重新安装 Kirigami 扩展", has_problem=True)
            return ThemeCheck(f"缺少插件文件 {path.relative_to(bundle)}", has_problem=True)
    env = environment(bundle, target, env)
    env["QT_QPA_PLATFORM"] = "offscreen"
    if target.key == "kirigami":
        return _diagnose_qml("DiagnoseKirigami.qml", env, name, probe, style,
                             "配色或尺寸回退到 Kirigami 默认样式，请检查平台插件及运行库")
    if target.preview == "quick":
        return _diagnose_qml("Diagnose.qml", env, name, probe, style,
                             "Qt Quick Controls 未使用 ThemeBridgeQt 样式")
    return _result(probe([bundle / target.sample, "--diagnose"], env), name, style)


def _diagnose_qml(sample, env, name, probe, style, fallback):
    qml = shutil.which("qml6")
    if not qml:
        return ThemeCheck("未找到 qml6，无法实测")
    env.update(QT_QUICK_BACKEND="software", QT_MESSAGE_PATTERN="%{message}",
               QT_LOGGING_RULES="qml.info=true", QT_FORCE_STDERR_LOGGING="1")
    log = probe([qml, SAMPLES / sample], env, stderr=True)
    prefix = "ThemeBridge:"
    output = next((line[len(prefix):] for line in (log or "").splitlines()
                   if line.startswith(prefix)), None)
    return _result(output, name, style, fallback)


def _result(output, name, style, fallback=None):
    if not output:
        return ThemeCheck("无法实测，请检查 Qt 运行库和本地引擎版本")
    try:
        result = json.loads(output)
        if fallback:
            if not isinstance(result["loaded"], bool):
                raise ValueError
            if not result["loaded"]:
                return ThemeCheck(fallback, has_problem=True)
        if name is not None and result["requestedTheme"] != name and not result.get("fallbackReason"):
            return ThemeCheck("检查期间主题请求不一致，请重试")
        key, reason = result["styleId"], result["fallbackReason"]
        field = result.get("validationField", "")
        if not key or not all(isinstance(value, str) for value in (key, reason, field)):
            raise ValueError
    except (ValueError, TypeError, KeyError):
        return ThemeCheck("引擎未返回有效的诊断信息")
    if reason == "not-applied":
        return ThemeCheck(f"尚未应用主题，使用“{style(key)}”")
    if reason == "high-contrast":
        return ThemeCheck(f"系统高对比度覆盖配色，使用“{style(key)}”的尺寸")
    if reason:
        detail = QT_REASONS.get(reason, "引擎未说明原因")
        if field:
            # 未知键来自配置文件，避免换行符和终端控制符混入报告。
            detail += "，请检查字段 " + field_path("", field)
        return ThemeCheck(f"回退到“{style(key)}”，{detail}", has_problem=True)
    if result.get("drawingFallbackReason") == "unknown-drawing-style":
        requested, actual = result.get("requestedDrawingStyle"), result.get("drawingStyle")
        if not valid_id(requested) or not valid_id(actual):
            return ThemeCheck("引擎未返回有效的绘制风格信息")
        return ThemeCheck(f"已加载“{style(key)}”，未知绘制风格 {requested}，模板回退到 {actual}")
    return ThemeCheck(f"已加载“{style(key)}”")


_GENERATOR = Path("/usr/lib/systemd/user-environment-generators/30-systemd-environment-d-generator")


@dataclass(frozen=True)
class LoginIssue:
    framework: str
    source: str
    keys: tuple[str, ...]
    action: str


@dataclass(frozen=True)
class QtLoginPlan:
    path: Path
    text: str
    issues: tuple[LoginIssue, ...]
    changes: tuple[tuple[Path, str | None, str | None], ...]

    @property
    def needs_confirmation(self):
        return any(issue.action == "confirm" or (issue.action == "late" and _selects_style(issue.keys))
                   for issue in self.issues)


def _generated(folder):
    # 只运行系统自带的环境生成器。输入是隔离副本，输出按数据解析，不作为脚本执行。
    try:
        output = subprocess.run(
            [_GENERATOR], env={"HOME": str(folder.parent), "XDG_CONFIG_HOME": str(folder.parent)},
            capture_output=True, check=True, timeout=5, text=True,
        ).stdout
        return dict(line.split("=", 1) for line in shlex.split(output)
                    if line.startswith(("QT_", "QML_", "QML2_")) and "=" in line)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise RuntimeError("无法核对 Qt 登录环境，已保留原配置") from None


def _selects_style(keys):
    return any(key in ("QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE") for key in keys)


def _issues(bundle, frameworks, source, env):
    for framework in frameworks:
        keys = tuple(key for key in qt_login.entry_mismatch(bundle, framework, env) if env.get(key))
        if keys:
            yield LoginIssue(framework, source, keys, "confirm" if _selects_style(keys) else "prepend")


def preflight(bundle, config, env, *, previous=None, manager=None):
    """在部署锁内检查原文件和候选登录顺序。只生成变更，交给共享事务写入和回滚。"""
    from .integration import read

    issues, frameworks = [], []
    for item in targets("deploy"):
        if item.uninstalled(bundle):
            issues.append(LoginIssue(item.key, "component", (), "absent"))
        elif not all(present(path) for path in item.paths(bundle, "")):
            raise RuntimeError(f"{item.name} 的主题文件不完整，请先修复安装。")
        else:
            frameworks.append(item.key)

    directory = config / "environment.d"
    if directory.is_symlink():
        raise RuntimeError("登录配置目录是符号链接，已保留原配置")
    old_path = old_text = None
    if previous is not None:
        if previous.get("config") != str(config):
            raise RuntimeError("原登录配置目录不匹配，已保留原配置")
        old_path, old_text = qt_login.managed_login(config, previous)
        if read(old_path) != old_text:
            raise RuntimeError("原 Qt 登录文件已改动，已保留原配置")

    candidates = (qt_login.LOGIN_FILE, qt_login.LATE_LOGIN_FILE)
    if old_path and old_path.name == qt_login.LATE_LOGIN_FILE:
        candidates = candidates[1:]
    issues.extend(_issues(bundle, frameworks, "session", env))
    if manager:
        issues.extend(_issues(bundle, frameworks, "manager", manager))
    with tempfile.TemporaryDirectory(prefix="themebridge-qt-") as tmp:
        folder = Path(tmp) / "environment.d"
        folder.mkdir()
        for path in directory.iterdir() if directory.exists() else ():
            if not path.name.endswith(".conf") or path == old_path:
                continue
            if path.is_symlink() and path.readlink() == Path("/dev/null"):
                (folder / path.name).symlink_to("/dev/null")
                continue
            content = read(path)
            if content is None:
                raise RuntimeError("检查期间登录配置已改变，请重试")
            (folder / path.name).write_text(content)

        if previous is None:
            issues.extend(_issues(bundle, frameworks, "existing", _generated(folder)))
        for name in candidates:
            path, text = qt_login.managed_login(config, {
                "bundle": str(bundle), "qt_hidpi": True, "qt_login": name,
            })
            if path != old_path and read(path) is not None:
                raise RuntimeError(f"Qt 登录文件 {name} 已被占用，已保留原配置")
            candidate = folder / name
            candidate.write_text(text)
            generated = _generated(folder)
            candidate.unlink()
            conflicts = [LoginIssue(key, "login", keys, "late")
                         for key in frameworks if (keys := qt_login.entry_mismatch(bundle, key, generated))]
            if not conflicts:
                changes = [(path, old_text if path == old_path else None, text)]
                if old_path and old_path != path:
                    changes.append((old_path, old_text, None))
                return QtLoginPlan(path, text, tuple(issues), tuple(changes))
            issues.extend(conflicts)
    keys = "、".join(dict.fromkeys(key for issue in conflicts for key in issue.keys))
    raise RuntimeError(f"Qt 登录设置仍被其他配置覆盖（{keys}），已保留原配置")
