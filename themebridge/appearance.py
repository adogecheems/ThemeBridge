# SPDX-License-Identifier: GPL-3.0-or-later
"""主题库卡片与控件缩略图。"""
from functools import cache
from math import pi
from gi.repository import Adw, Gtk

from .core import ACCENTS, CATALOG
from .engines import INSTALLED
from .visual import surface_weight, window_tint


CARD_SCALE = .78


@cache
def card_radius(style):
    return CATALOG.resolve(style)["metrics"]["cardRadius"]


def fixed_accent(style, dark):
    return CATALOG.profiles[style]["palette"]["dark" if dark else "light"].get("accent")


def rgb(hexcode):
    return tuple(int(hexcode[i:i + 2], 16) / 255 for i in (1, 3, 5))


def mix(a, b, fraction):
    return tuple(x + fraction * (y - x) for x, y in zip(a, b))


def picture(icon, size=16):
    return Gtk.Image(icon_name=icon, pixel_size=size)


class Sample(Gtk.Overlay):
    def __init__(self, *, compact=False):
        super().__init__(overflow=Gtk.Overflow.HIDDEN, can_target=False)
        self.compact = compact
        self.add_css_class("tb-scene")
        self.set_size_request(138 if compact else 222, 124 if compact else 164)
        self.shot = Gtk.Picture(can_shrink=True, overflow=Gtk.Overflow.HIDDEN)
        self.add_overlay(self.shot)
        self.connect("get-child-position", self.position)
        self.spinner = Adw.Spinner(width_request=24, height_request=24, halign=Gtk.Align.CENTER,
                                   valign=Gtk.Align.CENTER)
        self.add_overlay(self.spinner)
        if "gtk" in INSTALLED:
            self.missing = picture("image-missing-symbolic", 24)
        else:
            self.missing = Gtk.DrawingArea()
            self.missing.set_draw_func(self.draw_palette)
        self.missing.set_visible(False)
        self.add_overlay(self.missing)

    def draw_palette(self, area, cr, width, height):
        # 精简包只展示主题声明的色板。实际控件可从预览页打开。
        colors = self.palette
        radius = min(width / 12, height / 7, 25)
        cr.translate(width / 2, height / 2)
        for i, color in enumerate(colors):
            cr.arc((i - 2) * radius * 2.12, 0, radius, 0, 2 * pi)
            cr.set_source_rgb(*color)
            cr.fill_preserve()
            cr.set_source_rgba(0, 0, 0, .16)
            cr.set_line_width(1)
            cr.stroke()

    def position(self, overlay, child, rect):
        if child != self.shot:
            return False
        texture = child.get_paintable()
        if texture is None:
            return False
        w, h = texture.get_width(), texture.get_height()
        width, height = self.get_width(), self.get_height()
        # Keep logical button sizes comparable, even when one variant is taller.
        inset = .86 if self.compact else .84
        # The renderer produces two pixels per logical pixel.
        factor = min(CARD_SCALE / 2, width * inset / w, height * inset / h)
        rect.width, rect.height = round(w * factor), round(h * factor)
        rect.x = (width - rect.width) // 2
        rect.y = (height - rect.height) // 2
        return True

    def update(self, style, accent, dark, texture, pending):
        if "gtk" not in INSTALLED:
            profile = CATALOG.profiles[style]
            palette = profile["palette"]["dark" if dark else "light"]
            tone = rgb(palette.get("accent", ACCENTS[accent]["fill"]))
            surface = profile["mix"]["surface"]
            self.palette = (mix(rgb(palette["window"]), tone, window_tint(surface) / 100),
                            mix(rgb(palette["view"]), tone, surface_weight(surface, "browse", dark) / 100),
                            mix(rgb(palette["base"]), tone, profile["mix"]["selected"] / 100),
                            tone, rgb(palette["text"]))
            self.missing.queue_draw()
        self.shot.set_css_classes(["tb-preview-" + style])
        self.shot.set_paintable(texture)
        self.shot.set_visible(texture is not None)
        self.spinner.set_visible(pending)
        self.missing.set_visible(texture is None and not pending)
