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
              "开关": at(w - 56, 35), "开关右侧": at(w - 37, 35)}
    geometry = {"列表": card, "选中行": selection,
                "列表左右": horizontal(middle, 0, w, selected)}
    # 取样线需避开柔和按钮的 12 像素圆角和中央文字。
    for name, x, left, right in (("重置", w - 177, w - 210, w - 123), ("主按钮", w - 38, w - 121, w)):
        colors[name] = at(x, h - 41)
        top, bottom = vertical(x, h - 70, h, colors[name])
        geometry[name] = [top, bottom, *horizontal(int((top + bottom) / 2), left, right, colors[name])]

    # 开关启用时左侧为强调色，关闭时右侧为轨道色。取较长的纵截面。
    switch = [vertical(w - n, 12, 55, colors[k]) for n, k in ((56, "开关"), (37, "开关右侧"))]
    geometry["开关"] = max(switch, key=lambda pair: pair[1] - pair[0])
    # 开关两端有阴影，沿中心线量取轨道外沿。
    track = [x for x in range((w - 76) * scale, (w - 18) * scale)
             if pixels[35 * scale * width + x] & 0xffffff != colors["背景"]]
    if not track:
        raise ValueError("缺少开关")
    geometry["开关左右"] = [track[0] / scale, (track[-1] + 1) / scale]
    # 读取轨道中段，避开滑块圆钮、阴影和圆角端点。
    band = [y for y in range(h - 105, h - 78) if at(60, y) != colors["背景"]]
    if not band:
        raise ValueError("缺少进度轨道")
    y = band[len(band) // 2]
    colors["滑块"] = at(60, y)
    geometry["滑块"] = vertical(60, h - 107, h - 76, colors["滑块"])
    geometry["已读进度"] = horizontal(y, 12, w - 12, colors["滑块"])

    # 由已读区域终点定位圆钮，100% 时圆钮覆盖了剩余轨道。
    center = round(geometry["已读进度"][1]) + 13
    if center >= w - 20:
        raise ValueError("滑块位置超出轨道")
    knob = colors["滑块圆钮"] = at(center, y)
    if knob in (colors["背景"], colors["滑块"]):
        raise ValueError("缺少滑块圆钮")
    geometry["滑块圆钮"] = [*vertical(center, y - 13, y + 13, knob),
                            *horizontal(y, center - 13, center + 13, knob)]
    if center < w - 60:
        trough = colors["未读轨道"] = at(w - 60, y)
        if trough == colors["背景"]:
            raise ValueError("缺少未读轨道")
        geometry["未读轨道"] = [*vertical(w - 60, y - 6, y + 6, trough),
                                *horizontal(y, center, w - 20, trough)]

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

    # 标题字重足以采到笔画内部的纯色，避免字形边缘的抗锯齿影响取色。
    first, last, left, right = ink[0]
    colors["标题文字"] = (max if dark else min)(
        pixels[y * width + 25 * scale + x] & 0xffffff
        for y in range(first, last + 1) for x in range(left, right + 1))

    # 右侧文字和按钮标签单独量取，禁用态也要能辨认。
    def label(name, left, top, right, bottom, bg):
        points = []
        brightest = 0
        for y in range(top * scale, bottom * scale):
            line = pixels[y * width + left * scale:y * width + right * scale]
            for x, color in enumerate(line):
                color &= 0xffffff
                if color != bg and (abs((color & 255) - (bg & 255)) > 36
                                    or abs((color >> 8 & 255) - (bg >> 8 & 255)) > 36
                                    or abs((color >> 16) - (bg >> 16)) > 36):
                    points.append((y, x))
                    brightest = max(color, brightest)
        if name == "主按钮":
            colors["主按钮文字"] = brightest
        if len(points) < 12 * scale * scale:
            raise ValueError(f"缺少{name}文字")
        ys, xs = zip(*points)
        text.append([min(ys) / scale, (max(ys) + 1) / scale, left + min(xs) / scale, left + (max(xs) + 1) / scale])

    label("显示序号", w - 151, 17, w - 75, 52, colors["背景"])
    label("百分数", w - 78, h - 153, w - 18, h - 116, colors["背景"])
    for name in ("重置", "主按钮"):
        top, bottom, left, right = map(round, geometry[name])
        label(name, left + 9, top + 5, right - 9, bottom - 5, colors[name])
    return dict(geometry=geometry, colors={k: f"{v:06x}" for k, v in colors.items()}, text=text)


def deviations(reference, actual):
    """独立检查各个边界和纯色，不用整图平均误差掩盖局部退化。"""
    errors = []
    for key, bounds in reference["geometry"].items():
        if key not in actual["geometry"]:
            errors.append(f"缺少{key}")
            continue
        other = actual["geometry"][key]
        if any(abs(a - b) > 1 for a, b in zip(bounds, other)):
            errors.append(f"{key}坐标 {other}，参考 {bounds}")
    for key, value in reference["colors"].items():
        if key not in actual["colors"]:
            continue
        other = actual["colors"][key]
        if any(abs(a - b) > 1 for a, b in zip(bytes.fromhex(value), bytes.fromhex(other))):
            errors.append(f"{key}颜色 #{other}，参考 #{value}")
    for i, (bounds, other) in enumerate(zip(reference["text"], actual["text"]), 1):
        if any(abs(a - b) > 2 for a, b in zip(bounds, other)):
            errors.append(f"第 {i} 行文字 {other}，参考 {bounds}")
    return errors


def focus_ring(before, after, scale, bounds):
    """检查 Tab 后主按钮四边外的焦点线，忽略按钮内部文字和背景变化。"""
    top, bottom, left, right = map(round, bounds)
    width = before.get_width()
    first = before.get_data().cast("I")
    last = after.get_data().cast("I")

    def changed(x, y):
        index = (y * width + x) * scale
        return first[index] != last[index]

    for y in (top - 2, bottom + 1):
        if not all(changed(x, y) for x in range(left + 18, right - 18, 5)):
            return False
    for x in (left - 2, right + 1):
        if not all(changed(x, y) for y in range(top + 12, bottom - 12, 3)):
            return False
    return True
