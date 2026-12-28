# SPDX-License-Identifier: GPL-3.0-or-later
"""从整窗原图读取层次。坐标来自示例布局，颜色来自独立的原生进程。"""
from .consistency import delta


def mix(base, accent, weight):
    return sum(round(((base >> shift & 255) * (100 - weight) +
                      (accent >> shift & 255) * weight) / 100) << shift for shift in (0, 8, 16))


def measure(image, width, scale, state, *, contrast=False, accent=None):
    size = image.get_width(), image.get_height()
    if size != (width * scale, 320 * scale):
        raise ValueError(f"分栏窗口尺寸异常 {size}")
    stride = image.get_stride() // 4
    pixels = image.get_data().cast("I")
    rtl = state == "rtl"

    def pixel(x, y):
        return pixels[y * stride + (size[0] - 1 - x if rtl else x)] & 0xffffff

    def at(x, y):
        return pixel(x * scale, y * scale)

    colors, geometry, errors = {}, {}, []
    for x, name in ((0, "主侧栏"), (160, "次侧栏"), (320, "正文")):
        fill = colors[name] = at(x + 16, 210)
        for y, part in ((22, "顶栏"), (296, "底栏")):
            colors[name + part] = at(x + 16, y)
            if not contrast and delta(colors[name + part], fill) > 1:
                errors.append(f"{name}{part}未延续分区底色")
        if contrast:
            continue
        # 横向检查窗口顶端和底端。按钮周围的局部取色无法检出一整行的遮挡。
        end = width if x == 320 else x + 159
        if any(delta(at(i, y), fill) > 1 for i in range(x + 2, end - 2) for y in (2, 317)):
            errors.append(f"{name}顶端或底端出现额外色带")
        if x == 320:
            continue
        # 检查完整的物理像素列，包括 2× 下线条的两半。比较内外两边以防止线条加粗。
        edge = (x + 159) * scale
        line = colors[name + "边线"] = pixel(edge, 210 * scale)
        if (delta(line, fill) <= 1 or any(
                delta(pixel(i, y), line) > 1
                for y in range(size[1]) for i in range(edge, edge + scale))):
            errors.append(f"{name}分隔线缺失或被遮挡")
        if delta(pixel(edge - 1, 210 * scale), fill) > 1 or delta(pixel(edge + scale, 210 * scale), line) <= 1:
            errors.append(f"{name}分隔线宽度异常")
        active, idle = (108, 70) if state == "changed" else (70, 108)
        selected = colors[name + "选中"] = at(x + 118, active)
        if delta(selected, fill) <= 1 or delta(at(x + 118, idle), fill) > 1:
            errors.append(f"{name}选中行错误或导航背景重复染色")
        else:
            ys = [i for i in range(46 * scale, 136 * scale) if pixel((x + 118) * scale, i) == selected]
            xs = [i for i in range(x * scale, edge) if pixel(i, active * scale) == selected]
            geometry[name] = [min(xs) / scale, (max(xs) + 1) / scale,
                              min(ys) / scale, (max(ys) + 1) / scale]

    colors["标签栏"] = at(width - 3, 64)
    if not contrast and delta(colors["标签栏"], colors["正文"]) > 1:
        errors.append("内嵌标签栏遮盖正文底色")
    if not contrast and state in ("normal", "changed") and accent is not None:
        # 避开标签文字，逐个物理像素量取选中下划线，防止旧页仍残留选区。
        new, old = (398, 335) if state == "changed" else (335, 398)
        colors["标签选中"] = at(new, 55)
        # 下划线对齐时，标签本身仍可能偏矮。只量取可见的选中底色。
        if delta(colors["标签选中"], colors["正文"]) > 1:
            xs = [x for x in range(320 * scale, 470 * scale)
                  if pixel(x, 48 * scale) == colors["标签选中"]]
            ys = [y for y in range(40 * scale, 80 * scale)
                  if pixel(new * scale, y) == colors["标签选中"]]
            if not xs:
                errors.append("标签选中底色未覆盖上沿")
            else:
                geometry["标签选中"] = [min(xs) / scale, (max(xs) + 1) / scale,
                                        min(ys) / scale, (max(ys) + 1) / scale]
        if delta(at(old, 55), colors["正文"]) > 1:
            errors.append("未选标签残留底色")
        ys = [y for y in range(72 * scale, 86 * scale) if delta(pixel(new * scale, y), accent) <= 1]
        if not ys:
            errors.append("选中标签缺少强调色下划线")
        else:
            xs = [x for x in range(320 * scale, 470 * scale) if delta(pixel(x, ys[0]), accent) <= 1]
            geometry["标签下划线"] = [min(xs) / scale, (max(xs) + 1) / scale,
                                      min(ys) / scale, (max(ys) + 1) / scale]
            if len(xs) != max(xs) - min(xs) + 1 or old * scale in xs:
                errors.append("标签下划线断裂或残留")
    return colors, geometry, errors


def verify(colors, geometry, native, reference, style, state, accent, *, native_geometry=None):
    # 从未加载主题的同一布局取底色，防止六套引擎一起出错却互相通过。
    errors = []
    weight = {"standard": 0, "soft": 5, "enhanced": 18}[style]
    # 此处是文档页。真实文件浏览背景与多选另由 --files 取样。
    for pane in ("主侧栏", "次侧栏", "正文"):
        expected = mix(native[pane], accent, weight if pane != "正文" else 0)
        if delta(colors[pane], expected) > 1:
            errors.append(f"{pane} #{colors[pane]:06x}，按原生底色预期 #{expected:06x}")
    if (delta(colors["主侧栏"], colors["次侧栏"]) <= 1) != (state == "isolated"):
        errors.append("主次侧栏层次不符")
    boxes = native_geometry or {}
    if reference:
        fills, boxes = reference
        for name, value in fills.items():
            if delta(colors[name], value) > 1:
                errors.append(f"{name} #{colors[name]:06x}，同变体参考 #{value:06x}")
    for name, bounds in boxes.items():
        if name not in geometry or any(abs(a - b) > 1 for a, b in zip(bounds, geometry[name])):
            errors.append(f"{name}边界 {geometry.get(name)}，参考 {bounds}")
    return errors


def check_frame(image, reference, native, scale, scene, state, accent, *, original=None):
    width = scene.layer_width

    def layout(frame):
        return measure(frame, width, scale, state, contrast=scene.contrast, accent=accent)

    fills, boxes, errors = layout(image)
    if not scene.contrast:
        official, native_geometry, _ = layout(native)
        target = layout(reference)[:2] if reference is not None else None
        errors.extend(verify(fills, boxes, official, target, scene.style, state, accent,
                             native_geometry=native_geometry))
    if original is not None:
        # 两组导航切换时，标签和正文也必须改变。
        def region(frame, top, bottom):
            line = frame.get_stride()
            return [frame.get_data()[y * line + 320 * scale * 4:(y + 1) * line].tobytes()
                    for y in range(top * scale, bottom * scale)]

        for name, top, bottom in (("标签", 46, 84), ("正文", 130, 210)):
            if region(image, top, bottom) == region(original, top, bottom):
                errors.append(f"{name}没有响应切换")
    return errors, dict(geometry=boxes, colors={k: f"#{v:06x}" for k, v in fills.items()})
