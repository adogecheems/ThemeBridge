# SPDX-License-Identifier: GPL-3.0-or-later
"""内置主题经包内相对链接引用共享样式，个人入口指向实际安装位置。"""
from hashlib import sha256
from pathlib import Path
import re

from .engines import OVERLAY_TEMPLATES

SHARED = "gtk-shared"
LINK = Path("../..") / SHARED
REFERENCE = re.compile(r'@import url\("\.\./shared/([0-9a-f]{64}\.css)"\);')
NATIVE = "/* ThemeBridge GTK 3 native */"


def shared_import(directory, text):
    data = text.encode()
    name = sha256(data).hexdigest() + ".css"
    path = directory / name
    if not path.exists():
        path.write_bytes(data)
    return f'@import url("../shared/{name}");\n'


def link_shared(theme):
    (theme / "shared").symlink_to(LINK, target_is_directory=True)


def check_shared(theme):
    link = theme / "shared"
    if link.is_symlink() and link.readlink() == LINK:
        return True
    if link.is_symlink() or link.exists() or (theme.parent.parent / SHARED).exists():
        raise RuntimeError(f"GTK 共享资源入口异常 {link}")
    return False


def relocate(text, source):
    """仅替换构建工具生成的引用。预览和部署目录可独立移动。"""
    def absolute(match):
        path = (source / "shared" / match[1]).resolve(strict=True)
        return f'@import url("{path.as_uri()}");'
    return REFERENCE.sub(absolute, text)


def resources(bundle, themes):
    """只读取注册表中声明的样式，额外文件不进入发行包。"""
    directory = bundle / SHARED
    if directory.is_symlink() or (directory / "assets").is_symlink():
        raise RuntimeError(f"GTK 共享资源目录异常 {directory}")
    files = set()
    for name in themes:
        theme = bundle / "themes" / name
        if not check_shared(theme):
            # 旧包仍保留完整样式表，不能把损坏的共享入口误作旧包。
            with (theme / "gtk-3.0/gtk.css").open() as stream:
                if REFERENCE.match(stream.readline(128)):
                    raise RuntimeError(f"GTK 共享资源入口缺失 {theme}")
            continue
        for folder, sheets in (("gtk-3.0", ("gtk.css", "gtk-dark.css")),
                               ("gtk-4.0", ("libadwaita.css", "libadwaita-tweaks.css", *OVERLAY_TEMPLATES))):
            for sheet in sheets:
                path = theme / folder / sheet
                refs = REFERENCE.findall(path.read_text())
                if not refs:
                    raise RuntimeError(f"GTK 共享样式引用缺失 {path}")
                files.update(refs)
    assets = set()
    for filename in sorted(files):
        path = bundle / SHARED / filename
        if path.is_symlink():
            raise RuntimeError(f"GTK 共享样式是符号链接 {path}")
        data = path.read_bytes()
        if sha256(data).hexdigest() != path.stem:
            raise RuntimeError(f"GTK 共享样式损坏 {path}")
        assets.update(re.findall(rb'url\("assets/([a-zA-Z0-9@_.-]+)"\)', data))
    for name in assets:
        path = directory / "assets" / name.decode()
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise RuntimeError(f"GTK 共享图片缺失或异常 {path}")
    return [f"{SHARED}/{filename}" for filename in sorted(files)]
