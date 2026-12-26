# SPDX-License-Identifier: GPL-3.0-or-later
"""Portable, data-only ThemeBridge themes. Import never touches the desktop."""
from copy import deepcopy
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

LIMIT = 64 * 1024
ROLES = ("window", "base", "view", "text", "muted", "button", "border")


def keys(data, names, section):
    if not isinstance(data, dict) or set(data) != set(names):
        raise ValueError(f"{section} 字段应为 {', '.join(names)}")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"主题定义包含重复字段 {key}")
        result[key] = value
    return result


def identifier(value):
    if not isinstance(value, str) or len(value) > 32 or not re.fullmatch("[a-z][a-z0-9]*(-[a-z0-9]+)*", value):
        raise ValueError("标识应以小写字母开头，最多 32 位，只能包含小写字母、数字和分隔用的连字符")
    return value


def label(value, limit=40):
    if (not isinstance(value, str) or not value or value != value.strip()
            or len(value) > limit or not value.isprintable()):
        raise ValueError(f"名称或说明应为 1 到 {limit} 个可显示字符，首尾不能有空格")
    return value


def read_theme(path):
    # A file chooser or an XDG directory may also contain FIFOs and devices.
    with open(path, "rb", opener=lambda p, flags: os.open(p, flags | os.O_NONBLOCK | os.O_NOFOLLOW)) as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise ValueError("请选择普通的 .tbtheme 文件")
        raw = f.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("主题配置不能超过 64 KiB")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("无法解析主题，请检查文件是否为有效的 UTF-8 JSON") from exc
    keys(data, ("format", "version", "id", "name", "palette", "variants"), "主题配置")
    if data["format"] != "ThemeBridge" or type(data["version"]) is not int or data["version"] != 1:
        raise ValueError("只支持 ThemeBridge 版本 1 的主题配置")
    identifier(data["id"])
    label(data["name"])
    palette = data["palette"]
    keys(palette, ("light", "dark"), "palette")
    fixed = isinstance(palette["light"], dict) and "accent" in palette["light"]
    for mode, colors in palette.items():
        keys(colors, (*ROLES, "accent", "ink") if fixed else ROLES, f"palette.{mode}")
        for role, color in colors.items():
            if not isinstance(color, str) or not re.fullmatch("#[0-9a-fA-F]{6}", color):
                raise ValueError(f"palette.{mode}.{role} 应为 #RRGGBB")
    variants = data["variants"]
    if not isinstance(variants, dict) or not 1 <= len(variants) <= 12:
        raise ValueError("每个主题应包含 1 到 12 个变体")
    return data


def register(catalog, data, *, builtin=False):
    # The source directory determines identity. A file cannot request built-in privileges.
    theme_id = identifier(data["id"])
    prefix = f"user-{theme_id}-"
    if builtin:
        prefix = "" if theme_id == "adwaita" else f"{theme_id}-"
    family = data["name"]
    styles = {}
    allowed = {"name", "description", "metrics", "mix", "drawingStyle"}
    for key, item in data["variants"].items():
        if not isinstance(item, dict) or "name" not in item or set(item) - allowed:
            raise ValueError("每个变体应包含 name，另可填写 description、metrics、mix 和 drawingStyle")
        title = label(item["name"])
        style = prefix + identifier(key)
        if builtin and (style == "user" or style.startswith("user-")):
            raise ValueError("内置风格不能使用个人主题的 user- 前缀")
        styles[style] = dict(family=family, variant=title, name=f"{family} {title}",
                             description=label(item.get("description", title), 240),
                             metrics=item.get("metrics", {}), mix=item.get("mix", {}))
        if "drawingStyle" in item:
            try:
                styles[style]["drawingStyle"] = identifier(item["drawingStyle"])
            except ValueError as error:
                raise ValueError(f"variants.{key}.drawingStyle {error}") from error
    catalog.add_styles(family, styles, data["palette"])
    return next(iter(styles))


def register_file(catalog, path, *, builtin=False):
    data = read_theme(path)
    if path.stem != data["id"]:
        raise ValueError("文件名与主题标识不符")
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
