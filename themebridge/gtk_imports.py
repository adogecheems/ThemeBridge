# SPDX-License-Identifier: GPL-3.0-or-later
"""桌面集成期间，在原位置暂停独立 GTK 引擎的强调色导入。"""
import hashlib
import os
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


_QUOTED = r"""(?:"[^"\\\r\n]*"|'[^'\\\r\n]*')"""
_IMPORT = re.compile(
    rf"""@import\s+(?:url\(\s*(?P<url>{_QUOTED}|[^\s'"()\\;]+)\s*\)|(?P<path>{_QUOTED}))\s*;""",
    re.IGNORECASE | re.ASCII,
)
# 跳过注释、字符串和嵌套规则，不改写其中的示例或条件样式。
_TOKEN = re.compile(
    r'''/\*.*?(?:\*/|\Z)|"(?:\\.|[^"\\])*(?:"|\Z)|'(?:\\.|[^'\\])*(?:'|\Z)|[{}]|'''
    + _IMPORT.pattern, _IMPORT.flags | re.DOTALL,
)
_PAUSED = re.compile(r"/\* ThemeBridge (paused|paused-profile) [0-9a-f]{12} (.*) \*/", re.DOTALL)


def _paused(rule, kind="paused"):
    # 用户改动过的注释保持原样，恢复时不将它重新激活。
    digest = hashlib.sha256(rule.encode()).hexdigest()[:12]
    return f"/* ThemeBridge {kind} {digest} {rule} */"


def _profile(address, css):
    """仅识别主题目录中的变体入口。普通文件名、远程 URI 和嵌套规则不参与。"""
    if address.startswith("file:"):
        try:
            uri = urlsplit(address)
        except ValueError:
            return None
        if uri.netloc or uri.query or uri.fragment or not uri.path.startswith("/"):
            return None
        address = unquote(uri.path)
    elif "://" in address:
        return None
    path = Path(os.path.normpath(css.parent / address))
    theme = path.parent.parent
    if (path.name == "accent-widgets.css" and path.parent.name == "gtk-4.0"
            and theme.parent.name == "themes" and re.fullmatch("ThemeBridge-[a-z0-9-]+", theme.name)):
        return theme
    return None


def update_standalone_imports(text, css, data, *, restore, block="", profile_roots=(), public=()):
    """只暂停已知引擎、程序目录和受管公开名称的顶层导入。"""
    roots = {data / "themes", Path.home() / ".local/share/themes", Path.home() / ".themes"}
    engines = ("adw-gtk3", "adw-gtk3-dark", "themebridge-gtk", "themebridge-gtk-dark")
    paths = {root / name / "gtk-4.0/accent-widgets.css" for root in roots for name in engines}
    uris = {p.as_uri() for p in paths}
    paths |= {Path(os.path.relpath(p, css.parent)) for p in paths}
    depth = 0
    start = text.index(block) if block else -1
    found = False

    def replace(token):
        nonlocal depth, found
        if block and start <= token.start() < start + len(block):
            if token.start() == start and not depth:
                found = True
            return token.group()
        value = token.group()
        if value == "{":
            depth += 1
        elif value == "}":
            depth = max(0, depth - 1)
        if depth:
            return value
        paused = _PAUSED.fullmatch(value)
        if paused and not block and not restore and _paused(paused[2], paused[1]) == value:
            raise RuntimeError(f"存在未登记的暂停导入，已保留 {css}")
        if restore:
            if not paused or _paused(paused[2], paused[1]) != value:
                return value
            token = _IMPORT.fullmatch(paused[2])
            if not token:
                return value
        address = token["url"] or token["path"]
        if not address or "*/" in token.group():
            return value
        if address[0] in "\"'":
            address = address[1:-1]
        if address in uris or Path(address) in paths:
            if not restore:
                return _paused(value)
            return token.group() if paused[1] == "paused" else value
        theme = _profile(address, css)
        if not theme:
            return value
        if restore:
            # 安装路径可能已经变化。只恢复原文、标记和路径结构仍相符的导入。
            return token.group() if paused[1] == "paused-profile" else value
        if theme.parent in profile_roots or theme in public:
            return _paused(value, "paused-profile")
        return value

    updated = _TOKEN.sub(replace, text)
    if block and not found:
        raise RuntimeError(f"主题导入规则已移入注释或条件样式，已保留 {css}")
    return updated
