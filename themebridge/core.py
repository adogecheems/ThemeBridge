# SPDX-License-Identifier: GPL-3.0-or-later
"""One source of GNOME preferences for the CLI, desktop app and sync process."""
from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile

from gi.repository import Gio, GLib

from .capabilities import drawing_style
from .catalog import IMPORT_MARKER, load_catalog
from .engines import ENGINES, QT_PLUGINS, QT_QML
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
FRAMEWORKS = {key: name for group in ENGINES.values() for key, name in group.items()}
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
    if is_imported(style):
        profile = CATALOG.profiles[style]
        drawing = drawing_style(profile)
        style = next((key for key, candidate in BUILTINS.profiles.items()
                      if candidate.get("drawingStyle") == drawing), BUILTINS.default)
    return bundle / "themes" / theme_name(accent, dark, style)


def prepare_theme(bundle, root, accent, dark, style, *, overlay_only=False):
    """Resolve a built-in or generate a user theme inside a private staging tree."""
    name = theme_name(accent, dark, style)
    if not is_imported(style):
        return bundle / "themes" / name
    profile = CATALOG.profiles[style]
    validate_profile(profile, style)
    from .custom_gtk import render_gtk, render_overlay
    target = root / ("overlays" if overlay_only else "themes") / name
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp) / name
            folder.mkdir()
            source = gtk_template(bundle, accent, dark, style)
            if overlay_only:
                render_overlay(source, folder, profile)
            else:
                render_gtk(source, folder, dark, profile)
                (folder / "themebridge.json").write_text(json.dumps(profile))
            folder.rename(target)
    return target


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


@dataclass(frozen=True)
class AppliedTheme:
    """已应用选择与当前 GTK 请求可以不同，后者只决定是否同步。"""
    style: str | None = None
    name: str = ""
    gtk_managed: bool = False

    @property
    def preview_style(self):
        return self.style or CATALOG.default


def applied_theme(state, current, *, catalog=CATALOG):
    style = applied_style(state, current, catalog=catalog)
    if not state:
        return AppliedTheme()
    name = catalog.styles[style]["name"] if style else "主题库中缺少已应用的变体"
    return AppliedTheme(style, name, current["gtk-theme"] in state["themes"])


def components(bundle, accent, dark, style=CATALOG.default):
    theme = gtk_template(bundle, accent, dark, style)
    return {
        "gtk3": theme / "gtk-3.0/gtk.css",
        "gtk4": theme / "gtk-4.0/gtk.css",
        **{key: bundle / path for key, path in QT_PLUGINS.items()},
    }


def validate(bundle, style=None):
    from .custom_gtk import OVERLAY_TEMPLATES
    message = "请在项目根目录运行 python3 tools/build.py"
    try:
        built = load_catalog(bundle)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"内置主题包缺失或无效。{message}。{exc}") from exc
    if (built.tokens != BUILTINS.tokens or built.styles != BUILTINS.styles
            or built.profiles != BUILTINS.profiles or built.themes != BUILTINS.themes):
        raise RuntimeError(f"设计参数已经更新。{message}")
    check_engine(bundle, style)
    required = [bundle / QT_QML / file
                for file in ("qmldir", "Theme/qmldir", "Button.qml")]
    for theme in THEMES:
        folder = bundle / "themes" / theme
        for toolkit in ("gtk-3.0", "gtk-4.0"):
            required.extend(folder / toolkit / name for name in ("gtk.css", "gtk-dark.css"))
        required.extend(folder / "gtk-4.0" / name for name in
                        ("accent-widgets.css", "libadwaita.css", "libadwaita-tweaks.css", "tokens.css",
                         *OVERLAY_TEMPLATES))
    required.extend(p for key, p in components(bundle, "blue", False).items()
                    if key not in ("gtk3", "gtk4"))
    for path in required:
        if not path.is_file() or not path.stat().st_size:
            raise RuntimeError(f"缺少 {path.relative_to(bundle)}。{message}")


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
