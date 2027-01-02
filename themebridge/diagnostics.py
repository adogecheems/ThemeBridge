# SPDX-License-Identifier: GPL-3.0-or-later
"""按入口判定实际接管，独立进程的主题探针只检查部署与引擎。"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import tempfile
from uuid import uuid4

from gi.repository import GLib

from .core import BUNDLE, CATALOG, STYLES, xdg
from .engines import INSTALLED, REGISTRY, ThemeCheck
from .integration import MARKER, deployed, read, read_state, source_bundle
from .qt_login import session_check
from .rules import valid_id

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
            if qt_request is None and len(reports) > 1:
                first = next(iter(reports.values()))
                if not first.has_problem and all(item == first for item in reports.values()):
                    reports = {"、".join(reports): first}
            if "qt" not in INSTALLED:
                reports["Qt"] = ThemeCheck("未安装适配器")
            if "gtk" not in INSTALLED:
                reports["GTK"] = ThemeCheck("未安装适配器")
            elif high_contrast:
                reports["GTK"] = ThemeCheck("系统高对比度优先，跳过普通主题检查")
            elif not entry:
                reports["GTK"] = ThemeCheck("当前主题不在主题库中，已跳过检查")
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
        lines.append("Qt 插件单独测试，未检查应用窗口。")
    for engine, report in reports.items():
        line = f"{engine}　{report.details}"
        lines.append(line)
        if report.has_problem and not high_contrast and (check_loading or engine.startswith("Qt")):
            problems.append(line)
    return ThemeReport(request, "\n".join(lines), "\n\n".join(problems))


def diagnose(current, high_contrast):
    return check_theme(current, high_contrast).details


# 接管证据由调用方按需采集。独立探针不读取目标窗口，也不替它作证。
TAKEOVER_LABELS = {
    "configured": "已配置", "pending": "待生效", "loaded": "已加载",
    "effective": "实际生效", "conflict": "冲突", "unknown": "无法确认",
}
COMPONENT_LABELS = {**TAKEOVER_LABELS, "effective": "实际受控", "application": "应用自绘",
                    "unsupported": "能力缺失"}
TAKEOVER_RESOURCES = {
    "gtk3": ("gtk3-css", "gtk3-module"),
    "gtk4": ("gtk4-css", "gtk4-module"),
    "libadwaita": ("libadwaita-profile", "gtk4-module"),
    "qt5": ("qt5",),
    "qt6": ("qt6",),
    "quick": ("quick",),
    "kirigami": ("quick", "kirigami"),
}
_NORMAL_ENTRIES = ("menu", "terminal", "file", "dbus")
_AUXILIARY = ("probe", "preview", "run")
_MATCH = ("match", "conflict", "unknown")
_OUTCOMES = {
    "config": _MATCH,
    "entry": (*_MATCH, "relogin"),
    "instance": ("new", "resident", "restart", "unknown"),
    "window": ("observed", "conflict", "unknown"),
    "control": _MATCH,
}
_LIMIT_STEPS = {
    "external": "保留当前选择。如需重新接管，请重新应用主题。",
    "high-contrast": "保留系统高对比度设置，恢复普通配色后再检查。",
    "absent": "如需使用此框架，请安装对应组件后重新应用主题。",
    "sandbox": "请核对应用的沙箱限制和可用的主题支持。",
    "custom": "请确认应用是否支持跟随桌面外观。",
}


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class TakeoverTarget:
    """一次检查只对应一个框架和入口。复查时新建对象，避免同主题重用旧结论。"""
    framework: str
    entry: str
    theme: str
    variant: str
    bundle: str
    session: str | None
    instance: tuple[int, int] | None = None  # PID 和进程启动时钟刻度
    request: str = field(default_factory=lambda: uuid4().hex, init=False)

    def __post_init__(self):
        if (not isinstance(self.framework, str) or self.framework not in REGISTRY
                or self.framework not in TAKEOVER_RESOURCES):
            raise ValueError("未知接管框架")
        if self.entry not in (*_NORMAL_ENTRIES, *_AUXILIARY, "unknown"):
            raise ValueError("未知启动入口")
        if not valid_id(self.theme) or not valid_id(self.variant):
            raise ValueError("请指定主题和变体的原始标识")
        if not isinstance(self.bundle, str) or not self.bundle.isprintable() or not Path(self.bundle).is_absolute():
            raise ValueError("请指定部署目录的绝对路径")
        if self.session is not None and (not isinstance(self.session, str) or not self.session.strip()
                                         or not self.session.isprintable()):
            raise ValueError("会话标识不能为空")
        if self.instance is not None and (
                not isinstance(self.instance, tuple) or len(self.instance) != 2
                or any(type(value) is not int or value <= 0 for value in self.instance)):
            raise ValueError("无法识别目标实例")

    def evidence(self, stage, outcome, detail, *, observed=None):
        """供登录与进程模块调用，无需反向导入诊断模块。"""
        return TakeoverEvidence(self, stage, outcome, detail, observed)

    def control(self, name, effect, outcome, detail):
        return TakeoverEvidence(self, "control", outcome, detail, component=(name, effect))


def _component_key(key):
    if (not isinstance(key, tuple) or len(key) != 2
            or not all(isinstance(value, str) and value.strip() and value.isprintable() for value in key)):
        raise ValueError("请提供控件名称和效果标识")
    return key


@dataclass(frozen=True)
class TakeoverEvidence:
    target: TakeoverTarget
    stage: str
    outcome: str
    detail: str
    observed: tuple[str, str] | None = None
    component: tuple[str, str] | None = None
    checked_at: str = field(default_factory=_timestamp, init=False)

    def __post_init__(self):
        if not isinstance(self.stage, str) or not isinstance(self.outcome, str):
            raise ValueError("证据类型和结果应为字符串")
        resources = TAKEOVER_RESOURCES[self.target.framework]
        allowed = _MATCH if self.stage in (*resources, *_AUXILIARY) else _OUTCOMES.get(self.stage, ())
        if self.stage == "limit":
            allowed = _LIMIT_STEPS
        if self.component is not None:
            _component_key(self.component)
            if self.stage != "control":
                raise ValueError("仅控件证据可以指定名称和效果")
            allowed = (*_MATCH, "application")
        if self.outcome not in allowed:
            raise ValueError("证据类型或结果与框架不符")
        if not isinstance(self.detail, str) or not self.detail.strip() or not self.detail.isprintable():
            raise ValueError("请提供可显示的单行证据说明")
        if self.stage == "window" and self.outcome == "observed":
            if (not isinstance(self.observed, tuple) or len(self.observed) != 2
                    or not all(valid_id(value) for value in self.observed)):
                raise ValueError("请提供实窗的主题和变体")
        elif self.observed is not None:
            raise ValueError("仅实窗观察可以声明主题和变体")


@dataclass(frozen=True)
class TakeoverReport:
    target: TakeoverTarget
    status: str
    reason: str
    next_step: str
    evidence: tuple[TakeoverEvidence, ...]
    checked_at: str = field(default_factory=_timestamp, init=False)

    def component(self, name, effect):
        """只保留同一控件的该项观察，同时复用本次入口、窗口和加载证据。"""
        key = _component_key((name, effect))
        selected = tuple(e for e in self.evidence if e.target == self.target
                         and (e.stage != "control" or e.component == key))
        report = assess_takeover(self.target, selected)
        status, reason = report.status, report.reason
        if status not in ("conflict", "pending"):
            observations = {e.outcome for e in selected if e.stage == "control"}
            if effect not in REGISTRY[self.target.framework].effects:
                status, reason = "unsupported", "当前引擎未声明支持此效果"
            elif (observations == {"application"} and self.target.instance and self.target.session
                  and self.target.entry in _NORMAL_ENTRIES
                  and any(e.observed == (self.target.theme, self.target.variant) for e in selected)
                  and not any(e.outcome == "unknown" or e.stage == "limit" for e in selected)):
                status = "application"
            elif status == "loaded" and not observations:
                reason = "已核实加载，尚无此控件的对应效果记录"
        return dict(name=name, effect=effect, status=status, label=COMPONENT_LABELS[status], reason=reason)


def assess_takeover(target, evidence):
    """只采纳同一检查的快照。当前入口的冲突优先于局部成功和独立探针。"""
    current = tuple(item for item in evidence if item.target == target)
    checks = [item for item in current if item.stage not in _AUXILIARY]
    retry = "请从原入口打开应用后重新检查。"

    def report(status, reason, step=retry):
        return TakeoverReport(target, status, reason, step, current)

    if target.entry in _AUXILIARY:
        return report("unknown", "专用启动结果不能证明日常入口生效", "请从日常入口打开应用后重新检查。")
    if not checks:
        return report("unknown", "缺少本次检查的日常入口证据")
    results = {(item.stage, item.outcome) for item in checks}
    configured = ("config", "match") in results and ("config", "unknown") not in results
    # 配置损坏时先处理配置。入口证据可能先于文件检查到达。
    for stage in ("config", "entry"):
        conflict = next((item for item in checks if item.stage == stage and item.outcome == "conflict"), None)
        if conflict is None:
            continue
        if stage == "entry" and configured and target.entry == "terminal":
            return report("conflict", conflict.detail,
                          "受管配置已核对。请保存工作，完全退出应用后从新终端重开。"
                          "若重新登录后终端仍覆盖主题，可选择“恢复并移除桌面集成”。")
        return report("conflict", conflict.detail, "请在应用主题时处理冲突，再从原入口复查。")
    for item in checks:
        if item.stage == "limit":
            return report("unknown", item.detail, _LIMIT_STEPS[item.outcome])
    relogin = configured and ("entry", "relogin") in results
    restart = configured and ("instance", "restart") in results
    runtime = [item for item in checks if item.stage not in ("config", "entry")]
    if runtime and (target.instance is None or target.session is None):
        reason = next((item.detail for item in runtime if item.outcome == "unknown"), "无法核实目标实例或会话")
        return report("unknown", reason)
    # 新窗口的回退是独立证据，即便另有待重登或重启提示也须保留。
    new = ("instance", "new") in results
    for item in runtime:
        if item.outcome == "conflict":
            return report("conflict", item.detail, "请核对实际加载的主题和组件，再从原入口复查。")
        if item.observed and item.observed != (target.theme, target.variant) and (new or not restart):
            return report("conflict", "窗口使用了其他主题或变体，" + item.detail, "请核对已应用的主题并重新检查。")
    if new and restart:
        return report("unknown", "新启动与旧实例需重启的证据互相矛盾")
    if relogin:
        return report("pending", "此入口仍使用旧登录设置", "请保存工作，重新登录后从原入口复查。")
    if restart:
        return report("pending", "应用仍在后台运行", "请保存工作，完全退出应用后从原入口重开。")
    for item in checks:
        if item.component is not None:
            name, effect = item.component
            if effect not in REGISTRY[target.framework].effects:
                return report("unknown", f"{name} 所需的 {effect} 不在当前引擎能力清单内", "请检查主题的回退方式。")
            if item.outcome == "application":
                return report("unknown", f"{name} 由应用绘制，{item.detail}", _LIMIT_STEPS["custom"])
    for item in checks:
        if item.outcome in ("unknown", "relogin", "restart"):
            return report("unknown", item.detail)
    if not runtime:
        if configured:
            return report("configured", "已核对受管配置，尚未检查目标实例")
        return report("unknown", "尚未核实受管配置")
    if not all((key, "match") in results for key in TAKEOVER_RESOURCES[target.framework]):
        return report("unknown", "未能核实目标实例加载的全部资源")
    required = {("config", "match"), ("entry", "match"), ("instance", "new"),
                ("window", "observed"), ("control", "match")}
    if target.entry in _NORMAL_ENTRIES and required <= results and ("instance", "resident") not in results:
        return report("effective", "新实例已从此入口加载所选变体，窗口和控件表现已核对", "切换主题或重新登录后请再次检查。")
    return report("loaded", "已核实目标资源，尚不能确认此入口的窗口采用了所选变体")
