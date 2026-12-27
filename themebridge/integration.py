# SPDX-License-Identifier: GPL-3.0-or-later
"""只管理当前用户的桌面集成。程序和引擎始终由运行来源提供。"""
import errno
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
                   applied_style, is_imported, theme_folder, theme_name, validate, xdg)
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
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise RuntimeError(f"已有特殊文件，已保留 {path}")
        return stream.read().decode()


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


def change_file(path, before, after, rollback):
    if read(path) != before:
        raise RuntimeError(f"配置已更改，已保留 {path}")
    if before == after:
        return
    mode = stat.S_IMODE(path.stat().st_mode) if before is not None else None

    def undo():
        # 写入后仍可能收到中断。只撤回本次写入，不覆盖期间出现的用户修改。
        if read(path) == after:
            write(path, before)
            if mode is not None:
                path.chmod(mode)

    rollback.callback(undo)
    write(path, after)


def check_link(path, source):
    if path.parent.is_symlink():
        raise RuntimeError("主题目录是符号链接，已停止操作")
    if source is not None:
        if not path.is_symlink() or path.readlink() != source:
            raise RuntimeError(f"主题路径已改变，已保留 {path}")
    elif path.is_symlink() or path.exists():
        raise RuntimeError(f"主题路径已被占用，已保留 {path}")


def change_link(path, source, target, rollback):
    check_link(path, source)
    if source == target:
        return
    if target is not None:
        path.parent.mkdir(parents=True, exist_ok=True)

    def undo():
        if target is not None:
            if not path.is_symlink() or path.readlink() != target:
                return
            path.unlink()
        if source and not (path.is_symlink() or path.exists()):
            path.symlink_to(source, target_is_directory=True)

    rollback.callback(undo)
    if target is None:
        path.unlink()
    elif source is None:
        path.symlink_to(target, target_is_directory=True)
    else:
        # 同名入口换来源时，旧链接持续可读直到新链接准备好。
        with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
            link = Path(tmp) / path.name
            link.symlink_to(target, target_is_directory=True)
            check_link(path, source)
            link.replace(path)


def move(source, target, rollback):
    identity = source.lstat()

    def undo():
        if target.exists() and os.path.samestat(identity, target.lstat()):
            target.rename(source)

    rollback.callback(undo)
    source.rename(target)


def remove_empty(path):
    try:
        path.rmdir()
    except OSError as exc:
        if exc.errno != errno.ENOTEMPTY:
            raise


def check_resources(root, expected, marker=MARKER):
    if manifest(root, marker) != expected:
        raise RuntimeError("集成目录中的文件有本地修改，已停止操作以保留改动")


def retain_on_conflict(folder, data):
    # 仅在撤回未能完成时使用，不把冲突的文件交给临时目录清理。
    if folder.is_dir() and any(folder.iterdir()):
        saved = Path(tempfile.mkdtemp(dir=data, prefix=".themebridge-conflict-"))
        folder.rename(saved)
        raise RuntimeError(f"撤回时发现本地改动，已保留文件至 {saved}")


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
    if runtime.exists() and not runtime.is_dir():
        raise RuntimeError(f"已有未受管理的文件，已保留 {runtime}")
    if (runtime / LEGACY_MARKER).is_file():
        raise RuntimeError("检测到旧版自动安装的副本。请从新版运行 themebridge migrate 迁移桌面集成。")
    # 首次应用时，资源就绪与设置写完之间没有已发布的选择。
    record = read(runtime / MARKER)
    if record is None:
        return None
    state = json.loads(record)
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
        # 不随部署目录轮换，也不因用户清理缓存而失去互斥。
        watch = purpose == "watch"
        directory = self.data / "themes" if watch else self.data
        directory.mkdir(parents=True, exist_ok=True)
        flags = fcntl.LOCK_EX | (fcntl.LOCK_NB if watch else 0)
        with ExitStack() as stack:
            fd = os.open(directory, os.O_DIRECTORY | (os.O_NOFOLLOW if watch else 0))
            stack.callback(os.close, fd)
            fcntl.flock(fd, flags)
            # 同时和仍在运行的旧版互斥。新部署自身不依赖缓存可用。
            try:
                cache = theme_cache.cache_root()
                cache.mkdir(parents=True, exist_ok=True)
                legacy = os.open(cache / (purpose + ".lock"),
                                 os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            except OSError:
                pass
            else:
                stack.callback(os.close, legacy)
                fcntl.flock(legacy, flags)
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
            check_link(path, source)
            if source != target:
                links.append((path, source, target))
        return changes, links

    def _write_preferences(self, changes, values, rollback):
        for path, before, after in changes:
            change_file(path, before, after, rollback)
        if values:
            before = self.desktop.explicit()

            def undo():
                current = self.desktop.explicit()
                revert = {k: before[k] for k, v in values.items()
                          if current[k] == v and before[k] != v}
                if revert:
                    self.desktop.write(revert)

            rollback.callback(undo)
            self.desktop.write(values)

    def _publish(self, old, new, rollback):
        previous = read(self.marker)
        if (json.loads(previous) if previous is not None else None) != old:
            raise RuntimeError("桌面恢复记录已改变，已停止操作")
        change_file(self.marker, previous, json.dumps(new, indent=2), rollback)

    def deploy(self, old, new, changes, links, values, *, stage=None):
        """在同一把锁内切换资源、入口和设置。最后才原子发布已应用的选择。"""
        with tempfile.TemporaryDirectory(dir=self.data, prefix=".themebridge-backup-") as tmp:
            backup = Path(tmp) / "previous"
            legacy = old and old["version"] != INTEGRATION_VERSION
            with ExitStack() as rollback:
                rollback.callback(retain_on_conflict, backup, self.data)
                if legacy:
                    # 旧版自动安装目录还含可执行文件，不能按个人资源处理。
                    move(self.runtime, backup, rollback)
                if not old or legacy:
                    self.runtime.mkdir(mode=0o700)
                    rollback.callback(remove_empty, self.runtime)
                if stage is not None:
                    # 不移动现有记录。读者在整个切换期间始终能读取上一次选择。
                    if old and not legacy and (self.runtime / "themes").exists():
                        backup.mkdir()
                        move(self.runtime / "themes", backup / "themes", rollback)
                    if (stage / "themes").exists():
                        move(stage / "themes", self.runtime / "themes", rollback)
                for path, source, target in links:
                    if target:
                        change_link(path, source, target, rollback)
                self._write_preferences(changes, values, rollback)
                for path, source, target in links:
                    if not target:
                        change_link(path, source, target, rollback)
                if new is None:
                    if self.state() != old:
                        raise RuntimeError("桌面恢复记录已改变，已停止操作")
                    move(self.runtime, backup, rollback)
                if backup.exists():
                    # 资源生成或设置写入期间也可能发生手改，清理前再核对一次。
                    check_resources(backup, old["files"], LEGACY_MARKER if legacy else MARKER)
                if new is not None:
                    self._publish(None if legacy else old, new, rollback)
                rollback.pop_all()
            if old and not legacy and backup.exists():
                theme_cache.put(backup, old.get("resources"))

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
                    style=style, selection=CATALOG.selection(style), themes=names)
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
                self.deploy(old, data, changes, links, values)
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
            try:
                self.deploy(old, data, changes, links, values, stage=stage)
            except BaseException:
                # 当前资源移回暂存区后，再判断能否丢弃或缓存，避免丢失操作中的修改。
                try:
                    check_resources(stage, data["files"])
                except (OSError, RuntimeError):
                    retain_on_conflict(stage, self.data)
                raise
            rollback.pop_all()

    def _checked_state(self):
        old = self.state()
        if not old and self.runtime.exists():
            raise RuntimeError(f"已有未受管理的目录，已保留 {self.runtime}")
        if old:
            check_resources(self.runtime, old["files"])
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
                style = applied_style(old, current, catalog=CATALOG) or CATALOG.default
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
            self.deploy(old, None, changes, links, values)
            return True

    def sync(self, *, automatic=False):
        with self.lock():
            old = self.state()
            if not old or self.desktop.high_contrast:
                return False
            if automatic and (not old["auto"] or not self.autostart.is_file()
                              or (old["root"], old["bundle"]) != (str(ROOT), str(BUNDLE))):
                return False
            now = self.desktop.current()
            name = now["gtk-theme"]
            if name not in old["themes"]:
                return False
            catalog = CATALOG
            if name.startswith("ThemeBridge-user-"):
                # 监听进程可能比刚导入的主题更早启动。
                catalog = load_themes(BUILTINS, theme_folder())
            style = applied_style(old, now, catalog=catalog)
            if name != old["last"]["gtk-theme"]:
                # 仅对显式换到受管链接的旧版多入口部署接受外部变体选择。
                entry = catalog.identify(name)
                style = entry[0] if entry else None
            if not style:
                return False
            target = catalog.theme_name(now["accent-color"], now["color-scheme"] == "prefer-dark", style)
            if target not in old["themes"]:
                return False
            bundle = Path(old["bundle"])
            for item in {name, target}:
                check_link(self.data / "themes" / item, theme_path(bundle, self.runtime, item))
            link = self.data / "themes" / target
            if not all((link / toolkit / "gtk.css").is_file() for toolkit in ("gtk-3.0", "gtk-4.0")):
                raise RuntimeError("主题文件不完整，暂停同步")
            new = dict(old, last=old["last"] | {"gtk-theme": target})
            if style != old["style"] or "selection" not in old:
                sheet = overlay_path(bundle, self.runtime, catalog, style)
                if not sheet.is_file() or not sheet.stat().st_size:
                    raise RuntimeError("主题文件不完整，暂停同步")
                selection = catalog.selection(style)
                if style not in BUILTINS.styles:
                    profile = read(link / "themebridge.json")
                    if not profile or json.loads(profile) != selection["profile"]:
                        raise RuntimeError("个人主题已更改或不可用，请重新应用")
                new.update(style=style, selection=selection, block=overlay_block(sheet))
            # 配色未变时也修复旧的独立引擎导入。
            change = self._css_change(old, new)
            values = {"gtk-theme": target} if name != target else {}
            if not values and new == old and change[1] == change[2]:
                return False
            with ExitStack() as rollback:
                self._write_preferences([change], values, rollback)
                if new != old:
                    self._publish(old, new, rollback)
                rollback.pop_all()
            return True
