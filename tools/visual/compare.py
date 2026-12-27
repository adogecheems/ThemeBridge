# SPDX-License-Identifier: GPL-3.0-or-later
"""按原始物理像素对照同一控件的两个不透明画布。"""
from functools import lru_cache
from io import BytesIO
import sys

import cairo


CONTROLS = ("button", "suggested", "slider", "switch")
STATES = ("normal", "hover", "pressed", "focus", "disabled")
FRAMES = [(control, state) for control in CONTROLS for state in STATES] + [("switch", "off")]


# GTK 的扩展控件仍使用相同画布，便于保留每个控件的独立差异图。
SHARED_FRAMES = [(control, state) for control in ("entry", "selected", "toggle")
                 for state in ("normal", "hover", "pressed")]
GTK_FRAMES = [(control, "normal") for control in (
    "header", "toolbar", "sidebar", "tabs", "menu", "columns", "scrollbar", "linked", "titlebuttons")]
GTK_FRAMES += [(control, state) for control in ("sidebar", "tabs", "minimize", "maximize", "close")
               for state in ("hover", "pressed")]


def frames(framework, drawing, *, normal_only=False):
    if drawing:
        return [("search", "normal")]
    result = FRAMES + SHARED_FRAMES
    if framework == "gtk3":
        result.extend(pair for pair in GTK_FRAMES if pair[0] not in ("minimize", "maximize", "close", "titlebuttons"))
    elif framework in ("adw", "libadwaita", "gtk4"):
        result.extend(GTK_FRAMES)
    if normal_only:
        return [pair for pair in result if pair[1] == "normal"]
    return result


def read_image(path, scale, canvas=(256, 72)):
    image = cairo.ImageSurface.create_from_png(str(path))
    size = image.get_width(), image.get_height()
    if size != (canvas[0] * scale, canvas[1] * scale):
        raise ValueError(f"{path} 画布尺寸不符 {size}")
    pixels = image.get_data().cast("I")
    if image.get_format() != cairo.FORMAT_RGB24 and (
            image.get_format() != cairo.FORMAT_ARGB32 or min(pixels) < 0xff000000):
        raise ValueError(f"{path} 画布未完全填充")
    if pixels.tobytes() == pixels[:1].tobytes() * len(pixels):
        raise ValueError(f"{path} 画布为空白")
    return image


def search_inset(image, scale):
    # GTK 搜索框左沿在 16px，跳过边线，在中央一行查找明显偏离底色的图标。
    width = image.get_width()
    start = 36 * scale * width
    row = image.get_data().cast("I")[start:start + width]
    fill = row[width // 2] & 255
    for x in range(20 * scale, 64 * scale):
        if abs((row[x] & 255) - fill) > 32:
            return x / scale - 16
    return None


@lru_cache(maxsize=2)
def _empty_heatmap(width, height):
    png = BytesIO()
    cairo.ImageSurface(cairo.FORMAT_RGB24, width, height).write_to_png(png)
    return png.getvalue()


def difference(actual, reference, output, tolerance):
    """以最大通道差计数。小差异也提高亮度，便于在黑底上辨认阴影轮廓。"""
    width, height = actual.get_width(), actual.get_height()
    if (width, height) != (reference.get_width(), reference.get_height()):
        raise ValueError("两幅画布尺寸不符")
    # 迁移前后、预览与应用通常完全一致。保留每帧差异图，避免反复压缩同一幅黑图。
    if (actual.get_format() == reference.get_format()
            and actual.get_data().tobytes() == reference.get_data().tobytes()):
        output.write_bytes(_empty_heatmap(width, height))
        return {"changed": 0, "pixels": width * height, "maxDelta": 0}
    heat = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
    ctx = cairo.Context(heat)
    ctx.set_source_surface(actual)
    ctx.paint()
    ctx.set_operator(cairo.OPERATOR_DIFFERENCE)
    ctx.set_source_surface(reference)
    ctx.paint()
    heat.flush()
    # RGB24 每个像素占一个本机字节序的 32 位整数，高字节没有颜色信息。
    data = heat.get_data()
    start = int(sys.byteorder == "big")
    blue, green, red = (slice(start + i, None, 4) for i in range(3))
    if start:
        red, blue = blue, red
    rgb = data.tobytes()
    delta = bytes(map(max, rgb[red], rgb[green], rgb[blue]))
    levels = bytes(0 if n <= tolerance else min(255, 80 + n * 3) for n in range(256))
    highlight = delta.translate(levels)
    data[red] = highlight
    data[green] = delta.translate(bytes(0 if n <= tolerance else n for n in range(256)))
    data[blue] = bytes(len(delta))
    heat.mark_dirty()
    heat.write_to_png(str(output))
    return {"changed": len(delta) - highlight.count(0), "pixels": len(delta), "maxDelta": max(delta)}
