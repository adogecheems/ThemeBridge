# SPDX-License-Identifier: GPL-3.0-or-later
"""用独立进程检查当前桌面请求，保留已部署资源，不重新生成导入配置。"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import tempfile

from gi.repository import GLib

from .core import BUNDLE, CATALOG, STYLES, xdg
from .engines import INSTALLED, REGISTRY, ThemeCheck
from .integration import MARKER, deployed, read, read_state, source_bundle
from .qt_login import session_check

if "gtk" in INSTALLED:
    from . import gtk_adapter
if "qt" in INSTALLED:
    from . import qt_adapter


GTK_PROBLEMS = {
    "adwaita": "回退到系统 Adwaita，缺少主题样式表",
    "missing": "缺少主题样式表，无法确认加载结果",
    "invalid": "样式表不完整或解析失败",
    "mismatch": "按名称加载的样式与部署文件不符",
}


@dataclass(frozen=True)
class ThemeReport:
    requested: str
    details: str
    problems: str


def _style(key):
    return STYLES[key]["name"] if key in STYLES else key


def _probe(command, env, *, stderr=False):
    try:
        result = subprocess.run(command, env=env, capture_output=True, text=True,
                                check=True, timeout=15)
        return (result.stderr if stderr else result.stdout).strip()
    except (OSError, subprocess.CalledProcessError, UnicodeError):
        return None


def _report(task):
    try:
        return task.result()
    except subprocess.TimeoutExpired:
        return ThemeCheck("检查超时，请稍后重试")


def _qt(name, env, key):
    return qt_adapter.diagnose(BUNDLE, REGISTRY[key], env, name, _probe, _style)


def _gtk(version, name, request, data, env, source=None):
    try:
        target = REGISTRY[f"gtk{version}"]
        command = gtk_adapter.diagnostic_command(target, name, data, source or source_bundle(data))
        if command is None:
            return ThemeCheck("主题链接指向其他目录，无法确认实际主题", has_problem=True)
    except (OSError, ValueError, RuntimeError):
        return ThemeCheck("无法读取主题链接")
    result = _probe(command, env)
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
    sheet = gtk_adapter.overlay_path(source, runtime, CATALOG, style)
    css = gtk_adapter.css_path(xdg("XDG_CONFIG_HOME", ".config"))
    try:
        if not sheet.is_file() or not sheet.stat().st_size:
            return ThemeCheck("缺少当前变体的增强样式，请检查主题文件", has_problem=True)
        if (read(css) or "").count(gtk_adapter.overlay_block(sheet)) != 1:
            return ThemeCheck("用户样式与当前变体不匹配，请检查 gtk-4.0/gtk.css 中的主题导入", has_problem=True)
    except (OSError, RuntimeError, ValueError):
        return ThemeCheck("无法读取用户样式")
    return ThemeCheck("用户样式已指向当前变体")


def check_theme(current, high_contrast):
    """只读当前部署。临时设置同时支持内存后端和桌面设置的跨进程复核。"""
    name = current["gtk-theme"]
    entry = CATALOG.identify(name)
    check_loading = entry is not None and not high_contrast and "gtk" in INSTALLED
    request = _style(entry[0]) if entry else name
    lines = [f"请求主题　“{request}”"]
    data = xdg("XDG_DATA_HOME", ".local/share")
    qt_request = session = None
    try:
        source = source_bundle(data)
        state = read_state(data / "themebridge", xdg("XDG_CONFIG_HOME", ".config"))
        if "qt" in INSTALLED and "qt" in deployed(state):
            session = session_check(Path(state["bundle"]), os.environ)
        selection = state.get("selection") if state else None
        if isinstance(selection, dict):
            qt_request = selection.get("style")
    except (OSError, ValueError, RuntimeError):
        source = None
    if source != BUNDLE:
        lines.append("桌面可能使用其他引擎。Qt 仅检查本程序自带的插件。")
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
        with ThreadPoolExecutor(max_workers=6) as pool:
            qt = {target.key: pool.submit(_qt, qt_request, env, target.key)
                  for target in qt_adapter.targets("diagnose")} if "qt" in INSTALLED else {}
            gtk = {}
            if check_loading:
                for version, target in gtk_adapter.diagnostics().items():
                    gtk[target.name] = pool.submit(_gtk, version, name, request, data, env, source)
            results = {key: _report(task) for key, task in qt.items()}
            reports = {}
            if "qt5" in results and "qt6" in results and results["qt5"] == results["qt6"]:
                reports["Qt 5/6 Widgets"] = results.pop("qt5")
                results.pop("qt6")
            reports.update((REGISTRY[key].name, report) for key, report in results.items())
            if "qt" not in INSTALLED:
                reports["Qt"] = ThemeCheck("未安装适配器")
            if "gtk" not in INSTALLED:
                reports["GTK"] = ThemeCheck("未安装适配器")
            elif high_contrast:
                reports["GTK"] = ThemeCheck("系统高对比度优先，跳过普通主题检查")
            elif not entry:
                reports["GTK"] = ThemeCheck("主题库无法识别当前 GTK 主题，跳过加载检查")
            else:
                for title, task in gtk.items():
                    reports[title] = _report(task)
                overlay = _user_import(entry[0], data, source)
                if overlay:
                    reports["GTK 4 和 libadwaita"] = overlay
    problems = []
    if session:
        line = f"Qt 当前环境　{session.details}"
        lines.append(line)
        if session.has_problem and not high_contrast:
            problems.append(line)
        lines.append("以下 Qt 探针单独指定插件，不代表应用实际加载结果。")
    for engine, report in reports.items():
        line = f"{engine}　{report.details}"
        lines.append(line)
        if report.has_problem and not high_contrast and (check_loading or engine.startswith("Qt")):
            problems.append(line)
    return ThemeReport(request, "\n".join(lines), "\n\n".join(problems))


def diagnose(current, high_contrast):
    return check_theme(current, high_contrast).details
