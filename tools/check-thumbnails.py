#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check every built-in preview with only the GTK 4 overlay available."""
from itertools import product
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import cairo
import gi

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")


def check(root):
    from gi.repository import GLib
    from themebridge import thumbnails
    from themebridge.core import ACCENTS, BUNDLE, CATALOG, STYLES, theme_name

    # A libadwaita app uses its native base style. Only supply the two
    # stylesheets imported by ThemeBridge, without GTK 3 or a full GTK 4 theme.
    for name in CATALOG.themes:
        rel = Path("themes") / name / "gtk-4.0"
        (root / rel).mkdir(parents=True)
        for sheet in ("accent-widgets.css", "tokens.css"):
            (root / rel / sheet).symlink_to(BUNDLE / rel / sheet)

    with patch.object(thumbnails, "BUNDLE", root):
        cards = thumbnails.Thumbnails(lambda: None)
        try:
            for accent, dark in product(ACCENTS, (False, True)):
                cards.request(accent, dark, CATALOG.default)
                while cards.source:
                    GLib.MainContext.default().iteration(True)
                assert set(cards.images) == set(STYLES), (accent, dark, cards.images.keys())
                pixel = int("ff" + ACCENTS[accent]["fill"][1:], 16).to_bytes(4, sys.byteorder)
                for style in STYLES:
                    theme = theme_name(accent, dark, style)
                    for suffix in (".png", "-small.png"):
                        surface = cairo.ImageSurface.create_from_png(str(cards.root / (theme + suffix)))
                        data = bytes(surface.get_data())
                        # Background at the top left of the unclipped widget.
                        rgb = int.from_bytes(data[:4], sys.byteorder) & 0xffffff
                        assert ((rgb >> 16) < 128) == dark, (theme, suffix, hex(rgb))
                        if suffix == ".png":
                            assert data.count(pixel) > 100, theme
                print(f"{accent} {'深色' if dark else '浅色'} · {len(cards.images)} 个变体通过")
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
