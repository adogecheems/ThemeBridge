# SPDX-License-Identifier: GPL-3.0-or-later
"""One source of GNOME preferences for the CLI, desktop app and sync process."""
from dataclasses import dataclass
import os
from pathlib import Path

from gi.repository import Gio, GLib

from . import gtk_state
from .catalog import IMPORT_MARKER, load_catalog
from .engines import INSTALLED, REGISTRY, artifacts, present
from .gtk_resources import resources
from .packages import load_themes, save_theme
from .rules import validate_profile


def xdg(env, default):
    value = Path(os.environ.get(env, ""))
    return value if value.is_absolute() else Path.home() / default


def theme_folder():
    config = xdg("XDG_CONFIG_HOME", ".config")
    data = xdg("XDG_DATA_HOME", ".local/share")
    # A portable installation can share an XDG root. Keep user files outside
    # the managed tree which is replaced on upgrade and deleted on restore.
    if config.resolve() == data.resolve():
        return config / "themebridge-themes"
    return config / "themebridge/themes"


ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "build/bundle" if (ROOT / "engines").is_dir() else ROOT
BUILTINS = load_catalog(ROOT)
CATALOG = load_themes(BUILTINS, theme_folder())
TOKENS = CATALOG.tokens
STYLES = CATALOG.styles
THEMES = BUILTINS.themes
theme_name = CATALOG.theme_name
ACCENTS = TOKENS["accents"]
SCHEMES = {"default": "跟随系统", "prefer-light": "浅色", "prefer-dark": "深色"}
FRAMEWORKS = {key: item.name for key, item in REGISTRY.items() if "preview" in item.actions}
KEYS = ("accent-color", "color-scheme", "gtk-theme")


def import_theme(path):
    catalog, first = save_theme(BUILTINS, theme_folder(), path)
    CATALOG.refresh(catalog)
    return first


def read_themes():
    return load_themes(BUILTINS, theme_folder())


def reload_themes():
    CATALOG.refresh(read_themes())


def supports_imports(bundle):
    marker = bundle / IMPORT_MARKER
    return marker.is_file() and marker.read_bytes() == b"ThemeBridge\n"


def is_imported(style):
    return style in CATALOG.styles and style not in BUILTINS.styles


def check_engine(bundle, style):
    if not is_imported(style):
        return
    validate_profile(CATALOG.profiles[style], style)
    if not supports_imports(bundle):
        raise RuntimeError("当前引擎不支持导入主题。请在项目根目录运行 python3 tools/build.py 并使用新版管理器。")


def gtk_template(bundle, accent, dark, style):
    return gtk_state.template(bundle, CATALOG, BUILTINS, accent, dark, style)


def prepare_theme(bundle, root, accent, dark, style, *, overlay_only=False):
    from . import gtk_adapter
    return gtk_adapter.generate(bundle, root, CATALOG, BUILTINS, accent, dark, style, overlay_only=overlay_only)


def applied_style(state, current, *, catalog=CATALOG):
    """读取已发布且仍能在主题库中选择的变体。外部 GTK 选择只影响同步。"""
    if not state:
        return None
    if "selection" not in state:
        # 旧部署保留已记录的选择。仅在没有标识时检查受管入口。
        style = state.get("style")
        if style is None and current["gtk-theme"] in state.get("themes", ()):
            entry = catalog.identify(current["gtk-theme"])
            return entry[0] if entry else None
        return style if isinstance(style, str) and style in catalog.styles else None
    selection = state["selection"]
    if not isinstance(selection, dict):
        return None
    style = selection.get("style")
    item = catalog.styles.get(style) if isinstance(style, str) else None
    profile = selection.get("profile")
    if (item and selection.get("theme") == item["theme_id"]
            and selection.get("variant") == item["variant_id"]
            and isinstance(profile, dict) and profile.get("style") == style):
        return style
    return None


def gtk_follow_text(enabled, fixed):
    if not enabled:
        return "不跟随系统配色"
    return "只跟随明暗模式" if fixed else "跟随明暗模式和强调色"


@dataclass(frozen=True)
class AppliedTheme:
    """已应用选择与当前 GTK 请求可以不同，后者只决定是否同步。"""
    style: str | None = None
    name: str = ""
    gtk_managed: bool = False
    multiple_entries: bool = False
    gtk_enabled: bool = True
    gtk_auto: bool = False
    fixed: bool = False

    @property
    def preview_style(self):
        return self.style or CATALOG.default

    def gtk_status(self, autostart, high_contrast):
        if not self.name or not self.gtk_enabled or "gtk" not in INSTALLED:
            return ""
        enabled = self.gtk_auto and autostart
        if not self.gtk_managed:
            return "当前使用其他 GTK 主题" + ("，已暂停跟随系统配色" if enabled else "")
        if enabled and (high_contrast or not self.style):
            return "GTK 主题已暂停跟随系统配色"
        return "GTK 主题" + gtk_follow_text(enabled, self.fixed)


def applied_theme(state, current, *, catalog=CATALOG):
    style = applied_style(state, current, catalog=catalog)
    if not state:
        return AppliedTheme()
    name = catalog.styles[style]["name"] if style else "主题库中缺少已应用的变体"
    # 优先按应用时的配色说明跟随范围，个人主题文件之后可能已被修改。
    profile = state["selection"]["profile"] if style and "selection" in state else catalog.profiles.get(style)
    try:
        fixed = "accent" in profile["palette"]["light"]
    except (KeyError, TypeError):
        fixed = False
    return AppliedTheme(style, name, gtk_managed=current["gtk-theme"] in state["themes"],
                        multiple_entries=len(state["themes"]) > 1, gtk_enabled=bool(state["themes"]),
                        gtk_auto=state.get("auto", False), fixed=fixed)


def components(bundle, accent, dark, style=CATALOG.default):
    theme = gtk_template(bundle, accent, dark, style).name
    return {key: REGISTRY[key].paths(bundle, theme)[0] for key in FRAMEWORKS}


def framework_report(bundle, accent="blue", dark=False, style=CATALOG.default):
    theme = gtk_template(bundle, accent, dark, style).name
    return {key: item.probe(bundle, theme) if item.provider in INSTALLED else
            dict(name=item.name, engine=item.engine, status="absent", actions=[], missing=[])
            for key, item in REGISTRY.items()}


def validate(bundle, style=None):
    message = "请在项目根目录运行 python3 tools/build.py"
    try:
        built = load_catalog(bundle)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"内置主题包缺失或无效。{message}。{exc}") from exc
    if (built.tokens != BUILTINS.tokens or built.styles != BUILTINS.styles
            or built.profiles != BUILTINS.profiles or built.themes != BUILTINS.themes):
        raise RuntimeError(f"设计参数已经更新。{message}")
    check_engine(bundle, style)
    for provider, folder in (("gtk", "themes"), ("qt", "qt")):
        if provider not in INSTALLED and (bundle / folder).is_dir():
            if any(p.is_file() for p in (bundle / folder).rglob("*")):
                raise RuntimeError(f"{provider} 适配器缺失但引擎文件仍在，请修复安装或完整移除该组件。")
    for name in artifacts(THEMES, providers=INSTALLED):
        if not present(bundle / name):
            raise RuntimeError(f"缺少 {name}。{message}")
    if "gtk" not in INSTALLED:
        return
    try:
        resources(bundle, THEMES)
    except OSError as error:
        raise RuntimeError(f"GTK 共享资源不可用。{message}。{error}") from error


def settings(schema, keys):
    source = Gio.SettingsSchemaSource.get_default()
    obj = source.lookup(schema, True) if source else None
    if obj is None or any(not obj.has_key(k) for k in keys):
        raise RuntimeError(f"需要支持强调色的 GNOME 桌面设置（{schema}）")
    return Gio.Settings.new_full(obj, None, None)


def _snapshot(obj, *, writing=False):
    # 键文件后端只在主循环中接收其他进程写入的通知。等待部署锁期间，
    # 另一个进程可能已经提交，必须按当前文件读取和写回整组偏好。
    backend = obj.props.backend
    if backend.__gtype__.name == "GKeyfileSettingsBackend":
        path = Path(GLib.get_user_config_dir()) / "glib-2.0/settings/keyfile"
        backend = Gio.keyfile_settings_backend_new(str(path), "/", None)
    elif not writing:
        return obj
    return Gio.Settings.new_full(obj.props.settings_schema, backend, None)


class Desktop:
    def __init__(self):
        self.ui = settings("org.gnome.desktop.interface", KEYS)
        self.a11y = settings("org.gnome.desktop.a11y.interface", ["high-contrast"])

    @property
    def high_contrast(self):
        return _snapshot(self.a11y).get_boolean("high-contrast")

    def current(self):
        ui = _snapshot(self.ui)
        return {key: ui.get_string(key) for key in KEYS}

    def explicit(self):
        values = {}
        ui = _snapshot(self.ui)
        for key in KEYS:
            user_value = ui.get_user_value(key)
            values[key] = user_value.unpack() if user_value is not None else None
        return values

    def write(self, values):
        # A fresh delayed object avoids leaking partially staged updates to observers.
        target = _snapshot(self.ui, writing=True)
        target.delay()
        for key, value in values.items():
            if not target.is_writable(key):
                raise RuntimeError(f"系统已锁定 {key}")
            if value is None:
                target.reset(key)
            elif not target.set_string(key, value):
                raise RuntimeError(f"无法设置 {key}")
        target.apply()
        Gio.Settings.sync()

    def listen(self, callback):
        for key in KEYS:
            self.ui.connect(f"changed::{key}", callback)
        self.a11y.connect("changed::high-contrast", callback)
        # Establish subscriptions by reading after connecting.
        self.current()
        self.a11y.get_boolean("high-contrast")
