# SPDX-License-Identifier: GPL-3.0-or-later
"""识别 GTK 入口、链接和用户样式。卸下 GTK 适配器后仍须能安全恢复。"""
from itertools import product
from pathlib import Path
import re

from .capabilities import drawing_style
from .gtk_imports import update_standalone_imports
from .rules import ACCENTS


def name(style, accent, dark):
    # 染色沿用早期的名称，调整默认变体时保留原有入口。
    prefix = "" if style == "enhanced" else f"{style}-"
    return f"ThemeBridge-{prefix}{accent}" + ("-dark" if dark else "")


def index(styles):
    return {name(*entry): entry for entry in product(styles, ACCENTS, (False, True))}


def valid_name(value):
    return isinstance(value, str) and re.fullmatch("ThemeBridge-[a-z0-9-]+", value) is not None


def personal(value):
    return value.startswith("ThemeBridge-user-")


def valid_entries(state, builtins):
    """旧清单应列全内置配色和已部署的个人配色，不能按目录前缀猜测归属。"""
    names = state.get("themes")
    if (not isinstance(names, list) or not all(valid_name(value) for value in names)
            or state["last"]["gtk-theme"] not in names or len(names) != len(set(names))):
        return False
    if "gtk_entry" in state:
        return state["gtk_entry"] is True and len(names) == 1 and not personal(names[0])
    if len(names) == 1:
        return True
    private = {path.split("/")[1] for path in state["files"]
               if path.startswith("themes/ThemeBridge-user-") and path.endswith("/themebridge.json")}
    return len(private) in (0, 2 * len(ACCENTS)) and set(names) == set(builtins.themes) | private


def template(bundle, catalog, builtins, accent, dark, style):
    if style not in builtins.styles and style in catalog.styles:
        drawing = drawing_style(catalog.profiles[style])
        style = next((key for key, candidate in builtins.profiles.items()
                      if candidate.get("drawingStyle") == drawing), builtins.default)
    return bundle / "themes" / catalog.theme_name(accent, dark, style)


def css_path(config):
    return config / "gtk-4.0/gtk.css"


def theme_path(bundle, runtime, theme):
    return (runtime if personal(theme) else bundle) / "themes" / theme


def overlay_path(bundle, runtime, catalog, style):
    # 增强样式直接响应 GNOME 偏好，同一变体共用入口。
    family = catalog.theme_name("blue", False, style)
    return theme_path(bundle, runtime, family) / "gtk-4.0/accent-widgets.css"


def overlay_block(path):
    return f'/* ThemeBridge begin */\n@import url("{path.as_uri()}");\n/* ThemeBridge end */\n'


def recorded_overlay(state, data):
    """从原记录重建入口。主题已卸载时也不必依赖当前主题库。"""
    family = name(state["style"], "blue", False)
    if not valid_name(family):
        raise RuntimeError("GTK 变体记录无效，已保留原配置")
    folder = theme_path(Path(state["bundle"]), data / "themebridge", family)
    return folder / "gtk-4.0/accent-widgets.css"


def stylesheet(current, css, data, old, new):
    """保留用户样式，只替换已核对的受管导入。恢复时区分空文件与缺失文件。"""
    if css.parent.is_symlink():
        raise RuntimeError(f"用户样式目录是符号链接，已保留 {css}")
    text = current or ""
    previous = old["block"] if old else ""
    block = new["block"] if new else ""
    markers = ("/* ThemeBridge begin */", "/* ThemeBridge end */")
    if (any(text.count(marker) != int(bool(old)) for marker in markers)
            or (old and (not previous or text.count(previous) != 1))):
        raise RuntimeError(f"主题导入规则已重复或被手动修改，已保留 {css}")
    roots = {data / "themebridge/themes"}
    public = set()
    for state in (old, new):
        if state and "bundle" in state:
            if state["block"] != overlay_block(recorded_overlay(state, data)):
                raise RuntimeError(f"主题导入规则与部署记录不符，已保留 {css}")
            roots.add(Path(state["bundle"]) / "themes")
            public.update(data / "themes" / theme for theme in state.get("themes", ()))
    updated = update_standalone_imports(text, css, data, restore=new is None, block=previous,
                                        profile_roots=roots, public=public)
    updated = updated.replace(previous, block, 1) if old else block + updated
    if not new and not updated and not old["css_existed"]:
        return None
    return updated


def external(state, current):
    """按真实受管清单判断外部改选。名称前缀和目录是否存在都不能表示已接管。"""
    return current["gtk-theme"] not in state["themes"]


def restore_preferences(state, current):
    """仅恢复仍选中受管入口的 GTK 主题。调用方须在写入前复查选择。"""
    if not state or external(state, current):
        return {}
    return {"gtk-theme": state["before"]["gtk-theme"]}


def entry_path(state, runtime, theme):
    if state.get("gtk_entry"):
        return runtime / "gtk" / theme
    return theme_path(Path(state["bundle"]), runtime, theme)


def links(data, runtime, old, new):
    """列出全部待核对入口，包含目标不变但可能被用户改过的链接。"""
    before = set(old["themes"]) if old else set()
    after = set(new["themes"]) if new else set()
    for theme in sorted(before | after):
        source = entry_path(old, runtime, theme) if theme in before else None
        target = entry_path(new, runtime, theme) if theme in after else None
        yield data / "themes" / theme, source, target
