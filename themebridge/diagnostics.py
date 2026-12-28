# SPDX-License-Identifier: GPL-3.0-or-later
"""用独立进程检查当前桌面请求，保留已部署资源，不重新生成导入配置。"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from gi.repository import GLib

from .core import BUNDLE, CATALOG, STYLES, xdg
from .engines import QT_STYLE
from .integration import MARKER, overlay_block, overlay_path, read, read_state, source_bundle, theme_path
from .rules import field_path, valid_id

QT_REASONS = {
    "missing": "已应用记录缺少变体或绘制参数",
    "unreadable": "无法读取 桌面集成记录 或文件是符号链接",
    "invalid": "桌面集成记录 格式或字段无效",
    "mismatch": "桌面集成记录 的风格标识与请求不符",
    "unsupported-version": "不支持此版本的 桌面集成记录",
}
GTK_PROBLEMS = {
    "adwaita": "回退到系统 Adwaita，缺少主题样式表",
    "missing": "缺少部署的样式表，无法确认实际主题",
    "invalid": "样式表不完整或解析失败，无法确认实际主题",
    "mismatch": "按名称加载的样式与部署文件不符",
}


@dataclass(frozen=True)
class ThemeCheck:
    """只有确认主题加载异常时才提示用户，检查未完成时仍保留详情。"""
    details: str
    has_problem: bool = False


@dataclass(frozen=True)
class ThemeReport:
    requested: str
    details: str
    problems: str


def _style(key):
    return STYLES[key]["name"] if key in STYLES else key


def _probe(command, env):
    try:
        return subprocess.run(command, env=env, capture_output=True, text=True,
                              check=True, timeout=15).stdout.strip()
    except (OSError, subprocess.CalledProcessError, UnicodeError):
        return None


def _report(task):
    try:
        return task.result()
    except subprocess.TimeoutExpired:
        return ThemeCheck("检查超时，请稍后重试")


def _qt(name, env, version):
    # 让随管理器构建的插件实际解析配置，避免在 Python 中复制回退逻辑。
    env = dict(env, QT_QPA_PLATFORM="offscreen", QT_QPA_PLATFORMTHEME="generic",
               QT_PLUGIN_PATH=str(BUNDLE / "qt" / version), QT_STYLE_OVERRIDE=QT_STYLE)
    output = _probe([BUNDLE / "samples" / version, "--diagnose"], env)
    if not output:
        return ThemeCheck("无法实测，请检查 Qt 运行库和本地引擎版本")
    try:
        result = json.loads(output)
        if name is not None and result["requestedTheme"] != name and not result.get("fallbackReason"):
            return ThemeCheck("检查期间主题请求不一致，请重试")
        key, reason = result["styleId"], result["fallbackReason"]
        field = result.get("validationField", "")
        if not key or not all(isinstance(value, str) for value in (key, reason, field)):
            raise ValueError
    except (ValueError, TypeError, KeyError):
        return ThemeCheck("引擎未返回有效的诊断信息")
    if reason == "not-applied":
        return ThemeCheck(f"尚未应用主题，使用“{_style(key)}”")
    if reason == "high-contrast":
        return ThemeCheck(f"系统高对比度覆盖配色，使用“{_style(key)}”的尺寸")
    if reason:
        detail = QT_REASONS.get(reason, "引擎未说明原因")
        if field:
            # 未知键来自配置文件，避免换行符和终端控制符混入报告。
            detail += "，请检查字段 " + field_path("", field)
        return ThemeCheck(f"回退到“{_style(key)}”，{detail}", has_problem=True)
    if result.get("drawingFallbackReason") == "unknown-drawing-style":
        requested, actual = result.get("requestedDrawingStyle"), result.get("drawingStyle")
        if not valid_id(requested) or not valid_id(actual):
            return ThemeCheck("引擎未返回有效的绘制风格信息")
        return ThemeCheck(f"已加载“{_style(key)}”，未知绘制风格 {requested}，模板回退到 {actual}")
    return ThemeCheck(f"已加载“{_style(key)}”")


def _gtk(version, name, request, data, env, source=None):
    folder = data / "themes" / name
    try:
        if folder.is_symlink():
            if source is None:
                source = source_bundle(data)
            if folder.readlink() != theme_path(source, data / "themebridge", name):
                return ThemeCheck("主题链接指向其他目录，无法确认实际主题", has_problem=True)
    except (OSError, ValueError, RuntimeError):
        return ThemeCheck("无法读取主题链接")
    sheet = folder / f"gtk-{version}.0/gtk.css"
    probe = Path(__file__).with_name("samples") / "gtk_diagnose.py"
    result = _probe([sys.executable, probe, version, name, sheet], env)
    if result == "ok":
        return ThemeCheck(f"已加载“{request}”")
    if result in GTK_PROBLEMS:
        return ThemeCheck(GTK_PROBLEMS[result], has_problem=True)
    if result == "no-display":
        return ThemeCheck("无图形显示，无法实测")
    return ThemeCheck("无法实测，请检查 GTK 运行库")


def _user_import(style, data, source):
    # 探针在独立配置目录按名加载 GTK 主题，无法发现真实用户导入还指向旧变体。
    runtime = data / "themebridge"
    if source is None or not (runtime / MARKER).is_file():
        return None
    sheet = overlay_path(source, runtime, CATALOG, style)
    css = xdg("XDG_CONFIG_HOME", ".config") / "gtk-4.0/gtk.css"
    try:
        if not sheet.is_file() or not sheet.stat().st_size:
            return ThemeCheck("缺少当前变体的增强样式，请检查主题文件", has_problem=True)
        if (read(css) or "").count(overlay_block(sheet)) != 1:
            return ThemeCheck("用户样式与当前变体不匹配，请检查 gtk-4.0/gtk.css 中的主题导入", has_problem=True)
    except (OSError, RuntimeError, ValueError):
        return ThemeCheck("无法读取用户样式")
    return ThemeCheck("用户样式已指向当前变体")


def check_theme(current, high_contrast):
    """只读当前部署。临时设置同时支持内存后端和桌面设置的跨进程复核。"""
    name = current["gtk-theme"]
    entry = CATALOG.identify(name)
    check_loading = entry is not None and not high_contrast
    request = _style(entry[0]) if entry else name
    lines = [f"请求主题　“{request}”"]
    data = xdg("XDG_DATA_HOME", ".local/share")
    qt_request = None
    try:
        source = source_bundle(data)
        state = read_state(data / "themebridge", xdg("XDG_CONFIG_HOME", ".config"))
        selection = state.get("selection") if state else None
        if isinstance(selection, dict):
            qt_request = selection.get("style")
    except (OSError, ValueError, RuntimeError):
        source = None
    if source != BUNDLE:
        lines.append("无法确认桌面使用当前程序的引擎。Qt 仅检查当前程序自带的插件。")
    with tempfile.TemporaryDirectory(prefix="themebridge-diagnose-") as tmp:
        root = Path(tmp)
        settings = root / "glib-2.0/settings/keyfile"
        settings.parent.mkdir(parents=True)
        settings.write_text("[org/gnome/desktop/interface]\n" + "".join(
            f"{key}={GLib.Variant('s', value).print_(False)}\n" for key, value in current.items())
            + "[org/gnome/desktop/a11y/interface]\nhigh-contrast="
            + ("true\n" if high_contrast else "false\n"))
        env = dict(os.environ, XDG_CONFIG_HOME=tmp, XDG_CACHE_HOME=tmp, XDG_DATA_HOME=str(data),
                   GSETTINGS_BACKEND="keyfile", GTK_A11Y="none")
        for key in ("GTK_THEME", "GTK_MODULES", "GTK3_MODULES"):
            env.pop(key, None)
        # 相互独立的探测共用同一份设置快照，某个运行库超时不应拖累其他引擎。
        with ThreadPoolExecutor(max_workers=4) as pool:
            qt = [pool.submit(_qt, qt_request, env, key) for key in ("qt5", "qt6")]
            gtk = {}
            if check_loading:
                for version in ("3", "4"):
                    gtk[version] = pool.submit(_gtk, version, name, request, data, env, source)
            qt5, qt6 = map(_report, qt)
            if qt5 == qt6:
                reports = {"Qt 5/6 Widgets": qt6}
            else:
                reports = {"Qt 5 Widgets": qt5, "Qt 6 Widgets": qt6}
            if high_contrast:
                reports["GTK"] = ThemeCheck("系统高对比度优先，跳过普通主题检查")
            elif not entry:
                reports["GTK"] = ThemeCheck("主题不在当前目录中，无法确认")
            else:
                for version, task in gtk.items():
                    reports[f"GTK {version}"] = _report(task)
                overlay = _user_import(entry[0], data, source)
                if overlay:
                    reports["GTK 4 和 libadwaita"] = overlay
    problems = []
    for engine, report in reports.items():
        line = f"{engine}　{report.details}"
        lines.append(line)
        if report.has_problem and not high_contrast and (check_loading or engine.startswith("Qt")):
            problems.append(line)
    return ThemeReport(request, "\n".join(lines), "\n\n".join(problems))


def diagnose(current, high_contrast):
    return check_theme(current, high_contrast).details
