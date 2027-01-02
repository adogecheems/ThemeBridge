# SPDX-License-Identifier: GPL-3.0-or-later
"""从真实整窗图复核文档、媒体，以及控件已报告的选区是否真正绘制。"""
from collections import Counter
import math
import sys

from ..spec.validate import require


def lines(surface, region, scale):
    rect = region.get("clip", region["rect"])
    x, y, w, h = rect
    left, top = max(0, math.ceil(x*scale)), max(0, math.ceil(y*scale))
    right = min(surface.get_width(), math.floor((x+w)*scale))
    bottom = min(surface.get_height(), math.floor((y+h)*scale))
    require(left < right and top < bottom, "内容区不可见")
    pixels = surface.get_data()
    stride = surface.get_stride()
    for row in range(top, bottom):
        yield left, row, bytes(pixels[row*stride+4*left:row*stride+4*right])


def pixel(rgb):
    return (0xff000000 | int(rgb.removeprefix("#"), 16)).to_bytes(4, sys.byteorder)


def selection(before, after, region, scale):
    """同一正文和视口下，对照标记前后的连续底色。选区范围由原生控件报告。"""
    require(before.get_width() == after.get_width() and before.get_height() == after.get_height(),
            "选区前后窗口大小改变")
    # 用正文区域的主色识别纸面。焦点边线、插入点和文字都可能是其他颜色。
    colors = Counter()
    for _, _, row in lines(before, region, scale):
        colors.update(memoryview(row).cast("I"))
    base = colors.most_common(1)[0][0]
    counts, spans = Counter(), Counter()
    for (_, _, old), (_, _, new) in zip(lines(before, region, scale), lines(after, region, scale)):
        if old == new:
            continue
        last, length = None, 0
        for previous, current in zip(memoryview(old).cast("I"), memoryview(new).cast("I")):
            if previous == base and current != base:
                counts[current] += 1
                length = length + 1 if current == last else 1
                spans[current] = max(spans[current], length)
                last = current
            else:
                last, length = None, 0
    # 不能把一条光标或零星的文字抗锯齿当作选区。
    visible = [rgb for rgb in counts if spans[rgb] >= 4 * scale and counts[rgb] >= 16 * scale ** 2]
    require(visible, "正文选区没有可核对的连续底色")
    fill = max(visible, key=counts.get)
    return dict(base=f"#{base & 0xffffff:06x}", fill=f"#{fill & 0xffffff:06x}",
                pixels=counts[fill], longestRunPx=spans[fill])


def blocks(surface, obj, scale, palette):
    # 按输入色逐行读取实际连续色块，忽略单个同色文字像素。
    spans = {color: [] for row in palette for color in row}
    needles = {color: pixel(color)*8 for color in spans}
    for left, y, data in lines(surface, obj, scale):
        for color, needle in needles.items():
            start = data.find(needle)
            if start >= 0:
                end = data.rfind(needle) + len(needle)
                spans[color].append((left+start//4, y, left+end//4))
    result = {}
    for color, rows in spans.items():
        require(len(rows) > 8, f"缺少原图色块 {color}")
        x, y, stop = rows[len(rows)//2]
        result[color] = [x, rows[0][1], stop-x, rows[-1][1]-rows[0][1]+1]
    for row, colors in enumerate(palette):
        for index, color in enumerate(colors):
            rect = result[color]
            if index:
                prev = result[colors[index-1]]
                require(rect[0] >= prev[0]+prev[2]-1, "图片列位置错误")
            if row:
                prev = result[palette[row-1][index]]
                require(rect[1] >= prev[1]+prev[3]-1, "图片行位置错误")
    return result


def paper(surface, obj, scale):
    white = ink = 0
    for _, _, data in lines(surface, obj, scale):
        white += data.count(pixel("ffffff"))
        ink += data.count(pixel("000000"))
    require(white > 64 and ink > 8, "未找到纸张白底或正文黑色像素")
    return dict(white=white, black=ink)


def verify_zoom(images):
    for color, rect in images["image"].items():
        bigger, restored = images["larger"][color], images["restore"][color]
        for axis in (2, 3):
            require(abs(bigger[axis]-rect[axis]*1.25) <= 2 and abs(restored[axis]-rect[axis]) <= 1,
                    f"图片色块尺寸未按比例放大并恢复 {color}")
