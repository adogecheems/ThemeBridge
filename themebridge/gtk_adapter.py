# SPDX-License-Identifier: GPL-3.0-or-later
"""GTK 资源、预览和桌面计划。仅在专用暂存目录生成文件，桌面变更由共享事务执行。"""
from dataclasses import dataclass
from itertools import product
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

from . import gtk_login, gtk_state
from .engines import GTK3_MODULE, GTK4_LOADER, GTK4_MODULE, REGISTRY, plan, present
from .gtk_state import (css_path, entry_path, index, links, name, overlay_block, overlay_path, personal,
                        stylesheet, template, theme_path, valid_entries, valid_name)
from .gtk_resources import SHARED
from .rules import ACCENTS, validate_profile


def targets(action):
    return tuple(REGISTRY[key] for key in plan(action).get("gtk", ()))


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
                from .gtk_settings_css import write_settings
                render_gtk(source, folder, dark, profile)
                write_settings(folder, profile, catalog.tokens["accents"][accent])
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


def gtk4_environment(bundle, environment):
    """GIO 只扫描引导目录，带 GTK 依赖的实现库不得放入该目录。"""
    for name in (GTK4_LOADER, GTK4_MODULE):
        path = bundle / name
        if path.is_symlink() or not present(path):
            raise RuntimeError(f"GTK 4 设置模块不可用，请重新构建或安装。{path}")
    directory = (bundle / GTK4_LOADER).parent
    if (directory.is_symlink() or any(p.name != Path(GTK4_LOADER).name for p in directory.glob("*.so"))):
        raise RuntimeError("GTK 4 模块目录含其他扩展或符号链接，已保留原配置")
    folder = str(directory)
    existing = environment.get("GIO_EXTRA_MODULES", "").split(os.pathsep)
    return {"GIO_EXTRA_MODULES": os.pathsep.join([folder, *(p for p in existing if p and p != folder)])}


def preview_environment(bundle, target, theme, dark, contrast):
    if contrast:
        system = "HighContrastInverse" if dark else "HighContrast"
        theme = system if target.preview == "gtk3" else "Default"
    elif target.preview == "gtk3":
        return {"GTK_THEME": theme, "GTK3_MODULES": str(press_module(bundle))}
    else:
        return {"GTK_THEME": theme, **gtk4_environment(bundle, os.environ)}
    return {"GTK_THEME": theme}


def thumbnail_available(folder):
    return all(present(folder / "gtk-4.0" / file) for file in ("accent-widgets.css", "tokens.css"))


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
    if state and state.get("gtk4_module"):
        # 配色同步沿用现有登录文件。仍需核实模块没有在升级时丢失或被替换为链接。
        gtk4_environment(Path(state["bundle"]), {})
    if not paths or not all(present(path) for path in paths):
        raise RuntimeError("主题文件不完整，已停止切换")


@dataclass(frozen=True)
class Refresh:
    style: str
    target: str

    def updated(self, old, runtime, catalog, read):
        # 目标可能还没有公开入口。切换仅使用上次部署的资源来源。
        new = dict(old, last={"gtk-theme": self.target}, themes=[self.target])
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
    if gtk_state.external(old, current) or not targets("refresh"):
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


_GENERATOR = Path("/usr/lib/systemd/user-environment-generators/30-systemd-environment-d-generator")


@dataclass(frozen=True)
class LoginIssue:
    framework: str
    source: str
    keys: tuple[str, ...]
    action: str


@dataclass(frozen=True)
class GtkLoginPlan:
    path: Path
    text: str
    issues: tuple[LoginIssue, ...]
    changes: tuple[tuple[Path, str | None, str | None], ...]
    clear_theme: bool
    gtk4: bool = False

    @property
    def needs_confirmation(self):
        return any(issue.action == "confirm" or (issue.action == "late" and "GTK_THEME" in issue.keys)
                   for issue in self.issues)

    @property
    def record(self):
        fields = dict(gtk3_module=True, gtk_login=self.path.name)
        if self.gtk4:
            fields["gtk4_module"] = True
        if self.clear_theme:
            fields["gtk_clear_theme"] = True
        return fields


def _generated(config):
    # 登录配置只作生成器输入。不得以 shell 执行文件或生成器的输出。
    try:
        output = subprocess.run(
            [_GENERATOR], env={"HOME": str(config), "XDG_CONFIG_HOME": str(config)},
            capture_output=True, check=True, timeout=5, text=True,
        ).stdout
        return dict(line.split("=", 1) for line in shlex.split(output)
                    if line.startswith(("GTK_THEME=", "GTK3_MODULES=", "GTK_MODULES=", "GIO_EXTRA_MODULES=")))
    except (OSError, ValueError, subprocess.SubprocessError):
        raise RuntimeError("无法核对 GTK 登录环境，已保留原配置") from None


def preflight(bundle, config, env, *, previous=None, current=None, manager=None):
    """在部署锁内生成登录文件候选。样式、用户导入和公开入口另由共享事务核对。"""
    from .integration import read

    frameworks = tuple(item.key for item in targets("deploy"))
    if not frameworks:
        raise RuntimeError("GTK 适配器不支持桌面集成")
    module = press_module(bundle)
    gtk4 = gtk_login.has_gtk4(bundle)
    if gtk4:
        gtk4_environment(bundle, {})
    old_path = old_text = None
    issues = []
    if previous is not None:
        if previous.get("config") != str(config) or "gtk" not in previous.get("providers", ("gtk",)):
            raise RuntimeError("原 GTK 登录配置不匹配，已保留原配置")
        old = gtk_login.managed_login(config, previous)
        if old:
            old_path, old_text = old
            if read(old_path) != old_text:
                raise RuntimeError("原 GTK 登录文件已改动，已保留原配置")
        if current is not None and gtk_state.external(previous, current):
            issues.extend(LoginIssue(key, "desktop", ("gtk-theme",), "confirm") for key in frameworks)

    session_keys = tuple(key for key in gtk_login.entry_mismatch(bundle, "gtk3", env)
                         if key != "GTK_THEME" and env.get(key))
    if session_keys:
        issues.append(LoginIssue("gtk3", "session", session_keys, "verify"))
    directory = config / "environment.d"
    if directory.is_symlink():
        raise RuntimeError("登录配置目录是符号链接，已保留原配置")
    candidates = (gtk_login.LOGIN_FILE, gtk_login.LATE_LOGIN_FILE)
    if old_path and old_path.name == gtk_login.LATE_LOGIN_FILE:
        candidates = candidates[1:]
    with tempfile.TemporaryDirectory(prefix="themebridge-gtk-") as tmp:
        folder = Path(tmp) / "environment.d"
        folder.mkdir()
        for path in directory.iterdir() if directory.exists() else ():
            if not path.name.endswith(".conf") or path == old_path:
                continue
            if path.is_symlink() and path.readlink() == Path("/dev/null"):
                (folder / path.name).symlink_to("/dev/null")
                continue
            content = read(path)
            if content is None:
                raise RuntimeError("检查期间登录配置已改变，请重试")
            (folder / path.name).write_text(content)

        original = _generated(folder.parent)
        forced = (manager or {}).get("GTK_THEME")
        saved = (previous or {}).get("activation", {}).get("overrides", {}).get("GTK_THEME")
        clear = bool(original.get("GTK_THEME") or env.get("GTK_THEME") or forced or saved)
        if forced:
            issues.extend(LoginIssue(key, "manager", ("GTK_THEME",), "confirm") for key in frameworks)
        if env.get("GTK_THEME"):
            issues.extend(LoginIssue(key, "session", ("GTK_THEME",), "confirm") for key in frameworks)
        if original.get("GTK_THEME") and not (previous and previous.get("gtk_clear_theme")):
            issues.extend(LoginIssue(key, "existing", ("GTK_THEME",), "confirm") for key in frameworks)
        modules = original.get("GTK3_MODULES", "")
        if modules:
            issues.append(LoginIssue("gtk3", "existing", ("GTK3_MODULES",), "prepend"))
        expected = str(module) + (":" + modules if modules else "")
        gio = original.get("GIO_EXTRA_MODULES", "")
        expected_gio = str((bundle / GTK4_LOADER).parent) + (":" + gio if gio else "")
        if gtk4 and gio:
            issues.append(LoginIssue("gtk4", "existing", ("GIO_EXTRA_MODULES",), "prepend"))
        for name in candidates:
            fields = dict(bundle=str(bundle), gtk3_module=True, gtk_login=name)
            if gtk4:
                fields["gtk4_module"] = True
            if clear:
                fields["gtk_clear_theme"] = True
            path, text = gtk_login.managed_login(config, fields)
            if path != old_path and read(path) is not None:
                raise RuntimeError(f"GTK 登录文件 {name} 已被占用，已保留原配置")
            candidate = folder / name
            candidate.write_text(text)
            generated = _generated(folder.parent)
            candidate.unlink()
            conflicts = []
            for key in frameworks:
                keys = gtk_login.entry_mismatch(bundle, key, generated)
                if key == "gtk3" and generated.get("GTK3_MODULES") != expected and "GTK3_MODULES" not in keys:
                    keys += ("GTK3_MODULES",)
                if (gtk4 and key != "gtk3" and generated.get("GIO_EXTRA_MODULES") != expected_gio
                        and "GIO_EXTRA_MODULES" not in keys):
                    keys += ("GIO_EXTRA_MODULES",)
                if keys:
                    conflicts.append(LoginIssue(key, "login", keys, "late"))
            if not conflicts:
                changes = [(path, old_text if path == old_path else None, text)]
                if old_path and old_path != path:
                    changes.append((old_path, old_text, None))
                return GtkLoginPlan(path, text, tuple(issues), tuple(changes), clear, gtk4)
            issues.extend(conflicts)
    keys = "、".join(dict.fromkeys(key for issue in conflicts for key in issue.keys))
    raise RuntimeError(f"GTK 登录设置仍有覆盖或重复模块（{keys}），已保留原配置")


def _check_named_entry(target, state, data, config, theme):
    from .integration import check_link, read

    bundle = Path(target.bundle)
    link = data / "themes" / theme
    check_link(link, entry_path(state, data / "themebridge", theme))
    if target.framework == "gtk3":
        press_module(bundle)
        login = gtk_login.managed_login(config, state)
        if not login or read(login[0]) != login[1]:
            raise RuntimeError("GTK 3 事件模块登录设置缺失或已改变")
    if state.get("gtk_entry"):
        version = "gtk-3.0" if target.framework == "gtk3" else "gtk-4.0"
        for relative, expected in entry_sheets(bundle, theme):
            if relative.parts[0] == version and read(link / relative) != expected:
                raise RuntimeError("GTK 主题入口已改变")
        data = bundle
    sheets = REGISTRY[target.framework].paths(data, theme)
    if any(not present(sheet) for sheet in sheets if sheet.is_relative_to(data / "themes")):
        raise RuntimeError("GTK 样式文件不完整")


def _check_overlay(state, data, config):
    from .custom_gtk import overlay_sheets, render_tokens
    from .integration import read

    sheet = gtk_state.recorded_overlay(state, data)
    profile = state["selection"]["profile"]
    if (read(sheet) != '@import url("tokens.css");\n'
            or read(sheet.with_name("tokens.css")) != render_tokens(profile)
            or not all(present(sheet.with_name(name)) for name in overlay_sheets(profile))):
        raise RuntimeError("libadwaita 变体资源不符")
    css = css_path(config)
    current = read(css)
    if stylesheet(current, css, data, state, state) != current:
        raise RuntimeError("libadwaita 有其他未暂停的变体导入")


def config_evidence(target, data, config, current, *, high_contrast=False):
    """从本次部署核对该框架的配置。没有实例加载或控件证据时最多判定为已配置。"""
    from .core import BUILTINS
    from .integration import deployed, read_state

    if target.framework not in ("gtk3", "gtk4", "libadwaita"):
        raise ValueError("未知 GTK 框架")
    if high_contrast:
        return target.evidence("limit", "high-contrast", "系统高对比度优先，未检查普通 GTK 配色")
    try:
        state = read_state(data / "themebridge", config)
        if not state:
            return target.evidence("config", "unknown", "没有已应用的桌面记录")
        if "gtk" not in deployed(state):
            return target.evidence("limit", "absent", "本次部署未启用 GTK 适配器")
        if not current or not current.get("gtk-theme"):
            return target.evidence("config", "unknown", "无法核实当前桌面选择")
        if gtk_state.external(state, current):
            return target.evidence("limit", "external", "用户已改选其他 GTK 主题，暂停跟随")
        theme = current["gtk-theme"]
        selection = state.get("selection")
        if not selection or len(state["themes"]) != 1:
            return target.evidence("config", "unknown", "旧部署尚未核实当前变体和单一入口")
        if (state["bundle"] != target.bundle or selection.get("theme") != target.theme
                or selection.get("variant") != target.variant or selection.get("style") != state["style"]
                or theme not in index((state["style"],))):
            return target.evidence("config", "conflict", "GTK 选择或部署来源与本次检查不符")
        if personal(theme):
            validate_profile(selection["profile"], state["style"])
        elif state["style"] not in BUILTINS.styles or selection != BUILTINS.selection(state["style"]):
            return target.evidence("config", "unknown", "内置主题记录与当前版本不符，请重新应用")
        if target.framework != "gtk3" and (state.get("gtk4_module") or gtk_login.has_gtk4(Path(target.bundle))):
            from .integration import read
            gtk4_environment(Path(target.bundle), {})
            login = gtk_login.managed_login(config, state)
            if not state.get("gtk4_module") or not login or read(login[0]) != login[1]:
                raise RuntimeError("GTK 4 设置模块登录设置缺失或已改变")
        if target.framework == "libadwaita":
            _check_overlay(state, data, config)
        else:
            _check_named_entry(target, state, data, config, theme)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return target.evidence("config", "unknown", "无法读取 GTK 配置或部署记录")
    except RuntimeError:
        message = {"gtk3": "GTK 3 入口、事件模块或登录配置不符", "gtk4": "GTK 4 入口或样式不符",
                   "libadwaita": "libadwaita 变体导入或资源不符"}
        return target.evidence("config", "conflict", message[target.framework])
    return target.evidence("config", "match", "已核对此框架的 GTK 部署记录和受管入口")
