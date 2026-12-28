# SPDX-License-Identifier: GPL-3.0-or-later
"""Qt 插件、登录环境、独立预览和加载检查。桌面文件由部署事务统一写入。"""
import json
from pathlib import Path
import shutil

from .engines import QT_QML, QT_STYLE, REGISTRY, ThemeCheck, plan, present
from .rules import field_path, valid_id

SAMPLES = Path(__file__).resolve().parent / "samples"
QT_REASONS = {
    "missing": "已应用记录缺少变体或绘制参数",
    "unreadable": "无法读取 桌面集成记录 或文件是符号链接",
    "invalid": "桌面集成记录 格式或字段无效",
    "mismatch": "桌面集成记录 的风格标识与请求不符",
    "unsupported-version": "不支持此版本的 桌面集成记录",
}


def targets(action):
    return tuple(REGISTRY[key] for key in plan(action).get("qt", ()))


def _widgets_path(bundle, target):
    return (bundle / target.files[0]).parent.parent


def login_environment(bundle):
    """保留旧部署的路径顺序及字节内容，交接时可按原来源核对归属。"""
    items = targets("deploy")
    paths = [_widgets_path(bundle, item) for item in reversed(items) if item.preview == "widgets"]
    lines = ["# Managed by ThemeBridge"]
    if paths:
        widgets = ":".join(map(str, paths))
        lines.append(f'QT_PLUGIN_PATH="{widgets}${{QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}}"')
    quick = any(item.preview == "quick" for item in items)
    if quick:
        lines.append(f'QML_IMPORT_PATH="{(bundle / QT_QML).parent}${{QML_IMPORT_PATH:+:$QML_IMPORT_PATH}}"')
    if paths:
        lines.append(f"QT_STYLE_OVERRIDE={QT_STYLE}")
    if quick:
        lines.append(f"QT_QUICK_CONTROLS_STYLE={QT_STYLE}")
    return "\n".join(lines) + "\n"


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
    if target.preview == "quick":
        qml = shutil.which("qml6")
        if not qml:
            raise RuntimeError("未找到 qml6，请安装 Qt 6 声明式工具。")
        command = [qml, SAMPLES / "Reading.qml"]
    elif target.preview == "widgets":
        command = [bundle / target.sample]
    else:
        raise RuntimeError(f"没有可用的预览程序：{target.name}")
    if not all(present(path) for path in (*target.paths(bundle, ""), Path(command[-1]))):
        raise RuntimeError(f"{target.name} 的预览文件不完整，请重新构建主题。")
    return command


def diagnose(bundle, target, env, name, probe, style):
    # 用实际插件解析已应用记录。Quick 另查未限定样式的 Controls 按钮使用哪个实现。
    target.require("diagnose")
    for path in target.paths(bundle, ""):
        if not present(path):
            return ThemeCheck(f"缺少插件文件 {path.relative_to(bundle)}", has_problem=True)
    env = environment(bundle, target, env)
    env["QT_QPA_PLATFORM"] = "offscreen"
    quick = target.preview == "quick"
    if quick:
        qml = shutil.which("qml6")
        if not qml:
            return ThemeCheck("未找到 qml6，无法实测")
        env.update(QT_QUICK_BACKEND="software", QT_MESSAGE_PATTERN="%{message}",
                   QT_LOGGING_RULES="qml.info=true", QT_FORCE_STDERR_LOGGING="1")
        log = probe([qml, SAMPLES / "Diagnose.qml"], env, stderr=True)
        prefix = "ThemeBridge:"
        output = next((line[len(prefix):] for line in (log or "").splitlines()
                       if line.startswith(prefix)), None)
    else:
        output = probe([bundle / target.sample, "--diagnose"], env)
    if not output:
        return ThemeCheck("无法实测，请检查 Qt 运行库和本地引擎版本")
    try:
        result = json.loads(output)
        if quick:
            if not isinstance(result["loaded"], bool):
                raise ValueError
            if not result["loaded"]:
                return ThemeCheck("Qt Quick Controls 未使用 ThemeBridgeQt 样式", has_problem=True)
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
