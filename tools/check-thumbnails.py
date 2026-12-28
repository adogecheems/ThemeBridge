#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check native previews with only the GTK 4 overlay available."""
from itertools import product
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
from zlib import crc32

import cairo
import gi

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")


def check_card(surface, profile, palette, fill, dark):
    """实测工具栏、搜索框和卡片选中行的底色。"""
    accent = bytes.fromhex(fill[1:])
    pixels = surface.get_data().cast("I")
    width, height = surface.get_width(), surface.get_height()

    def color(name):
        return bytes.fromhex(palette[name][1:])

    def mix(base, foreground, percent):
        return [round(a + (b - a) * percent / 100) for a, b in zip(base, foreground)]

    def check_pixel(x, y, role, expected, tolerance=2):
        rgb = pixels[y * surface.get_stride() // 4 + x]
        actual = [(rgb >> shift) & 255 for shift in (16, 8, 0)]
        # Allow for rounding in premultiplied alpha and Cairo compositing.
        assert max(abs(a - b) for a, b in zip(actual, expected)) <= tolerance, (
            profile["style"], role, fill, actual, expected)

    bar = {"standard": 0, "soft": 4, "enhanced": 14}[profile["style"]]
    toolbar = mix(color("window"), accent, bar)
    check_pixel(0, 0, "surface", toolbar)
    # 卡片旁的留白显示窗口底色，工具栏不可在它的基础上再叠一层。
    tint = {"standard": 0, "soft": 2, "enhanced": 6}[profile["style"]]
    check_pixel(0, height * 3 // 4, "window", mix(color("window"), accent, tint), tolerance=1)
    # 在搜索框中间的空白处取样，避开放大镜和圆角。
    search = mix(toolbar, (255, 255, 255), 10) if dark else mix(toolbar, (0, 0, 6), 8)
    check_pixel(width // 2, height // 5, "search", search)
    # 2× 缩略图中取加号右侧的底色，验证原生 libadwaita 的动态强调色。
    center_y = 18 + 34  # 主工具栏保持原生控件高度。
    check_pixel(width - 30, center_y, "primary", accent)
    # The unlabelled end of the selected row, clear of its rounded edges.
    card = (51, 51, 55) if dark else color("base")
    tint = {"standard": 0, "soft": 1, "enhanced": 5 if dark else 4}[profile["style"]]
    card = mix(card, accent, tint)
    selected = mix(card, accent, profile["mix"]["selected"])
    check_pixel(width * 4 // 5, height * 3 // 4, "selected", selected)


def check_native_copy(root):
    """个人主题可以覆盖原生控件，卸载后不留下颜色或尺寸。"""
    from themebridge.core import CATALOG, ROOT, prepare_theme
    from themebridge.packages import read_theme, register
    from themebridge.samples import thumbnail

    data = read_theme(ROOT / "builtins/adwaita.tbtheme")
    data["defaults"]["palette"]["light"]["button"] = "#bddceb"
    data["defaults"]["palette"]["dark"]["button"] = "#41526b"
    data["variants"]["standard"]["metrics"] = dict(controlHeight=38, radius=11)
    data["variants"]["standard"]["mix"]["selected"] = 40
    style = register(CATALOG, {**data, "id": "adjusted", "name": "自定义按钮"})
    for dark, scheme in ((False, "light"), (True, "dark")):
        paths = [prepare_theme(root, root, "blue", dark, key, overlay_only=True)
                 for key in (style, "standard")]
        thumbnail.main(root, "Adwaita Sans 11", dark, paths)
        custom, standard = [cairo.ImageSurface.create_from_png(str(root / f"{path.name}-small.png"))
                            for path in paths]
        fill = int(data["defaults"]["palette"][scheme]["button"][1:], 16)
        for image, expected in ((custom, True), (standard, False)):
            offset = image.get_height() // 5 * image.get_stride() // 4 + image.get_width() // 2
            assert (image.get_data().cast("I")[offset] & 0xffffff == fill) == expected, (scheme, expected)
        # 工具栏内的搜索框保持紧凑，只有普通列表行增加 4 逻辑像素。
        assert custom.get_height() == standard.get_height() + 4 * 2, (scheme, custom.get_height(), standard.get_height())


def check_contrast(root, variants):
    """高对比度下搜索框和星标都应恢复原生间距。"""
    from themebridge.samples import thumbnail
    from themebridge.core import theme_name

    thumbnail.Adw.init()
    settings = thumbnail.Gtk.Settings.get_default()
    if not settings.find_property("gtk-interface-contrast"):
        return
    settings.set_property("gtk-interface-contrast", thumbnail.Gtk.InterfaceContrast.MORE)
    try:
        for dark in (False, True):
            themes = [root / "themes" / theme_name("blue", dark, key) for key in variants]
            thumbnail.main(root, settings.get_property("gtk-font-name"), dark, themes)
            images = [(root / f"{path.name}-small.png").read_bytes() for path in themes]
            assert len(set(images)) == 1, ("高对比度下仍残留变体样式", dark)
    finally:
        settings.reset_property("gtk-interface-contrast")


def check(root):
    from gi.repository import GLib
    from themebridge import thumbnails
    from themebridge.core import ACCENTS, BUNDLE, CATALOG, ROOT, STYLES, theme_name
    from themebridge.packages import read_theme, register

    from themebridge.custom_gtk import OVERLAY_TEMPLATES
    from themebridge.gtk_resources import relocate
    # 只提供 libadwaita 叠加样式，排除普通 GTK 4 主题和 GTK 3 的影响。
    for name in CATALOG.themes:
        rel = Path("themes") / name / "gtk-4.0"
        (root / rel).mkdir(parents=True)
        for sheet in ("accent-widgets.css", "tokens.css", *OVERLAY_TEMPLATES):
            # 与个人主题缩略图一样，在移动样式前解析包内的共享引用。
            css = relocate((BUNDLE / rel / sheet).read_text(), BUNDLE / rel.parent)
            (root / rel / sheet).write_text(css)

    register(CATALOG, read_theme(ROOT / "examples/harbor.tbtheme"))
    adwaita = read_theme(ROOT / "builtins/adwaita.tbtheme")
    register(CATALOG, {**adwaita, "id": "copy", "name": "Adwaita 副本"})
    # 将无样式的原生参考放在同一批次末尾，验证各变体卸载后没有残留。
    reference = root / "native"
    (reference / "gtk-4.0").mkdir(parents=True)
    for name in ("tokens.css", "accent-widgets.css"):
        (reference / "gtk-4.0" / name).write_text("/* 原生 */")
    prepare = thumbnails.prepare_theme

    def with_reference(bundle, target, accent, dark, style, **kwargs):
        if style == "reference":
            return reference
        return prepare(bundle, target, accent, dark, style, **kwargs)

    with (patch.object(thumbnails, "BUNDLE", root),
          patch.object(thumbnails, "STYLES", (*STYLES, "reference")),
          patch.object(thumbnails, "prepare_theme", with_reference)):
        cards = thumbnails.Thumbnails(lambda: None)
        variants = {}
        try:
            for accent, dark in product(ACCENTS, (False, True)):
                for name in ("native.png", "native-small.png"):
                    (cards.root / name).unlink(missing_ok=True)
                cards.request(accent, dark, CATALOG.default)
                while cards.source:
                    GLib.MainContext.default().iteration(True)
                assert set(cards.images) == set(thumbnails.STYLES), (accent, dark, cards.images.keys())
                standard = theme_name(accent, dark, "standard")
                for suffix in (".png", "-small.png"):
                    assert (cards.root / (standard + suffix)).read_bytes() == (
                        cards.root / ("native" + suffix)).read_bytes(), (standard, "标准偏离原生外观", suffix)
                for key in adwaita["variants"]:
                    builtin = theme_name(accent, dark, key)
                    copy = theme_name(accent, dark, f"user-copy-{key}")
                    for suffix in (".png", "-small.png"):
                        assert (cards.root / (builtin + suffix)).read_bytes() == (
                            cards.root / (copy + suffix)).read_bytes(), (builtin, "内置主题和副本预览不一致")
                for style in STYLES:
                    theme = theme_name(accent, dark, style)
                    palette = CATALOG.profiles[style]["palette"]["dark" if dark else "light"]
                    fill = palette.get("accent", ACCENTS[accent]["fill"])
                    pixel = int("ff" + fill[1:], 16).to_bytes(4, sys.byteorder)
                    for suffix in (".png", "-small.png"):
                        surface = cairo.ImageSurface.create_from_png(str(cards.root / (theme + suffix)))
                        data = bytes(surface.get_data())
                        # Background at the top left of the unclipped widget.
                        rgb = int.from_bytes(data[:4], sys.byteorder) & 0xffffff
                        assert ((rgb >> 16) < 128) == dark, (theme, suffix, hex(rgb))
                        if suffix == ".png":
                            # 开关始终使用原始强调色。
                            assert data.count(pixel) > 100, (theme, fill)
                        elif "accent" not in palette:
                            if style in adwaita["variants"]:
                                check_card(surface, CATALOG.profiles[style], palette, fill, dark)
                            seen = variants.setdefault((style, dark), set())
                            assert crc32(data) not in seen, (theme, "变体预览未随强调色变化")
                            seen.add(crc32(data))
                print(f"{accent} {'深色' if dark else '浅色'} {len(STYLES)} 个变体及原生对照通过")
        finally:
            cards.close()
        assert not cards.root.exists()
    check_native_copy(root)
    check_contrast(root, adwaita["variants"])


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(XDG_CONFIG_HOME=tmp + "/config", XDG_DATA_HOME=tmp + "/data",
                          XDG_CACHE_HOME=tmp + "/cache", GSETTINGS_BACKEND="memory",
                          GTK_A11Y="none", GSK_RENDERER="cairo")
        os.environ.pop("GTK_THEME", None)
        check(Path(tmp))
