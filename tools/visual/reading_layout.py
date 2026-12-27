# SPDX-License-Identifier: GPL-3.0-or-later
"""量取阅读清单整窗，所有坐标都来自真实窗口的物理像素。"""
from itertools import groupby


def measure(image, scale):
    width, height = image.get_width(), image.get_height()
    pixels = image.get_data().cast("I")
    w, h = width // scale, height // scale

    def at(x, y):
        return pixels[y * scale * width + x * scale] & 0xffffff

    def span(start, end, sample, fill):
        points = [i for i in range(start * scale, end * scale) if sample(i) & 0xffffff in fill]
        if not points:
            raise ValueError("缺少预期的纯色区域")
        return [points[0] / scale, (points[-1] + 1) / scale]

    def vertical(x, start, end, *fill):
        return span(start, end, lambda i: pixels[i * width + x * scale], fill)

    def horizontal(y, start, end, *fill):
        return span(start, end, lambda i: pixels[y * scale * width + i], fill)

    # 避开文字取纵截面。保留首末行的透明分隔留白，选区单独量取。
    runs = []
    x = (w - 80) * scale
    for value, group in groupby(pixels[i * width + x] & 0xffffff for i in range(52 * scale, 230 * scale)):
        count = sum(1 for _ in group)
        if count >= 12 * scale and value != at(4, 4):
            runs.append((count, value))
    if len(runs) not in (2, 3) or len(set(v for _, v in runs)) != 2:
        raise ValueError(f"列表底色与选区不可辨认，连续色段 {runs}")
    if len(runs) == 3:
        base, selected = runs[0][1], runs[1][1]
    else:
        selected, base = (v for _, v in sorted(runs))

    card = vertical(w - 80, 52, 230, base, selected)
    selection = vertical(w - 80, 52, 230, selected)
    middle = int(sum(selection) / 2)
    colors = {"背景": at(4, 4), "卡片": base, "选区": selected,
              "开关": at(w - 56, 35), "开关右侧": at(w - 37, 35),
              "重置": at(w - 181, h - 41), "主按钮": at(w - 35, h - 41)}
    geometry = {"列表": card, "选中行": selection,
                "列表左右": horizontal(middle, 0, w, selected)}
    for name, x, left, right in (("重置", w - 181, w - 210, w - 123), ("主按钮", w - 35, w - 121, w)):
        top, bottom = vertical(x, h - 70, h, colors[name])
        geometry[name] = [top, bottom, *horizontal(int((top + bottom) / 2), left, right, colors[name])]

    # 开关启用时左侧为强调色，关闭时右侧为轨道色。取较长的纵截面。
    switch = [vertical(w - n, 12, 55, colors[k]) for n, k in ((56, "开关"), (37, "开关右侧"))]
    geometry["开关"] = max(switch, key=lambda pair: pair[1] - pair[0])
    # 读取轨道中段，避开滑块圆钮、阴影和圆角端点。
    band = [y for y in range(h - 105, h - 78) if at(60, y) != colors["背景"]]
    if not band:
        raise ValueError("缺少进度轨道")
    y = band[len(band) // 2]
    colors["滑块"] = at(60, y)
    geometry["滑块"] = vertical(60, h - 107, h - 76, colors["滑块"])
    geometry["已读进度"] = horizontal(y, 12, w - 12, colors["滑块"])

    # 标题、三行正文、进度标签分别量取墨迹范围。允许字形光栅不同，不能缺行。
    dark = colors["背景"] < 0x808080
    ink = []
    for row in range(12 * scale, (h - 110) * scale):
        line = pixels[row * width + 25 * scale:row * width + 196 * scale]
        xs = [i for i, color in enumerate(line) if ((color >> 8) & 255 > 140) == dark]
        if len(xs) >= 2 * scale:
            if not ink or row - ink[-1][1] > 3 * scale:
                ink.append([row, row, xs[0], xs[-1]])
            part = ink[-1]
            part[1:] = [row, min(part[2], xs[0]), max(part[3], xs[-1])]
    if len(ink) != 5:
        raise ValueError(f"应有 5 行文字，实测 {len(ink)} 行")
    text = [[a / scale, (b + 1) / scale, 25 + l / scale, 25 + (r + 1) / scale] for a, b, l, r in ink]
    return dict(geometry=geometry, colors={k: f"{v:06x}" for k, v in colors.items()}, text=text)


def deviations(reference, actual):
    """独立检查各个边界和纯色，不用整图平均误差掩盖局部退化。"""
    errors = []
    for key, bounds in reference["geometry"].items():
        other = actual["geometry"][key]
        if any(abs(a - b) > 1 for a, b in zip(bounds, other)):
            errors.append(f"{key}坐标 {other}，参考 {bounds}")
    for key, value in reference["colors"].items():
        other = actual["colors"][key]
        if any(abs(a - b) > 1 for a, b in zip(bytes.fromhex(value), bytes.fromhex(other))):
            errors.append(f"{key}颜色 #{other}，参考 #{value}")
    for i, (bounds, other) in enumerate(zip(reference["text"], actual["text"]), 1):
        if any(abs(a - b) > 2 for a, b in zip(bounds, other)):
            errors.append(f"第 {i} 行文字 {other}，参考 {bounds}")
    return errors
