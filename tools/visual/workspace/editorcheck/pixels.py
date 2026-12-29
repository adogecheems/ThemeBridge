# SPDX-License-Identifier: GPL-3.0-or-later
"""从真实整窗图中复核内容区。没有用文字或图像轮廓推算未曝光的选区。"""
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
