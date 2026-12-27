# SPDX-License-Identifier: GPL-3.0-or-later
"""桌面集成期间，在原位置暂停独立 GTK 引擎的强调色导入。"""
import hashlib
import os
from pathlib import Path
import re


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
_PAUSED = re.compile(r"/\* ThemeBridge paused [0-9a-f]{12} (.*) \*/", re.DOTALL)


def _paused(rule):
    # 用户改动过的注释保持原样，恢复时不将它重新激活。
    digest = hashlib.sha256(rule.encode()).hexdigest()[:12]
    return f"/* ThemeBridge paused {digest} {rule} */"


def update_standalone_imports(text, css, data, *, restore):
    """只认用户主题目录下的已知入口，保留其他目录的同名文件。"""
    roots = {data / "themes", Path.home() / ".local/share/themes", Path.home() / ".themes"}
    engines = ("adw-gtk3", "adw-gtk3-dark", "themebridge-gtk", "themebridge-gtk-dark")
    paths = {root / name / "gtk-4.0/accent-widgets.css" for root in roots for name in engines}
    uris = {p.as_uri() for p in paths}
    paths |= {Path(os.path.relpath(p, css.parent)) for p in paths}
    depth = 0

    def replace(token):
        nonlocal depth
        value = token.group()
        if value == "{":
            depth += 1
        elif value == "}":
            depth = max(0, depth - 1)
        if depth:
            return value
        if restore:
            paused = _PAUSED.fullmatch(value)
            if not paused or _paused(paused[1]) != value:
                return value
            token = _IMPORT.fullmatch(paused[1])
            if not token:
                return value
        address = token["url"] or token["path"]
        if not address or "*/" in token.group():
            return value
        if address[0] in "\"'":
            address = address[1:-1]
        if address not in uris and Path(address) not in paths:
            return value
        return token.group() if restore else _paused(value)

    return _TOKEN.sub(replace, text)
