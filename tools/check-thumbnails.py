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


def check_card(surface, profile, palette, fill):
    """实测工具栏与卡片选中行。两种底色在深色模式下尤其容易混淆。"""
    accent = bytes.fromhex(fill[1:])
    pixels = surface.get_data().cast("I")
    width, height = surface.get_width(), surface.get_height()

    def check_pixel(x, y, background, role):
        base = bytes.fromhex(palette[background][1:])
        ratio = profile["mix"][role] / 100
        expected = [round(a + (b - a) * ratio) for a, b in zip(base, accent)]
        rgb = pixels[y * surface.get_stride() // 4 + x]
        actual = [(rgb >> shift) & 255 for shift in (16, 8, 0)]
        # Allow for rounding in premultiplied alpha and Cairo compositing.
        assert max(abs(a - b) for a, b in zip(actual, expected)) <= 2, (
            profile["style"], role, fill, actual, expected)

    check_pixel(0, 0, "window", "surface")
    # The unlabelled end of the selected row, clear of its rounded edges.
    check_pixel(width * 4 // 5, height * 3 // 4, "base", "selected")


def check(root):
    from gi.repository import GLib
    from themebridge import thumbnails
    from themebridge.core import ACCENTS, BUNDLE, CATALOG, ROOT, STYLES, theme_name
    from themebridge.packages import read_theme, register

    # A libadwaita app uses its native base style. Only supply the two
    # stylesheets imported by ThemeBridge, without GTK 3 or a full GTK 4 theme.
    for name in CATALOG.themes:
        rel = Path("themes") / name / "gtk-4.0"
        (root / rel).mkdir(parents=True)
        for sheet in ("accent-widgets.css", "tokens.css"):
            (root / rel / sheet).symlink_to(BUNDLE / rel / sheet)

    register(CATALOG, read_theme(ROOT / "examples/harbor.tbtheme"))
    adwaita = read_theme(ROOT / "builtins/adwaita.tbtheme")
    register(CATALOG, {**adwaita, "id": "copy", "name": "Adwaita 副本"})
    with patch.object(thumbnails, "BUNDLE", root):
        cards = thumbnails.Thumbnails(lambda: None)
        variants = {}
        try:
            for accent, dark in product(ACCENTS, (False, True)):
                cards.request(accent, dark, CATALOG.default)
                while cards.source:
                    GLib.MainContext.default().iteration(True)
                assert set(cards.images) == set(STYLES), (accent, dark, cards.images.keys())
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
                            # The switch uses the raw accent. Suggested buttons
                            # adjust its lightness to keep the icon legible.
                            assert data.count(pixel) > 100, (theme, fill)
                        elif "accent" not in palette:
                            if style in adwaita["variants"]:
                                check_card(surface, CATALOG.profiles[style], palette, fill)
                            seen = variants.setdefault((style, dark), set())
                            assert crc32(data) not in seen, (theme, "变体预览未随强调色变化")
                            seen.add(crc32(data))
                print(f"{accent} {'深色' if dark else '浅色'} {len(cards.images)} 个变体通过")
        finally:
            cards.close()
        assert not cards.root.exists()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(XDG_CONFIG_HOME=tmp + "/config", XDG_DATA_HOME=tmp + "/data",
                          XDG_CACHE_HOME=tmp + "/cache", GSETTINGS_BACKEND="memory",
                          GTK_A11Y="none", GSK_RENDERER="cairo")
        os.environ.pop("GTK_THEME", None)
        check(Path(tmp))
