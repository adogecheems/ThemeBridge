# SPDX-License-Identifier: GPL-3.0-or-later
"""Portable, data-only ThemeBridge themes. Import never touches the desktop."""
from copy import deepcopy
import fcntl
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

from .definition import resolve_theme, validate_header
from .rules import parse_json

LIMIT = 64 * 1024


def read_theme(path):
    # A file chooser or an XDG directory may also contain FIFOs and devices.
    with open(path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NONBLOCK | os.O_NOFOLLOW)) as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError("请选择普通的 .tbtheme 文件")
        raw = f.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("主题配置不能超过 64 KiB")
    try:
        data = parse_json(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("无法解析主题，请检查文件是否为有效的 UTF-8 JSON") from exc
    validate_header(data)
    return data


def register(catalog, data, *, builtin=False):
    # 只有加载内置目录时才允许使用内置标识。主题文件不能申请内置权限。
    resolved = resolve_theme(data, catalog.tokens, explicit_controls=True)
    theme_id = data["id"]
    prefix = f"user-{theme_id}-"
    if builtin:
        prefix = "" if theme_id == "adwaita" else f"{theme_id}-"
    return catalog.add_styles(theme_id, data["name"], resolved, prefix, builtin=builtin)


def register_file(catalog, path, *, builtin=False):
    data = read_theme(path)
    if path.stem != data["id"]:
        raise ValueError("文件名与主题标识 id 不符")
    return register(catalog, data, builtin=builtin)


def load_themes(builtins, folder):
    catalog = deepcopy(builtins)
    for path in sorted(folder.glob("*.tbtheme")):
        try:
            register_file(catalog, path)
        except (OSError, ValueError) as exc:
            # A damaged user file must not disable other themes or restore.
            print(f"ThemeBridge 已跳过 {path.name}，{exc}", file=sys.stderr)
    return catalog


def save_theme(builtins, folder, source):
    source = Path(source)
    if source.suffix.lower() != ".tbtheme":
        raise ValueError("请选择 ThemeBridge 的 .tbtheme 文件")
    data = read_theme(source)
    first = register(deepcopy(builtins), data)
    target = folder / (data["id"] + ".tbtheme")
    folder.mkdir(parents=True, exist_ok=True)
    # Serialize name checks as well as ID checks across the manager and CLI.
    directory = os.open(folder, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        catalog = load_themes(builtins, folder)
        if target.is_symlink():
            raise ValueError(f"主题配置路径已被占用，已保留 {target}")
        if target.exists():
            if read_theme(target) != data:
                raise ValueError(f"主题标识 “{data['id']}” 已存在，请更换标识后再导入")
            if first not in catalog.families.get(data["name"], {}):
                raise ValueError("已保存的主题配置有冲突，请检查主题目录")
            first = next(iter(catalog.families[data["name"]]))
        else:
            register(catalog, data)
            # Publish only a complete, validated file. Never replace an existing entry.
            with tempfile.NamedTemporaryFile(dir=folder, mode="w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
                f.flush()
                os.link(f.name, target)
        return catalog, first
    finally:
        os.close(directory)
