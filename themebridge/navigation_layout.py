# SPDX-License-Identifier: GPL-3.0-or-later
"""由排版器提供不可拆分的各段宽度。这里只排布已量取的内容，不猜测字体。"""
from fractions import Fraction
import math

from .navigation import ORIENTATIONS


def _positive(name, value):
    if type(value) is not int or not 1 <= value <= 65535:
        raise ValueError(f"input.{name} 请提供 1 至 65535 的整数逻辑像素")


def _wrap(advances, limit):
    start = used = 0
    for index, advance in enumerate(advances):
        if used + advance > limit:
            yield start, index, used
            start, used = index, 0
        used += advance
    yield start, len(advances), used


def _physical(rects, lines, scale):
    ratio = Fraction(str(scale))

    def edge(n):
        return math.floor(n * ratio + Fraction(1, 2))

    def box(x, y, w, h):
        return [edge(x), edge(y), edge(x + w) - edge(x), edge(y + h) - edge(y)]

    return {"rects": {name: box(*rect) for name, rect in rects.items()},
            "lines": [{"rect": box(*line["rect"]), "baseline": edge(line["baseline"])}
                      for line in lines]}


def layout_navigation(values, orientation, *, width, advances, line_height, ascent,
                      direction="ltr", scale=1):
    """返回单项的大小请求和排布。宽度不足时报告最小请求，绝不静默截去文字。"""
    if orientation not in ORIENTATIONS:
        raise ValueError("input.orientation 请选择 horizontal 或 vertical")
    if direction not in ("ltr", "rtl"):
        raise ValueError("input.direction 请选择 ltr 或 rtl")
    if type(scale) not in (int, float) or not 0.5 <= scale <= 8:
        raise ValueError("input.scale 请提供 0.5 至 8 之间的倍率")
    _positive("width", width)
    _positive("lineHeight", line_height)
    _positive("ascent", ascent)
    if ascent > line_height:
        raise ValueError("input.ascent 不能超过 input.lineHeight，请核对同一字体的基线")
    if not isinstance(advances, (tuple, list)) or not 1 <= len(advances) <= 4096:
        raise ValueError("input.advances 请提供 1 至 4096 个不可拆分文本段的宽度")
    for index, advance in enumerate(advances):
        _positive(f"advances[{index}]", advance)

    v = values
    horizontal = orientation == "horizontal"
    outer = v["margin"] + v["inset"]
    top = v["margin"] if horizontal else outer
    icon, gap = v["iconSize"], v["gap"]
    # 两条线都向内画。留够空间后各种交互状态使用相同布局。
    safe = max(v["stroke"], v["focusInset"] + v["focusWidth"])
    px, py = max(v["paddingX"], safe), max(v["paddingY"], safe)

    def request(text_width):
        inner = icon + gap + text_width if horizontal else max(icon, text_width)
        return 2 * outer + max(v["minWidth"], inner + 2 * px)

    minimum, natural = request(max(advances)), request(sum(advances))
    row_width = max(width, minimum) - 2 * outer
    available = row_width - 2 * px - (icon + gap if horizontal else 0)
    wrapped = list(_wrap(advances, available))
    text_height = len(wrapped) * line_height
    group_height = max(icon, text_height) if horizontal else icon + gap + text_height
    height = max(v["minHeight"], 2 * py + group_height)
    ix = outer + px if horizontal else outer + (row_width - icon) // 2
    iy = top + (height - group_height) // 2
    if horizontal:
        iy = top + (height - icon) // 2
        ty = top + (height - text_height) // 2
    else:
        ty = iy + icon + gap
    tx = outer + px + (icon + gap if horizontal else 0)
    if horizontal and direction == "rtl":
        ix = outer + row_width - px - icon
        tx = outer + px

    lines = []
    for index, (start, end, length) in enumerate(wrapped):
        x = tx + (available - length if direction == "rtl" else 0)
        if not horizontal:
            x = tx + (available - length) // 2
        y = ty + index * line_height
        lines.append({"start": start, "end": end, "rect": [x, y, length, line_height],
                      "baseline": y + ascent})
    focus = v["focusInset"]
    row = [outer, top, row_width, height]
    rects = {
        "item": row, "hit": row.copy(), "clip": row.copy(), "selection": row.copy(),
        "focus": [outer + focus, top + focus, row_width - 2 * focus, height - 2 * focus],
        "content": [outer + px, top + py, row_width - 2 * px, height - 2 * py],
        "icon": [ix, iy, icon, icon], "label": [tx, ty, available, text_height],
    }
    return {"minimumWidth": minimum, "naturalWidth": natural, "fits": width >= minimum,
            "requiredWidth": max(width, minimum), "nextTop": top + height + v["rowGap"],
            "radius": min(v["radius"], row_width // 2, height // 2),
            "rects": rects, "lines": lines, "physical": _physical(rects, lines, scale)}
