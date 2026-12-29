# SPDX-License-Identifier: GPL-3.0-or-later
"""直接读回放原图，按窗口坐标检查纯色点和实线焦点的四边。"""
from math import ceil, floor

from ...compare import read_image
from ...consistency import delta
from .geometry import check_edges, edges, number, report, vector


def _pixels(path, canvas, scale):
    w, h = vector(canvas, 2)
    if not number(scale) or scale <= 0 or min(w, h) <= 0:
        raise ValueError("画布与倍率必须为正")
    image = read_image(path, scale, canvas)
    return image.get_data().cast("I"), image.get_width(), image.get_height()


def check_colors(path, canvas, scale, samples):
    """按标注点逐一比较 RGB。不同区域不平均，避免一处漏染被其他点掩盖。"""
    pixels, width, height = _pixels(path, canvas, scale)
    checks = {}
    for name, sample in samples.items():
        x, y = vector(sample["point"], 2)
        px, py = floor(x * scale), floor(y * scale)
        if not (0 <= px < width and 0 <= py < height):
            raise ValueError(f"{name} 取色点超出原图")
        expected = vector(sample["rgb"], 3)
        if any(type(v) is not int or not 0 <= v <= 255 for v in expected):
            raise ValueError(f"{name} 的 RGB 值无效")
        pixel = pixels[py * width + px]
        rgb = [(pixel >> shift) & 255 for shift in (16, 8, 0)]
        diff = [a - b for a, b in zip(rgb, expected)]
        checks[name] = {"point": [x, y], "physical": [px, py], "scale": scale,
                        "expected": expected, "actual": rgb, "delta": diff,
                        "status": "pass" if max(map(abs, diff)) <= 1 else "difference"}
    return report(checks)


def check_focus(before, after, canvas, scale, rect, thickness, *, reasons=None):
    """同状态两帧仅切换焦点。各边取三条截线，量最外变化色带的外沿及宽度。"""
    normal, width, height = _pixels(before, canvas, scale)
    focused, _, _ = _pixels(after, canvas, scale)
    left, top, right, bottom = edges(rect)
    if left < 0 or top < 0 or right > canvas[0] or bottom > canvas[1]:
        raise ValueError("焦点外框超出原图")
    if not number(thickness) or not 0 < 2 * thickness < min(right - left, bottom - top):
        raise ValueError("焦点线宽无效")

    expected, physical, sections = {}, {}, {}
    for side, a, b, start, end, horizontal, reverse in (
            ("left", top, bottom, left, right, True, False),
            ("right", top, bottom, right, left, True, True),
            ("top", left, right, top, bottom, False, False),
            ("bottom", left, right, bottom, top, False, True)):
        step = -1 if reverse else 1
        first = (min(width if horizontal else height, ceil((start + 1) * scale)) - 1
                 if reverse else max(0, floor((start - 1) * scale)))
        middle = floor((start + end) * scale / 2)
        for i in (1, 2, 3):
            cross = floor((a + (b - a) * i / 4) * scale)
            name = f"{side}.{i}"
            sections[name] = cross
            expected[name] = start
            expected[name + ".width"] = thickness
            # 两侧都从外向内走。右边和下边以最后一个像素的终点计。
            for p in range(first, middle, step):
                pos = cross * width + p if horizontal else p * width + cross
                if delta(normal[pos], focused[pos]) > 12:
                    if name not in physical:
                        physical[name] = p + int(reverse)
                        physical[name + ".width"] = 0
                    physical[name + ".width"] += 1
                elif name in physical:
                    break
    checks = check_edges(expected, physical, scale, reasons=reasons)["checks"]
    for name, item in checks.items():
        item["crossPhysical"] = sections[name.removesuffix(".width")]
        if item["status"] == "missing":
            # 两张原图和截线均有效，没画出焦点属于视觉偏差。
            item.update(status="difference", reason="截线上未见焦点线")
    return report(checks)
