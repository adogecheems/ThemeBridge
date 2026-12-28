# SPDX-License-Identifier: GPL-3.0-or-later
"""Native snapshots for the library and the appearance page."""
from functools import cache
from math import pi
import cairo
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


def landscape(area, cr, width, height):
    """Draw an accent-tinted landscape at the current logical size."""
    color, dark = area.tone
    sky = cairo.LinearGradient(0, 0, 0, height)
    sky.add_color_stop_rgb(0, *mix(rgb("#171932" if dark else "#cbdcfb"), color, .26))
    sky.add_color_stop_rgb(.77, *mix(rgb("#41395e" if dark else "#fff2de"), color, .22))
    cr.set_source(sky)
    cr.paint()
    if dark:
        for x, y, size in ((.1, .22, 1.3), (.17, .15, .8), (.07, .38, .9),
                           (.25, .10, .85), (.80, .3, 1.2), (.93, .17, 1.1), (.70, .08, .9)):
            cr.set_source_rgba(1, 1, 1, .85)
            cr.arc(width*x, height*y, size, 0, 2*pi)
            cr.fill()
    # 窄窗里播放器占满横向空间，把日月放在上方留白处。
    compact = width < 460
    cx, cy = width*.87, height*(.115 if compact else .32)
    radius = 17 if dark else 24
    if compact:
        radius *= .65
    glow = cairo.RadialGradient(cx, cy, 8, cx, cy, 84)
    glow.add_color_stop_rgba(0, 1, .89, .63, .45)
    glow.add_color_stop_rgba(1, 1, .76, .7, 0)
    cr.set_source(glow)
    cr.paint()
    cr.arc(cx, cy, radius, 0, 2*pi)
    cr.set_source_rgb(*rgb("#fff9de" if dark else "#fff1cc"))
    cr.fill()
    cr.scale(width, height)
    for base, amount, start, curves in (
        ("#443f68" if dark else "#e8d6df", .41, .45,
         [( .14,.1,.33,.79,.54,.53), (.72,.29,.77,.67,1,.35)]),
        ("#282744" if dark else "#9ca8da", .42, .56,
         [(.14,.25,.30,.96,.57,.71), (.86,.45,.82,.50,1,.56)]),
        ("#201f3b" if dark else "#797ebd", .39, .66,
         [(.14,.70,.33,.54,.54,.80), (.74,1.02,.87,.67,1,.61)]),
        ("#121427" if dark else "#575b9d", .35, .76,
         [(.15,.73,.12,.97,.43,.94), (.78,.86,.86,1.03,1,.76)])):
        cr.move_to(0, start)
        for curve in curves:
            cr.curve_to(*curve)
        cr.line_to(1, 1)
        cr.line_to(0, 1)
        cr.close_path()
        cr.set_source_rgb(*mix(rgb(base), color, amount))
        cr.fill()


def geometric(cr, accent, dark):
    """Folded paper in the active palette for more angular themes."""
    a = rgb("#171936" if dark else "#4a5894")
    b = rgb("#3388a1" if dark else "#a9e1df")
    gradient = cairo.LinearGradient(0, 0, 300, 180)
    gradient.add_color_stop_rgb(0, *mix(b, accent, .14))
    gradient.add_color_stop_rgb(.7, *mix(a, accent, .23))
    gradient.add_color_stop_rgb(1, *mix(b, accent, .56))
    cr.set_source(gradient)
    cr.paint()
    for points, color, amount in (
        (((0, 12), (140, 180), (0, 180)), a, .65),
        (((0, 0), (225, 0), (103, 65)), b, .45),
        (((300, 0), (65, 180), (300, 180)), a, .72),
        (((300, 0), (250, 117), (300, 163)), b, .35),
        (((300, 52), (184, 180), (300, 180)), accent, .62),
        (((42, 180), (247, 125), (300, 180)), b, .51)):
        cr.move_to(*points[0])
        for point in points[1:]:
            cr.line_to(*point)
        cr.close_path()
        cr.set_source_rgba(*color, amount)
        cr.fill()


class Sample(Gtk.Overlay):
    """Only the full-size preview on the appearance page includes wallpaper."""

    def __init__(self, *, compact=False, large=False):
        super().__init__(overflow=Gtk.Overflow.HIDDEN, can_target=False)
        self.compact, self.large = compact, large
        self.add_css_class("tb-hero" if large else "tb-scene")
        if large:
            sky = Gtk.DrawingArea(content_height=238)
            sky.set_draw_func(self.backdrop)
            self.set_child(sky)
        else:
            # Let FlowBox wrap by available width, independent of the number of cards.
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

    def backdrop(self, area, cr, width, height):
        if self.angular:
            cr.scale(width / 300, height / 180)
            geometric(cr, *self.tone)
        else:
            landscape(self, cr, width, height)

    def position(self, overlay, child, rect):
        if child != self.shot:
            return False
        texture = child.get_paintable()
        if texture is None:
            return False
        w, h = texture.get_width(), texture.get_height()
        width, height = self.get_width(), self.get_height()
        # Keep logical button sizes comparable, even when one variant is taller.
        inset = .82 if self.large else .86 if self.compact else .84
        # The renderer produces two pixels per logical pixel.
        scale = 1 if self.large else CARD_SCALE
        factor = min(scale / 2, width * inset / w, height * inset / h)
        rect.width, rect.height = round(w * factor), round(h * factor)
        rect.x = (width - rect.width) // 2
        rect.y = (height - rect.height) // 2
        return True

    def update(self, style, accent, dark, texture, pending):
        if self.large:
            self.tone = rgb(fixed_accent(style, dark) or ACCENTS[accent]["fill"]), dark
            family = CATALOG.families[CATALOG.family_of(style)]
            self.angular = card_radius(next(iter(family))) <= 8
            self.get_child().queue_draw()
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
