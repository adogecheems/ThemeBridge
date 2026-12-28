# SPDX-License-Identifier: GPL-3.0-or-later
"""GTK 资源、预览和桌面计划。仅在专用暂存目录生成文件，桌面变更由共享事务执行。"""
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
import re
import sys
import tempfile

from .capabilities import drawing_style
from .engines import GTK3_MODULE, REGISTRY, plan, present
from .gtk_imports import update_standalone_imports
from .gtk_resources import SHARED
from .rules import ACCENTS, validate_profile


def targets(action):
    return tuple(REGISTRY[key] for key in plan(action).get("gtk", ()))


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


def generate(bundle, root, catalog, builtins, accent, dark, style, *, overlay_only=False):
    """预览、缩略图和部署共用模板。缩略图只需 libadwaita 叠加样式。"""
    available = targets("generate")
    if not available or (overlay_only and REGISTRY.get("libadwaita") not in available):
        raise RuntimeError("当前 GTK 适配器不支持生成所需样式")
    folder_name = catalog.theme_name(accent, dark, style)
    if style in builtins.styles:
        return bundle / "themes" / folder_name
    from .custom_gtk import render_gtk, render_overlay
    profile = catalog.profiles[style]
    validate_profile(profile, style)
    target = root / ("overlays" if overlay_only else "themes") / folder_name
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            folder = Path(tmp) / folder_name
            folder.mkdir()
            source = template(bundle, catalog, builtins, accent, dark, style)
            if overlay_only:
                render_overlay(source, folder, profile)
            else:
                render_gtk(source, folder, dark, profile)
                (folder / "themebridge.json").write_text(json.dumps(profile))
            folder.rename(target)
    return target


def preview_command(target, samples):
    import gi

    if target.require("preview") != "gtk" or target.preview not in ("gtk3", "gtk4"):
        raise RuntimeError(f"没有可用的 GTK 预览程序：{target.name}")
    version = target.preview[-1]
    if version + ".0" not in gi.Repository.get_default().enumerate_versions("Gtk"):
        raise RuntimeError(f"找不到 GTK {version} 的 Python 绑定。")
    return [sys.executable, samples / "reading.py", version]


def press_module(bundle):
    path = bundle / GTK3_MODULE
    if path.is_symlink() or not present(path):
        raise RuntimeError(f"GTK 3 按住反馈模块不可用，请重新构建或安装。{path}")
    return path


def preview_environment(bundle, target, theme, dark, contrast):
    if contrast:
        system = "HighContrastInverse" if dark else "HighContrast"
        theme = system if target.preview == "gtk3" else "Default"
    elif target.preview == "gtk3":
        return {"GTK_THEME": theme, "GTK3_MODULES": str(press_module(bundle))}
    return {"GTK_THEME": theme}


def thumbnail_available(folder):
    return all(present(folder / "gtk-4.0" / file) for file in ("accent-widgets.css", "tokens.css"))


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


@dataclass(frozen=True)
class Deployment:
    themes: tuple[str, ...]
    colors: tuple[tuple[str, bool], ...]
    block: str


def deployment(bundle, runtime, catalog, builtins, style, current):
    """公开入口与私有配色分别规划。只为本次选择的个人变体生成资源。"""
    if not targets("deploy"):
        raise RuntimeError("GTK 适配器不支持桌面集成")
    colors = () if style in builtins.styles else tuple(product(ACCENTS, (False, True)))
    entry = catalog.identify(current)
    if not entry or entry[0] != style:
        raise RuntimeError("GTK 入口与所选变体不匹配")
    return Deployment((current,), colors, overlay_block(overlay_path(bundle, runtime, catalog, style)))


def plan_entry(state):
    """共享样式的用户入口使用程序的稳定路径，旧部署仍按原清单核对。"""
    name, = state["themes"]
    if not personal(name) and (Path(state["bundle"]) / SHARED).is_dir():
        state["gtk_entry"] = True
    else:
        state.pop("gtk_entry", None)


def entry_path(state, runtime, theme):
    if state.get("gtk_entry"):
        return runtime / "gtk" / theme
    return theme_path(Path(state["bundle"]), runtime, theme)


def entry_sheets(bundle, name):
    # 读取第一层导入后，整个依赖树都从程序目录解析，切换不会打断旧进程。
    for version in ("gtk-3.0", "gtk-4.0"):
        for sheet in ("gtk.css", "gtk-dark.css"):
            relative = Path(version) / sheet
            uri = (bundle / "themes" / name / relative).as_uri()
            yield relative, f'@import url("{uri}");\n'


def prepare_entry(stage, state):
    name, = state["themes"]
    folder = entry_path(state, stage, name)
    for relative, content in entry_sheets(Path(state["bundle"]), name):
        path = folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)


def links(data, runtime, old, new):
    """列出全部待核对入口，包含目标不变但可能被用户改过的链接。"""
    before = set(old["themes"]) if old else set()
    after = set(new["themes"]) if new else set()
    for theme in sorted(before | after):
        source = entry_path(old, runtime, theme) if theme in before else None
        target = entry_path(new, runtime, theme) if theme in after else None
        yield data / "themes" / theme, source, target


def check_entry(data, name, state=None):
    """沿实际的公开入口检查两个 GTK 版本的样式文件。"""
    if state and state.get("gtk_entry"):
        bundle = Path(state["bundle"])
        for relative, content in entry_sheets(bundle, name):
            path = data / "themes" / name / relative
            if path.is_symlink() or not path.is_file() or path.read_text() != content:
                raise RuntimeError(f"GTK 入口已有本地修改，已保留 {path}")
        data = bundle
    # GTK 3 模块从程序目录加载，用户主题目录只含样式入口。
    paths = {path for item in targets("refresh") for path in item.paths(data, name)
             if path.is_relative_to(data / "themes")}
    if state and state.get("gtk3_module"):
        press_module(Path(state["bundle"]))
    if not paths or not all(present(path) for path in paths):
        raise RuntimeError("主题文件不完整，已停止切换")


@dataclass(frozen=True)
class Refresh:
    style: str
    target: str

    def updated(self, old, runtime, catalog, read):
        # 目标可能还没有公开入口。切换仅使用上次部署的资源来源。
        new = dict(old, last=old["last"] | {"gtk-theme": self.target}, themes=[self.target])
        if self.style != old["style"] or "selection" not in old:
            sheet = overlay_path(Path(old["bundle"]), runtime, catalog, self.style)
            if not present(sheet):
                raise RuntimeError("主题文件不完整，暂停同步")
            selection = catalog.selection(self.style)
            if personal(self.target):
                profile = read(runtime / "themes" / self.target / "themebridge.json")
                if not profile or json.loads(profile) != selection["profile"]:
                    raise RuntimeError("个人主题已更改或不可用，请重新应用")
            new.update(style=self.style, selection=selection, block=overlay_block(sheet))
        return new


def refresh(old, current, catalog, style):
    """外部改用非受管主题时暂停。旧版多入口仅接受用户显式切换的受管变体。"""
    theme = current["gtk-theme"]
    if theme not in old["themes"] or not targets("refresh"):
        return None
    if len(old["themes"]) > 1 or theme != old["last"]["gtk-theme"]:
        entry = catalog.identify(theme)
        style = entry[0] if entry else None
    if not style:
        return None
    target = catalog.theme_name(current["accent-color"], current["color-scheme"] == "prefer-dark", style)
    return Refresh(style, target)


def diagnostics():
    # libadwaita 使用统一的用户样式导入，普通 GTK 通过具名入口加载。
    return {item.key[-1]: item for item in targets("diagnose") if item.key in ("gtk3", "gtk4")}


def diagnostic_command(target, theme, data, source):
    """独立进程按名称加载主题，再与注册的样式入口核对。"""
    if target.require("diagnose") != "gtk" or target.key not in ("gtk3", "gtk4"):
        raise RuntimeError(f"不支持 GTK 样式表诊断：{target.name}")
    folder = data / "themes" / theme
    sheet = target.paths(data, theme)[0]
    if folder.is_symlink() and folder.readlink() != theme_path(source, data / "themebridge", theme):
        if personal(theme) or folder.readlink() != data / "themebridge/gtk" / theme:
            return None
        # 与原始主题核对，不能拿被改写的公开入口和自身对照。
        sheet = target.paths(source, theme)[0]
    probe = Path(__file__).with_name("samples") / "gtk_diagnose.py"
    return [sys.executable, probe, target.key[-1], theme, sheet]
