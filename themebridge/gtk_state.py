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


def stylesheet(current, css, data, old, new):
    """保留用户样式，只替换已核对的受管导入。恢复时区分空文件与缺失文件。"""
    block = new["block"] if new else ""
    if old:
        previous = old["block"]
        if not previous or (current or "").count(previous) != 1:
            raise RuntimeError(f"主题导入规则已被手动修改，已保留 {css}")
        updated = current.replace(previous, block, 1)
    else:
        if "/* ThemeBridge begin */" in (current or ""):
            raise RuntimeError(f"发现已存在的主题导入规则，请检查 {css}")
        updated = block + (current or "")
    updated = update_standalone_imports(updated, css, data, restore=new is None)
    if not new and not updated and not old["css_existed"]:
        return None
    return updated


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
