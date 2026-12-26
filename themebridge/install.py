# SPDX-License-Identifier: GPL-3.0-or-later
"""User-owned deployment. Keep the original preferences until explicit restore."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
from contextlib import contextmanager, ExitStack

from .core import (ROOT, BUNDLE, BUILTINS, THEMES, SCHEMES, CATALOG, ACCENTS, prepare_theme,
                   selected_style, theme_folder, theme_name, validate, xdg)
from .packages import load_themes

MARKER = ".themebridge-install.json"
APP_ID = "io.github.themebridge.Manager"
OLD_IMPORT = '@import url("../../.local/share/themes/adw-gtk3/gtk-4.0/accent-widgets.css");'


def manifest(runtime):
    result = {}
    for file in runtime.rglob("*"):
        if file.is_symlink():
            raise RuntimeError(f"安装目录中出现符号链接，已保留 {file}")
        if file.is_file() and file != runtime / MARKER:
            result[str(file.relative_to(runtime))] = hashlib.sha256(file.read_bytes()).hexdigest()
    return result


def read(path):
    if path.is_symlink():
        raise RuntimeError(f"不会覆盖符号链接 {path}")
    return path.read_bytes().decode() if path.exists() else None


def write(path, text):
    if text is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(text.encode())
            tmp.flush()
            name.chmod(mode)
            name.replace(path)
        finally:
            name.unlink(missing_ok=True)


def move_into_place(new, runtime, scratch, rollback):
    if runtime.exists():
        saved = scratch / "previous"
        runtime.rename(saved)
        rollback.callback(saved.rename, runtime)
    if new is not None:
        new.rename(runtime)
        rollback.callback(runtime.rename, new)


class Installation:
    def __init__(self, desktop):
        self.desktop = desktop
        self.data = xdg("XDG_DATA_HOME", ".local/share")
        self.config = xdg("XDG_CONFIG_HOME", ".config")
        self.runtime = self.data / "themebridge"
        self.marker = self.runtime / MARKER
        self.css = self.config / "gtk-4.0/gtk.css"
        self.environment = self.config / "environment.d/99-themebridge.conf"
        self.launcher = self.data / "applications" / (APP_ID + ".desktop")
        self.autostart = self.config / "autostart/themebridge-sync.desktop"
        self.executable = self.runtime / "bin/themebridge"

    @property
    def installed(self):
        return self.marker.is_file()

    @contextmanager
    def lock(self, purpose="modify"):
        cache = xdg("XDG_CACHE_HOME", ".cache") / "themebridge"
        cache.mkdir(parents=True, exist_ok=True)
        with (cache / (purpose + ".lock")).open("a") as stream:
            flags = fcntl.LOCK_EX | (fcntl.LOCK_NB if purpose == "watch" else 0)
            fcntl.flock(stream, flags)
            yield

    def state(self):
        if self.runtime.is_symlink() or (self.runtime.exists() and not self.installed):
            raise RuntimeError(f"已有未受管理的目录，已保留 {self.runtime}")
        if not self.installed:
            return None
        state = json.loads(read(self.marker))
        if state.get("version") != 1 or state.get("config") != str(self.config):
            raise RuntimeError("安装版本或用户配置路径不匹配，已停止操作")
        return state

    def files(self, auto):
        qt = self.runtime / "qt"
        if any(ch in str(self.data) for ch in '\n\r:"`$%\\'):
            raise RuntimeError("用户数据路径包含桌面启动器或 Qt 搜索路径不支持的字符")
        prefix = f'Exec="{self.executable}"'
        icon = self.runtime / "assets" / (APP_ID + ".svg")
        files = {
            self.environment: (
                "# Managed by ThemeBridge\n"
                f'QT_PLUGIN_PATH="{qt}/qt6:{qt}/qt5${{QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}}"\n'
                f'QML_IMPORT_PATH="{qt}/qml${{QML_IMPORT_PATH:+:$QML_IMPORT_PATH}}"\n'
                "QT_STYLE_OVERRIDE=QtAdwaita\nQT_QUICK_CONTROLS_STYLE=QtAdwaita\n"
            ),
            self.launcher: (
                "[Desktop Entry]\nType=Application\nName=ThemeBridge\nName[zh_CN]=ThemeBridge 主题桥\n"
                f"{prefix} gui\nIcon={icon}\nCategories=Settings;DesktopSettings;\n"
            ),
            self.autostart: (
                "[Desktop Entry]\nType=Application\nName=ThemeBridge Sync\nOnlyShowIn=GNOME;\n"
                f"{prefix} watch\n"
            ) if auto else None,
        }
        return files

    def css_block(self, style=CATALOG.default):
        # This stylesheet reads libadwaita's live color and scheme. Any accent
        # in the same family supplies identical tokens for this overlay.
        family = theme_name("blue", False, style)
        url = (self.runtime / "themes" / family / "gtk-4.0/accent-widgets.css").as_uri()
        return f'/* ThemeBridge begin */\n@import url("{url}");\n/* ThemeBridge end */\n'

    def plan(self, old, auto, style=CATALOG.default, remove=False):
        # Only edit our own block. Keep new rules that the user added after installation.
        css = read(self.css)
        block = self.css_block(style)
        if old:
            previous_block = old.get("block", self.css_block())
            if (css or "").count(previous_block) != 1:
                raise RuntimeError(f"主题导入规则已被手动修改，已保留 {self.css}")
            original = old["css"]
            updated = css.replace(previous_block, original["replaced"] if remove else block, 1)
            if remove and not updated and not original["existed"]:
                updated = None
        else:
            if "/* ThemeBridge begin */" in (css or ""):
                raise RuntimeError(f"发现已存在的主题导入规则，请检查 {self.css}")
            first = ((css or "").splitlines(keepends=True) or [""])[0]
            prefix = first if first.rstrip("\r\n") == OLD_IMPORT else ""
            original = {"replaced": prefix, "existed": css is not None}
            updated = block + (css or "")[len(prefix):]
        changes = [(self.css, css, updated)]
        previous = self.files(old["auto"]) if old else {}
        for path, text in self.files(auto).items():
            current = read(path)
            if current != previous.get(path):
                raise RuntimeError(f"存在其他配置或本地改动，已保留 {path}")
            changes.append((path, current, None if remove else text))
        links = {}
        # Upgrades can add or retire whole families. Derive ownership from the
        # previous manifest rather than assuming a fixed number of themes.
        previous_names = self.managed_names(old)
        desired = set() if remove else set(THEMES)
        if not remove and style in CATALOG.profiles:
            desired.update(theme_name(accent, dark, style)
                           for accent in ACCENTS for dark in (False, True))
        for name in sorted(previous_names | desired):
            path = self.data / "themes" / name
            target = self.runtime / "themes" / name
            if name in previous_names:
                if not path.is_symlink() or path.readlink() != target:
                    raise RuntimeError(f"主题路径已改变，已保留 {path}")
            elif path.is_symlink() or path.exists():
                raise RuntimeError(f"主题路径已被占用，已保留 {path}")
            if name not in previous_names or name not in desired:
                links[path] = (target, name in desired)
        return changes, links, original

    @staticmethod
    def managed_names(old):
        return {parts[1] for name in old["files"] if len(parts := name.split("/")) >= 3
                and parts[0] == "themes" and parts[1].startswith("ThemeBridge-")} if old else set()

    def deploy(self, new, changes, links, values):
        with tempfile.TemporaryDirectory(dir=self.data, prefix=".themebridge-backup-") as tmp:
            with ExitStack() as rollback:
                # Publish a complete tree first. On restore keep the old tree until
                # the previous desktop preferences have been reactivated.
                if new is not None and new != self.runtime:
                    move_into_place(new, self.runtime, Path(tmp), rollback)
                for path, (target, add) in links.items():
                    if add:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.symlink_to(target, target_is_directory=True)
                        rollback.callback(path.unlink)
                    else:
                        path.unlink()
                        rollback.callback(path.symlink_to, target)
                for path, before, after in changes:
                    if before != after:
                        write(path, after)
                        rollback.callback(write, path, before)
                before = self.desktop.explicit()
                self.desktop.write(values)
                rollback.callback(self.desktop.write, {k: before[k] for k in values})
                if new is None:
                    move_into_place(None, self.runtime, Path(tmp), rollback)
                rollback.pop_all()

    def apply(self, accent=None, scheme=None, auto=True, style=None):
        with self.lock():
            if self.desktop.high_contrast:
                raise RuntimeError("已启用高对比度，暂停应用主题")
            old = self.state()
            current = self.desktop.current()
            accent = current["accent-color"] if accent is None else accent
            scheme = current["color-scheme"] if scheme is None else scheme
            if scheme not in SCHEMES:
                raise ValueError("无法识别外观模式")
            if style is None:
                style = selected_style(current["gtk-theme"])
            target = theme_name(accent, scheme == "prefer-dark", style)
            values = {"gtk-theme": target}
            for key, value in (("accent-color", accent), ("color-scheme", scheme)):
                if value != current[key]:
                    values[key] = value
            validate(BUNDLE, style)
            changes, links, css = self.plan(old, auto, style)
            if old and manifest(self.runtime) != old["files"]:
                raise RuntimeError("已安装的文件有本地修改，停止更新以保留改动")
            original = old["before"] if old else self.desktop.explicit()
            last = old["last"] if old else {}
            last.update(values)
            data = dict(version=1, config=str(self.config), before=original, last=last,
                        auto=auto, css=css, block=self.css_block(style), style=style)
            profile = CATALOG.profiles.get(style)
            if profile:
                data["profile"] = profile
            if old and BUNDLE == self.runtime and not links and profile == old.get("profile"):
                # Installed switches only update settings and managed configuration.
                data["files"] = old["files"]
                changes.append((self.marker, read(self.marker), json.dumps(data, indent=2)))
                self.deploy(self.runtime, changes, links, values)
                return target
            self.data.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.data, prefix=".themebridge-install-") as tmp:
                stage = Path(tmp) / "release"
                # Keep only the selected user variant in the managed runtime.
                # Imported originals stay in the separate user configuration directory.
                ignore = shutil.ignore_patterns("__pycache__", "*.pyc", MARKER, "ThemeBridge-user-*")
                shutil.copytree(BUNDLE, stage, ignore=ignore)
                if BUNDLE != ROOT:
                    for directory in ("bin", "themebridge", "assets"):
                        shutil.copytree(ROOT / directory, stage / directory, ignore=ignore)
                if profile:
                    for tone in ACCENTS:
                        for dark in (False, True):
                            prepare_theme(stage, stage, tone, dark, style)
                data["files"] = manifest(stage)
                write(stage / MARKER, json.dumps(data, indent=2))
                self.deploy(stage, changes, links, values)
            return target

    def restore(self):
        with self.lock():
            old = self.state()
            if not old:
                return False
            if manifest(self.runtime) != old["files"]:
                raise RuntimeError("安装目录有本地改动，已停止恢复以保护文件")
            changes, links, _ = self.plan(old, False, remove=True)
            current = self.desktop.current()
            values = {k: old["before"][k] for k, v in old["last"].items()
                      if current[k] == v or (k == "gtk-theme" and current[k] in self.managed_names(old))}
            self.deploy(None, changes, links, values)
            return True

    def sync(self):
        with self.lock():
            old = self.state()
            if not old or self.desktop.high_contrast:
                return False
            now = self.desktop.current()
            # A manually chosen GTK theme takes precedence.
            managed = self.managed_names(old)
            if now["gtk-theme"] not in managed:
                return False
            catalog = CATALOG
            entry = catalog.identify(now["gtk-theme"])
            if entry is None:
                # A running watcher can predate a newly imported theme.
                catalog = load_themes(BUILTINS, theme_folder())
                entry = catalog.identify(now["gtk-theme"])
            if entry is None:
                return False
            target = catalog.theme_name(now["accent-color"], now["color-scheme"] == "prefer-dark", entry[0])
            if now["gtk-theme"] == target or target not in managed:
                return False
            link = self.data / "themes" / target
            if not link.is_symlink() or link.readlink() != self.runtime / "themes" / target:
                raise RuntimeError(f"主题路径异常 {link}")
            if not (link / "gtk-3.0/gtk.css").is_file():
                raise RuntimeError(f"缺少主题 {target}")
            self.desktop.write({"gtk-theme": target})
            return True
