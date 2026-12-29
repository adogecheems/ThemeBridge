# SPDX-License-Identifier: GPL-3.0-or-later
"""Qt 插件、登录环境、独立预览和加载检查。桌面文件由部署事务统一写入。"""
import json
import shutil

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
