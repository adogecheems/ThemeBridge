# SPDX-License-Identifier: GPL-3.0-or-later
"""只管理当前用户的桌面集成。程序和引擎始终由运行来源提供。"""
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from contextlib import contextmanager, ExitStack

from . import theme_cache
from .core import (ROOT, BUNDLE, BUILTINS, THEMES, KEYS, SCHEMES, CATALOG, ACCENTS, prepare_theme,
                   is_imported, selected_style, theme_folder, theme_name, validate, xdg)
from .engines import QT_STYLE
from .gtk_imports import update_standalone_imports
from .packages import load_themes

MARKER = ".themebridge-integration.json"
LEGACY_MARKER = ".themebridge-install.json"
INTEGRATION_VERSION = 1


def manifest(runtime, marker=MARKER):
    return theme_cache.file_manifest(runtime, skip=marker)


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


def theme_path(bundle, runtime, name):
    base = runtime if name.startswith("ThemeBridge-user-") else bundle
    return base / "themes" / name


def overlay_path(bundle, runtime, catalog, style):
    # 增强样式实时读取 GNOME 配色，同一变体共用一个入口。
    family = catalog.theme_name("blue", False, style)
    return theme_path(bundle, runtime, family) / "gtk-4.0/accent-widgets.css"


def overlay_block(path):
    return f'/* ThemeBridge begin */\n@import url("{path.as_uri()}");\n/* ThemeBridge end */\n'


def check_restore_data(state, config):
    if state.get("config") != str(config):
        raise RuntimeError("用户配置路径不匹配，已停止操作")
    before, last = state.get("before"), state.get("last")
    if (not isinstance(before, dict) or set(before) != set(KEYS)
            or not isinstance(last, dict) or "gtk-theme" not in last or not last.keys() <= set(KEYS)
            or not all(isinstance(v, str) for v in last.values())
            or not all(isinstance(v, str) or v is None for v in before.values())
            or not isinstance(state.get("auto"), bool) or not isinstance(state.get("css_existed"), bool)
            or not isinstance(state.get("files"), dict) or not isinstance(state.get("style"), str)
            or not isinstance(state.get("block"), str)
            or not state["block"].startswith("/* ThemeBridge begin */\n")
            or not state["block"].endswith("/* ThemeBridge end */\n")):
        raise RuntimeError("桌面恢复记录不完整，已保留原文件")
    for values in (before, last):
        for key, options in (("accent-color", ACCENTS), ("color-scheme", SCHEMES)):
            if values.get(key) is not None and values[key] not in options:
                raise RuntimeError(f"桌面恢复记录中 {key} 无效，已保留原文件")


def read_state(runtime, config):
    if runtime.is_symlink():
        raise RuntimeError(f"集成目录是符号链接，已保留 {runtime}")
    if (runtime / LEGACY_MARKER).is_file():
        raise RuntimeError("检测到旧版自动安装的副本。请从新版运行 themebridge migrate 迁移桌面集成。")
    if not runtime.exists():
        return None
    if not (runtime / MARKER).is_file():
        raise RuntimeError(f"已有未受管理的目录，已保留 {runtime}")
    state = json.loads(read(runtime / MARKER))
    if not isinstance(state, dict) or state.get("version") != INTEGRATION_VERSION:
        raise RuntimeError("桌面集成记录版本不匹配，请先用原管理器恢复桌面集成。")
    check_restore_data(state, config)
    if (not isinstance(state.get("themes"), list)
            or not all(isinstance(name, str) and re.fullmatch("ThemeBridge-[a-z0-9-]+", name)
                       for name in state["themes"])
            or not all(isinstance(state.get(k), str) and Path(state[k]).is_absolute()
                       for k in ("bundle", "root"))):
        raise RuntimeError("桌面集成记录中的主题或路径无效，已停止操作")
    return state


def source_bundle(data):
    runtime = data / "themebridge"
    if (runtime / LEGACY_MARKER).is_file():
        return runtime
    old = read_state(runtime, xdg("XDG_CONFIG_HOME", ".config"))
    return Path(old["bundle"]) if old else BUNDLE


class DesktopIntegration:
    def __init__(self, desktop):
        self.desktop = desktop
        self.data = xdg("XDG_DATA_HOME", ".local/share")
        self.config = xdg("XDG_CONFIG_HOME", ".config")
        self.runtime = self.data / "themebridge"
        self.marker = self.runtime / MARKER
        self.css = self.config / "gtk-4.0/gtk.css"
        self.environment = self.config / "environment.d/99-themebridge.conf"
        self.autostart = self.config / "autostart/themebridge-sync.desktop"

    @property
    def executable(self):
        return ROOT / "bin/themebridge"

    @property
    def integrated(self):
        return self.marker.is_file()

    @property
    def legacy(self):
        return (self.runtime / LEGACY_MARKER).is_file()

    @property
    def paths_changed(self):
        old = self.state()
        return not old or (old["root"], old["bundle"]) != (str(ROOT), str(BUNDLE))

    @contextmanager
    def lock(self, purpose="modify"):
        cache = xdg("XDG_CACHE_HOME", ".cache") / "themebridge"
        cache.mkdir(parents=True, exist_ok=True)
        with (cache / (purpose + ".lock")).open("a") as stream:
            flags = fcntl.LOCK_EX | (fcntl.LOCK_NB if purpose == "watch" else 0)
            fcntl.flock(stream, flags)
            yield

    def state(self):
        return read_state(self.runtime, self.config)

    def files(self, auto, source=None):
        # 先按上次应用的来源检查文件归属，允许开发版与发行包互相接替。
        qt = (Path(source["bundle"]) if source else BUNDLE) / "qt"
        executable = Path(source["root"]) / "bin/themebridge" if source else self.executable
        if any(ch in str(path) for path in (qt, executable) for ch in '\n\r:"`$%\\'):
            raise RuntimeError("程序路径包含同步启动项或 Qt 搜索路径不支持的字符")
        return {
            self.environment: (
                "# Managed by ThemeBridge\n"
                f'QT_PLUGIN_PATH="{qt}/qt6:{qt}/qt5${{QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}}"\n'
                f'QML_IMPORT_PATH="{qt}/qml${{QML_IMPORT_PATH:+:$QML_IMPORT_PATH}}"\n'
                f"QT_STYLE_OVERRIDE={QT_STYLE}\nQT_QUICK_CONTROLS_STYLE={QT_STYLE}\n"
            ),
            self.autostart: (
                "[Desktop Entry]\nType=Application\nName=ThemeBridge Sync\nOnlyShowIn=GNOME;\n"
                f'Exec="{executable}" watch\n'
            ) if auto else None,
        }

    def css_block(self, style=CATALOG.default):
        return overlay_block(overlay_path(BUNDLE, self.runtime, CATALOG, style))

    def _css_change(self, old, new):
        css = read(self.css)
        block = new["block"] if new else ""
        if old:
            previous_block = old["block"]
            if not previous_block or (css or "").count(previous_block) != 1:
                raise RuntimeError(f"主题导入规则已被手动修改，已保留 {self.css}")
            updated = css.replace(previous_block, block, 1)
        else:
            if "/* ThemeBridge begin */" in (css or ""):
                raise RuntimeError(f"发现已存在的主题导入规则，请检查 {self.css}")
            new["css_existed"] = css is not None
            updated = block + (css or "")
        updated = update_standalone_imports(updated, self.css, self.data, restore=new is None)
        if not new and not updated and not old["css_existed"]:
            updated = None
        return self.css, css, updated

    def plan(self, old, new):
        changes = [self._css_change(old, new)]
        previous = self.files(old["auto"], old) if old else {}
        desired = self.files(new["auto"]) if new else {}
        for path in (self.environment, self.autostart):
            current = read(path)
            if current != previous.get(path):
                raise RuntimeError(f"存在其他配置或本地改动，已保留 {path}")
            changes.append((path, current, desired.get(path)))

        links = []
        before = set(old["themes"]) if old else set()
        after = set(new["themes"]) if new else set()
        for name in sorted(before | after):
            path = self.data / "themes" / name
            source = theme_path(Path(old["bundle"]), self.runtime, name) if name in before else None
            target = theme_path(BUNDLE, self.runtime, name) if name in after else None
            if source:
                if not path.is_symlink() or path.readlink() != source:
                    raise RuntimeError(f"主题路径已改变，已保留 {path}")
            elif path.is_symlink() or path.exists():
                raise RuntimeError(f"主题路径已被占用，已保留 {path}")
            if source != target:
                links.append((path, source, target))
        return changes, links

    def _write_preferences(self, changes, values, rollback):
        for path, before, after in changes:
            if before != after:
                if read(path) != before:
                    raise RuntimeError(f"配置已更改，已保留 {path}")
                write(path, after)
                rollback.callback(write, path, before)
        if values:
            before = self.desktop.explicit()
            self.desktop.write(values)
            rollback.callback(self.desktop.write, {k: before[k] for k in values})

    def deploy(self, new, changes, links, values, *, previous_resources=None):
        with tempfile.TemporaryDirectory(dir=self.data, prefix=".themebridge-backup-") as tmp:
            with ExitStack() as rollback:
                if new is not None and new != self.runtime:
                    move_into_place(new, self.runtime, Path(tmp), rollback)
                for path, source, target in links:
                    if source:
                        path.unlink()
                        rollback.callback(path.symlink_to, source, target_is_directory=True)
                    if target:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.symlink_to(target, target_is_directory=True)
                        rollback.callback(path.unlink)
                self._write_preferences(changes, values, rollback)
                if new is None:
                    move_into_place(None, self.runtime, Path(tmp), rollback)
                rollback.pop_all()
            theme_cache.put(Path(tmp) / "previous", previous_resources)

    def _configure(self, old, style, auto, values, *, extra_changes=()):
        validate(BUNDLE, style)
        if auto and not os.access(self.executable, os.X_OK):
            raise RuntimeError(f"找不到可执行的同步程序 {self.executable}")
        names = list(THEMES)
        imported = is_imported(style)
        if imported:
            names.extend(theme_name(accent, dark, style) for accent in ACCENTS for dark in (False, True))
        data = dict(version=INTEGRATION_VERSION, config=str(self.config), root=str(ROOT), bundle=str(BUNDLE),
                    before=old["before"] if old else self.desktop.explicit(),
                    last=(old["last"] if old else {}) | values, auto=auto,
                    css_existed=old["css_existed"] if old else False, block=self.css_block(style),
                    style=style, themes=names)
        changes, links = self.plan(old, data)
        changes.extend(extra_changes)
        key = None
        if imported:
            profile = CATALOG.profiles[style]
            if load_themes(BUILTINS, theme_folder()).profiles.get(style) != profile:
                raise RuntimeError("个人主题已更改或不可用，请重新打开主题桥确认预览后再应用。")
            key = theme_cache.source_key(BUNDLE, profile)
            if old and old["style"] == style and old.get("resources") == theme_cache.stamp(key, old["files"]):
                # 已在锁内核对当前文件。切换配色只需随桌面设置一起更新恢复记录。
                data.update(files=old["files"], resources=old["resources"])
                changes.append((self.marker, read(self.marker), json.dumps(data, indent=2)))
                self.deploy(self.runtime, changes, links, values)
                return

        self.data.mkdir(parents=True, exist_ok=True)
        with (tempfile.TemporaryDirectory(dir=self.data, prefix=".themebridge-stage-") as tmp,
              ExitStack() as rollback):
            stage = Path(tmp) / "integration"
            stage.mkdir()
            data["files"] = {}
            if key:
                cached = theme_cache.take(key, stage)
                if cached is not None:
                    data["files"], data["resources"] = cached
                    rollback.callback(theme_cache.put, stage, data["resources"])
                else:
                    for tone in ACCENTS:
                        for dark in (False, True):
                            prepare_theme(BUNDLE, stage, tone, dark, style)
                    data["files"] = manifest(stage)
                    data["resources"] = theme_cache.stamp(key, data["files"])
            write(stage / MARKER, json.dumps(data, indent=2))
            self.deploy(stage, changes, links, values, previous_resources=old and old.get("resources"))
            rollback.pop_all()

    def _checked_state(self):
        old = self.state()
        if old and manifest(self.runtime) != old["files"]:
            raise RuntimeError("集成目录中的文件有本地修改，已停止操作以保留改动")
        return old

    def apply(self, accent=None, scheme=None, auto=True, style=None):
        with self.lock():
            if self.desktop.high_contrast:
                raise RuntimeError("已启用高对比度，暂停应用主题")
            old = self._checked_state()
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
            self._configure(old, style, auto, values)
            return target

    def migrate(self):
        from .legacy import migration_plan
        with self.lock():
            if not self.legacy:
                return False
            old, launcher = migration_plan(self)
            self._configure(old, old["style"], old["auto"], {}, extra_changes=[launcher])
            return True

    def restore(self):
        with self.lock():
            old = self._checked_state()
            if not old:
                return False
            changes, links = self.plan(old, None)
            current = self.desktop.current()
            values = {k: old["before"][k] for k, v in old["last"].items()
                      if current[k] == v or (k == "gtk-theme" and current[k] in old["themes"])}
            self.deploy(None, changes, links, values, previous_resources=old.get("resources"))
            return True

    def sync(self):
        with self.lock():
            old = self.state()
            if not old or self.desktop.high_contrast:
                return False
            now = self.desktop.current()
            managed = old["themes"]
            catalog = CATALOG
            entry = catalog.identify(now["gtk-theme"])
            if not entry and now["gtk-theme"].startswith("ThemeBridge-user-"):
                # 监听进程可能比刚导入的主题更早启动。
                catalog = load_themes(BUILTINS, theme_folder())
                entry = catalog.identify(now["gtk-theme"])
            if entry is None or now["gtk-theme"] not in managed:
                return False
            target = catalog.theme_name(now["accent-color"], now["color-scheme"] == "prefer-dark", entry[0])
            if target not in managed:
                return False
            link = self.data / "themes" / target
            source = theme_path(Path(old["bundle"]), self.runtime, target)
            if not link.is_symlink() or link.readlink() != source:
                raise RuntimeError("主题链接已改变，暂停同步")
            if not all((link / toolkit / "gtk.css").is_file() for toolkit in ("gtk-3.0", "gtk-4.0")):
                raise RuntimeError("主题文件不完整，暂停同步")
            # 其他工具也能在已部署的变体之间切换，GTK 4 的用户导入须一起切换。
            new = old
            changes = []
            if entry[0] != old["style"]:
                sheet = overlay_path(Path(old["bundle"]), self.runtime, catalog, entry[0])
                if not sheet.is_file() or not sheet.stat().st_size:
                    raise RuntimeError("主题文件不完整，暂停同步")
                new = dict(old, style=entry[0], block=overlay_block(sheet))
                record = read(self.marker)
                if not record or json.loads(record) != old:
                    raise RuntimeError("桌面恢复记录已改变，暂停同步")
                changes.append((self.marker, record, json.dumps(new, indent=2)))
            # 旧版已应用的主题即使配色未变，也可能仍有独立引擎的导入。
            path, before, after = self._css_change(old, new)
            values = {"gtk-theme": target} if now["gtk-theme"] != target else {}
            if not values and not changes and before == after:
                return False
            changes.append((path, before, after))
            with ExitStack() as rollback:
                self._write_preferences(changes, values, rollback)
                rollback.pop_all()
            return True
