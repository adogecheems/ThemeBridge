# SPDX-License-Identifier: GPL-3.0-or-later
"""只管理当前用户的桌面集成。程序和引擎始终由运行来源提供。"""
import errno
import fcntl
import json
import os
from pathlib import Path
import stat
import tempfile
from contextlib import contextmanager, ExitStack

from . import gtk_login, gtk_state, qt_login, theme_cache
from .engines import INSTALLED, PROVIDERS
from .core import (ROOT, BUNDLE, BUILTINS, KEYS, SCHEMES, CATALOG, ACCENTS, prepare_theme,
                   applied_style, theme_folder, theme_name, validate, xdg)
from .packages import load_themes

if "gtk" in INSTALLED:
    from . import gtk_adapter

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


def exchange(left, right, rollback):
    """同名个人变体原地更新。Linux 的目录交换不会让当前入口短暂悬空。"""
    import ctypes
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is None:
        raise RuntimeError("当前系统不支持原子交换主题目录，已保留原主题")
    at_fdcwd, rename_exchange = -100, 2

    def swap():
        if rename(at_fdcwd, os.fsencode(left), at_fdcwd, os.fsencode(right), rename_exchange):
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error), left)

    incoming = right.lstat()

    def undo():
        if os.path.samestat(incoming, left.lstat()):
            swap()

    rollback.callback(undo)
    swap()


def stage_themes(active, incoming, backup, rollback):
    """先让新旧配色都可读。返回在旧链接移除后才能执行的回收操作。"""
    if active.is_symlink() or incoming.is_symlink():
        raise RuntimeError("个人资源目录是符号链接，已停止操作")
    if not active.exists():
        if incoming.exists():
            move(incoming, active, rollback)
        return None
    backup.mkdir(exist_ok=True)
    previous = backup / active.name
    if not incoming.exists():
        return lambda: move(active, previous, rollback)

    old = {path.name for path in active.iterdir()}
    new = {path.name for path in incoming.iterdir()}
    if old == new:
        exchange(active, incoming, rollback)
        move(incoming, previous, rollback)
        return None
    if not old.isdisjoint(new):
        raise RuntimeError("个人变体资源目录存在冲突，已保留")
    for name in sorted(new):
        move(incoming / name, active / name, rollback)

    def retire():
        previous.mkdir()
        rollback.callback(remove_empty, previous)
        for name in sorted(old):
            move(active / name, previous / name, rollback)

    return retire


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


def deployed(state):
    # 早期记录及旧版自动安装始终同时接管 GTK 和 Qt。
    return state.get("providers", PROVIDERS) if state else ()


def check_restore_data(state, config):
    if state.get("config") != str(config):
        raise RuntimeError("用户配置路径不匹配，已停止操作")
    providers = deployed(state)
    if ("providers" in state and (not isinstance(providers, list) or not providers
            or providers != [key for key in PROVIDERS if key in providers])):
        raise RuntimeError("桌面适配器记录无效，已保留原文件")
    gtk = "gtk" in providers
    before, last = state.get("before"), state.get("last")
    if (not isinstance(before, dict) or set(before) != set(KEYS)
            or not isinstance(last, dict) or ("gtk-theme" in last) != gtk or not last.keys() <= set(KEYS)
            or not all(isinstance(v, str) for v in last.values())
            or not all(isinstance(v, str) or v is None for v in before.values())
            or ("gtk3_module" in state and (not gtk or state["gtk3_module"] is not True))
            or not isinstance(state.get("auto"), bool) or not isinstance(state.get("css_existed"), bool)
            or not isinstance(state.get("files"), dict) or not isinstance(state.get("style"), str)
            or not isinstance(state.get("block"), str)
            or (gtk and (not state["block"].startswith("/* ThemeBridge begin */\n")
                         or not state["block"].endswith("/* ThemeBridge end */\n")))
            or (not gtk and (state["block"] or state["auto"] or state["css_existed"]
                             or state.get("themes") != [] or state["files"] or "gtk_entry" in state))):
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
    if (("gtk" in deployed(state) and not gtk_state.valid_entries(state, BUILTINS))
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
        self.css = gtk_state.css_path(self.config)
        self.environment = self.config / "environment.d/99-themebridge.conf"
        self.gtk3_environment = self.config / "environment.d/99-themebridge-gtk3.conf"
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
        return (not old or (old["root"], old["bundle"]) != (str(ROOT), str(BUNDLE))
                or tuple(deployed(old)) != INSTALLED)

    @property
    def login_changed(self):
        old = self.state()
        return (not old or (old["root"], old["bundle"]) != (str(ROOT), str(BUNDLE))
                or tuple(deployed(old)) != INSTALLED
                or ("gtk" in INSTALLED and not old.get("gtk3_module")))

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
        bundle = Path(source["bundle"]) if source else BUNDLE
        executable = Path(source["root"]) / "bin/themebridge" if source else self.executable
        if any(ch in str(path) for path in (bundle, executable) for ch in '\n\r:"`$%\\'):
            raise RuntimeError("程序路径包含同步启动项或 Qt 搜索路径不支持的字符")
        providers = deployed(source) if source else INSTALLED
        files = {}
        if "qt" in providers:
            files[self.environment] = qt_login.login_environment(bundle)
        if "gtk" in providers:
            files[self.autostart] = (
                "[Desktop Entry]\nType=Application\nName=ThemeBridge Sync\nOnlyShowIn=GNOME;\n"
                f'Exec="{executable}" watch\n'
            ) if auto else None
            if source is None or source.get("gtk3_module"):
                files[self.gtk3_environment] = gtk_login.login_environment(bundle)
        return files

    def css_block(self, style=CATALOG.default):
        return gtk_state.overlay_block(gtk_state.overlay_path(BUNDLE, self.runtime, CATALOG, style))

    def _css_change(self, old, new):
        css = read(self.css)
        updated = gtk_state.stylesheet(css, self.css, self.data, old, new)
        if old is None:
            new["css_existed"] = css is not None
        return self.css, css, updated

    def plan(self, old, new):
        gtk_old = old if "gtk" in deployed(old) else None
        gtk_new = new if "gtk" in deployed(new) else None
        changes = [self._css_change(gtk_old, gtk_new)] if gtk_old or gtk_new else []
        previous = self.files(old["auto"], old) if old else {}
        desired = self.files(new["auto"], new) if new else {}
        for path in dict.fromkeys((*previous, *desired)):
            current = read(path)
            if current != previous.get(path):
                raise RuntimeError(f"存在其他配置或本地改动，已保留 {path}")
            changes.append((path, current, desired.get(path)))

        return changes, self._links(old, new)

    def _links(self, old, new):
        links = list(gtk_state.links(self.data, self.runtime, old, new))
        for path, source, target in links:
            check_link(path, source)
        return links

    def _switch(self, changes, links, values, rollback, new, *, current=None):
        for path, source, target in links:
            if target is not None:
                change_link(path, source, target, rollback)
                gtk_adapter.check_entry(self.data, path.name, new)
        if current and not current({}):
            return False
        retiring = {path.name for path, _, _ in links} if "gtk" not in deployed(new) else set()
        self._write_preferences(changes, values, rollback, retiring)
        if current and not current(values):
            return False
        # 设置写入可能触发其他进程操作入口。复核新入口后再撤下旧链接。
        for path, source, target in links:
            if target is not None:
                check_link(path, target)
                gtk_adapter.check_entry(self.data, path.name, new)
        for path, source, target in links:
            if target is None:
                change_link(path, source, target, rollback)
        if retiring:
            choice = self.desktop.current()["gtk-theme"]
            if choice in retiring and choice != values.get("gtk-theme"):
                raise RuntimeError("切换期间 GTK 主题已改变，已撤回操作，请重试")
        return True

    def _write_preferences(self, changes, values, rollback, retiring):
        for path, before, after in changes:
            change_file(path, before, after, rollback)
        if values:
            before = self.desktop.explicit()
            # 撤下 GTK 时，外部工具可能在生成计划后改选主题或清除偏好。
            if retiring and before["gtk-theme"] not in retiring:
                values = {key: value for key, value in values.items() if key != "gtk-theme"}
                if not values:
                    return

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

    def deploy(self, old, new, changes, links, values, *, stage=None, current=None, expected_theme=None):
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
                retirements = []
                if stage is not None:
                    # 同步只轮换入口文件，始终保留整套个人配色。
                    for part in (("gtk",) if current else ("themes", "gtk")):
                        retire = stage_themes(self.runtime / part, stage / part, backup, rollback)
                        if retire:
                            retirements.append(retire)
                if not self._switch(changes, links, values, rollback, new, current=current):
                    return False
                for retire in retirements:
                    retire()
                if new is None:
                    if self.state() != old:
                        raise RuntimeError("桌面恢复记录已改变，已停止操作")
                    move(self.runtime, backup, rollback)
                if backup.exists():
                    # 资源生成或设置写入期间也可能发生手改，清理前再核对一次。
                    previous = old["files"]
                    if current:
                        previous = {k: v for k, v in previous.items() if k.startswith("gtk/")}
                    check_resources(backup, previous, LEGACY_MARKER if legacy else MARKER)
                    if legacy and read(backup / LEGACY_MARKER) != old["legacy_record"]:
                        raise RuntimeError("旧版安装记录已改变，已停止迁移")
                if new is not None:
                    if stage is not None:
                        check_resources(self.runtime, new["files"])
                    # 清理旧清单时用户仍可能改选刚撤下的入口。先回滚，再按最新选择同步。
                    if current and not current(values):
                        return False
                    if expected_theme is not None and self.desktop.current()["gtk-theme"] != expected_theme:
                        raise RuntimeError("切换期间 GTK 主题已改变，已撤回操作，请重试")
                    self._publish(None if legacy else old, new, rollback)
                rollback.pop_all()
            if old and not legacy and (backup / "themes").is_dir():
                theme_cache.put(backup, old.get("resources"))
            return True

    def _configure(self, old, style, auto, values, *, extra_changes=(), expected_theme=None, entry=None):
        if not INSTALLED:
            raise RuntimeError("请先安装 GTK 或 Qt 适配器")
        validate(BUNDLE, style)
        auto = auto and "gtk" in INSTALLED
        if auto and not os.access(self.executable, os.X_OK):
            raise RuntimeError(f"找不到可执行的同步程序 {self.executable}")
        last = (old["last"] if old else {}) | values
        before = dict(old["before"]) if old else self.desktop.explicit()
        if "gtk" not in INSTALLED:
            # 移除 GTK 时只还原自己仍掌管的入口，尊重外部新选择。
            last.pop("gtk-theme", None)
            if old and self.desktop.current()["gtk-theme"] in old["themes"]:
                values["gtk-theme"] = before["gtk-theme"]
        elif old and "gtk" not in deployed(old):
            before["gtk-theme"] = self.desktop.explicit()["gtk-theme"]
        elif entry is not None:
            # 早期同步可能只更新系统主题名。迁移不重写桌面偏好。
            last["gtk-theme"] = entry
        elif old and len(old["themes"]) > 1:
            expected_theme = last["gtk-theme"]
        gtk = (gtk_adapter.deployment(BUNDLE, self.runtime, CATALOG, BUILTINS, style, last["gtk-theme"])
               if "gtk" in INSTALLED else None)
        data = dict(version=INTEGRATION_VERSION, config=str(self.config), root=str(ROOT), bundle=str(BUNDLE),
                    before=before, providers=list(INSTALLED),
                    last=last, auto=auto,
                    css_existed=old["css_existed"] if old and gtk else False, block=gtk.block if gtk else "",
                    style=style, selection=CATALOG.selection(style), themes=list(gtk.themes) if gtk else [])
        if gtk:
            gtk_adapter.press_module(BUNDLE)
            data["gtk3_module"] = True
            gtk_adapter.plan_entry(data)
        changes, links = self.plan(old, data)
        changes.extend(extra_changes)
        key = None
        profile = CATALOG.profiles[style]
        if style not in BUILTINS.styles:
            if load_themes(BUILTINS, theme_folder()).profiles.get(style) != profile:
                raise RuntimeError("个人主题已更改或不可用，请重新打开主题桥确认预览后再应用。")
        if gtk and gtk.colors:
            key = theme_cache.source_key(BUNDLE, profile)
            if old and old["style"] == style and old.get("resources") == theme_cache.stamp(key, old["files"]):
                # 已在锁内核对当前文件。切换配色只需随桌面设置一起更新恢复记录。
                data.update(files=old["files"], resources=old["resources"])
                self.deploy(old, data, changes, links, values, expected_theme=expected_theme)
                return

        self.data.mkdir(parents=True, exist_ok=True)
        with (tempfile.TemporaryDirectory(dir=self.data, prefix=".themebridge-stage-") as tmp,
              ExitStack() as rollback):
            stage = Path(tmp) / "integration"
            stage.mkdir()
            data["files"] = {}
            if data.get("gtk_entry"):
                gtk_adapter.prepare_entry(stage, data)
                data["files"] = manifest(stage)
            if key:
                cached = theme_cache.take(key, stage)
                if cached is not None:
                    data["files"], data["resources"] = cached
                    rollback.callback(theme_cache.put, stage, data["resources"])
                else:
                    for tone, dark in gtk.colors:
                        prepare_theme(BUNDLE, stage, tone, dark, style)
                    data["files"] = manifest(stage)
                    data["resources"] = theme_cache.stamp(key, data["files"])
            try:
                self.deploy(old, data, changes, links, values, stage=stage, expected_theme=expected_theme)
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
            if style is None and old and len(old["themes"]) > 1:
                style, _ = self._migration_entry(old, current)
            if style is None:
                style = applied_style(old, current, catalog=CATALOG) or CATALOG.default
            gtk = "gtk" in INSTALLED
            target = theme_name(accent, scheme == "prefer-dark", style) if gtk else CATALOG.styles[style]["name"]
            values = {"gtk-theme": target} if gtk else {}
            for key, value in (("accent-color", accent), ("color-scheme", scheme)):
                if value != current[key]:
                    values[key] = value
            self._configure(old, style, auto, values)
            return target

    def _migration_entry(self, old, current):
        name = current["gtk-theme"]
        if name not in old["themes"]:
            # 改用外部主题后保留上次应用的变体。早期同步可能只更新了 style。
            name = old["last"]["gtk-theme"]
            saved = CATALOG.identify(name)
            if not saved or saved[0] != old["style"]:
                name = theme_name(current["accent-color"], current["color-scheme"] == "prefer-dark",
                                  old["style"])
        entry = CATALOG.identify(name)
        if not entry or name not in old["themes"]:
            raise RuntimeError("旧版主题已更改或不可用，请先恢复桌面集成。")
        style = entry[0]
        if gtk_state.personal(name) and old["version"] == INTEGRATION_VERSION:
            profile = read(self.runtime / "themes" / name / "themebridge.json")
            if not profile or json.loads(profile) != CATALOG.profiles[style]:
                raise RuntimeError("个人主题已更改或不可用，请确认预览后重新应用。")
        return style, name

    def migrate(self):
        from .legacy import migration_plan
        with self.lock():
            changes = []
            if self.legacy:
                if "gtk" not in INSTALLED:
                    raise RuntimeError("请安装 GTK 适配器后迁移，或用原管理器恢复桌面集成。")
                old, launcher = migration_plan(self)
                changes.append(launcher)
            else:
                old = self._checked_state()
                if not old or len(old["themes"]) <= 1:
                    return False
            if "gtk" not in INSTALLED:
                raise RuntimeError("迁移旧版入口需要安装 GTK 适配器。也可以先恢复桌面集成。")
            current = self.desktop.current()
            style, name = self._migration_entry(old, current)
            self._configure(old, style, old["auto"], {}, extra_changes=changes,
                            expected_theme=current["gtk-theme"], entry=name)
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
            # 切换中又收到改色时重读一次。持续变化交给下一轮通知，避免长时间占锁。
            for _ in range(2):
                result = self._sync_once(automatic)
                if result is not None:
                    return result
            return False

    def _sync_once(self, automatic):
        old = self.state()

        def enabled():
            if not old or "gtk" not in INSTALLED or self.desktop.high_contrast:
                return False
            return not automatic or (old["auto"] and self.autostart.is_file()
                                     and (old["root"], old["bundle"]) == (str(ROOT), str(BUNDLE)))

        def current(written):
            # 其他设置工具不持有部署锁。只在主题名、配色和无障碍选项仍匹配时提交。
            return enabled() and self.desktop.current() == now | written

        if not enabled():
            return False
        now = self.desktop.current()
        name = now["gtk-theme"]
        if name not in old["themes"]:
            return False
        catalog = CATALOG
        if gtk_adapter.personal(name):
            # 监听进程可能比刚导入的主题更早启动。
            catalog = load_themes(BUILTINS, theme_folder())
        pending = gtk_adapter.refresh(old, now, catalog, applied_style(old, now, catalog=catalog))
        if not pending:
            return False
        new = pending.updated(old, self.runtime, catalog, read)
        gtk_adapter.plan_entry(new)
        links = self._links(old, new)
        # 配色未变时也修复旧的独立引擎导入。
        change = self._css_change(old, new)
        values = {"gtk-theme": pending.target} if name != pending.target else {}
        if not values and new == old and change[1] == change[2]:
            gtk_adapter.check_entry(self.data, name, new)
            return False
        if gtk_adapter.personal(pending.target) and values:
            # 只核对即将公开的配色。不能把被替换的私有文件作为新入口。
            prefix = f"themes/{pending.target}/"
            expected = {path[len(prefix):]: digest for path, digest in old["files"].items()
                        if path.startswith(prefix)}
            folder = self.runtime / "themes" / pending.target
            if (folder.parent.is_symlink() or not expected
                    or theme_cache.file_manifest(folder) != expected):
                raise RuntimeError("个人主题资源存在本地修改，已暂停同步")
        if new != old and (old.get("gtk_entry") or new.get("gtk_entry")):
            with tempfile.TemporaryDirectory(dir=self.data, prefix=".themebridge-entry-") as tmp:
                stage = Path(tmp)
                if new.get("gtk_entry"):
                    gtk_adapter.prepare_entry(stage, new)
                new["files"] = {k: v for k, v in old["files"].items()
                                if not k.startswith("gtk/")} | manifest(stage)
                if not self.deploy(old, new, [change], links, values, stage=stage, current=current):
                    return None
                return True
        with ExitStack() as rollback:
            if not self._switch([change], links, values, rollback, new, current=current):
                return None
            if new != old:
                if not current(values):
                    return None
                self._publish(old, new, rollback)
            rollback.pop_all()
        return True
