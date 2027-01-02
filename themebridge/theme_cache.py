# SPDX-License-Identifier: GPL-3.0-or-later
"""在部署锁内复用个人变体。当前资源留在集成目录，只缓存已切走的变体。"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

from .core import ACCENTS, TOKENS, gtk_template, xdg
from .engines import GTK3_MODULE, GTK4_MODULE, INSTALLED
from .gtk_resources import SHARED, check_shared

# 每项含九色明暗共 18 个目录。缓存只存引擎资源，不保存桌面恢复记录。
MAX_VARIANTS = 4
_ENTRY = re.compile(r"[0-9a-f]{64}-[0-9a-f]{64}")


def _resource_digest(directory, entry, root, name):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(entry.name, flags, dir_fd=directory), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise RuntimeError(f"资源不是独立的普通文件，已保留 {root / name}")
        digest = hashlib.sha256()
        while chunk := stream.read(64 * 1024):
            digest.update(chunk)
        return digest.hexdigest()


def file_manifest(root, *, skip=None, source=False):
    """只在已打开的目录内向下读。集成目录和缓存都要逐文件核对内容。"""
    result = {}

    def visit(folder, prefix, parent=None):
        directory = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    name = prefix + entry.name
                    if entry.is_dir(follow_symlinks=False):
                        visit(entry.name, name + "/", directory)
                        continue
                    if source and name == skip and entry.is_symlink():
                        continue
                    if entry.is_symlink():
                        raise RuntimeError(f"目录中出现符号链接，已保留 {root / name}")
                    if not entry.is_file(follow_symlinks=False):
                        raise RuntimeError(f"目录中出现特殊文件，已保留 {root / name}")
                    if name == skip:
                        continue
                    if source:
                        # 原地写后恢复 mtime 仍改变 ctime，替换文件也会改变 inode。
                        info = entry.stat(follow_symlinks=False)
                        result[name] = (info.st_dev, info.st_ino, info.st_size,
                                        info.st_mtime_ns, info.st_ctime_ns)
                    else:
                        result[name] = _resource_digest(directory, entry, root, name)
        finally:
            os.close(directory)

    visit(root, "")
    return result


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def source_key(bundle, profile):
    # 同名重建、保留时间戳的替换和不同绘制模板都必须失效。
    if (bundle / "themes").is_symlink():
        raise RuntimeError("主题模板目录是符号链接，已停止操作")
    templates = {}
    for accent in ACCENTS:
        for dark in (False, True):
            source = gtk_template(bundle, accent, dark, profile["style"])
            shared = check_shared(source)
            templates[source.name] = file_manifest(source, skip="shared" if shared else None, source=True)
    if (bundle / SHARED).exists():
        templates[str(bundle.resolve() / SHARED)] = file_manifest(bundle / SHARED, source=True)
    # navigation.ini 和叠加样式也由 Python 生成，原生事件模块会按同版格式读取。
    sources = ("core.py", "gtk_state.py", "gtk_adapter.py", "gtk_resources.py", "custom_gtk.py",
               "gtk_navigation_css.py", "gtk_settings_css.py", "navigation.py", "navigation_runtime.py",
               "navigation_states.py", "rules.py", "visual.py", "capabilities.py", "catalog.py")
    renderer = {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                for name in sources}
    modules = {folder: file_manifest(bundle / folder, source=True)
               for folder in (Path(GTK3_MODULE).parts[0], Path(GTK4_MODULE).parts[0])
               if (bundle / folder).exists()}
    if "qt" in INSTALLED:
        modules["qt"] = file_manifest(bundle / "qt", source=True)
    return _digest([profile, TOKENS, templates, renderer, modules])


def stamp(key, files):
    # 目录名同时绑定生成输入和已部署的完整文件清单。
    return key + "-" + _digest([key, files])


def cache_root():
    base = xdg("XDG_CACHE_HOME", ".cache") / "themebridge"
    # 便携配置可共用 XDG 根。不能把锁或可丢弃的文件放进当前部署目录。
    runtime = xdg("XDG_DATA_HOME", ".local/share") / "themebridge"
    if base.is_symlink() or base.resolve().is_relative_to(runtime.resolve()):
        raise OSError("缓存目录与当前资源冲突")
    return base


def _directory():
    cache = cache_root() / "variants"
    if cache.is_symlink():
        raise OSError("缓存路径是符号链接")
    return cache


def _entries(cache):
    return [path for path in cache.iterdir()
            if _ENTRY.fullmatch(path.name) and stat.S_ISDIR(path.lstat().st_mode)]


def take(key, stage):
    """先移到私有暂存目录再校验。跨文件系统时由 move 复制，异常时重新生成。"""
    try:
        for path in _entries(_directory()):
            if not path.name.startswith(key + "-"):
                continue
            with tempfile.TemporaryDirectory(dir=stage.parent) as tmp:
                themes = Path(tmp) / "themes"
                shutil.move(path, themes)
                files = file_manifest(Path(tmp))
                if path.name == stamp(key, files):
                    themes.rename(stage / "themes")
                    return files, path.name
    except (OSError, RuntimeError):
        pass
    return None


def put(previous, name):
    """部署成功后接收旧目录。移动失败时沿用原来的备份清理流程。"""
    if not isinstance(name, str) or not _ENTRY.fullmatch(name):
        return
    try:
        cache = _directory()
        cache.mkdir(mode=0o700, exist_ok=True)
        # 跨文件系统复制时也只发布完整的目录。
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            themes = Path(tmp) / "themes"
            shutil.move(previous / "themes", themes)
            themes.rename(cache / name)
        entries = sorted(_entries(cache), key=lambda path: path.lstat().st_ctime_ns, reverse=True)
        for path in entries[MAX_VARIANTS:]:
            shutil.rmtree(path)
    except OSError:
        pass
