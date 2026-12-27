# SPDX-License-Identifier: GPL-3.0-or-later
"""在同变体的真实控件上核对布局、纯色和焦点位置。"""
from .compare import read_image


# 对应 256 × 72 的逻辑画布。避开文字、圆角、插入光标和阴影。
FILLS = {
    "button": (89,), "suggested": (84,), "toggle": (89,),
    "slider": (42, 128, 210), "switch": (113, 138),
    "entry": (89,), "selected": (191,), "header": (200,),
    "toolbar": (20,), "sidebar": (191,), "menu": (238,),
    "columns": (80,), "scrollbar": (110,), "linked": (65,),
}


def delta(a, b):
    return max(abs((a >> shift & 255) - (b >> shift & 255)) for shift in (0, 8, 16))


def focus_span(normal, focused, scale):
    """取经控件中心的截线。加深的阴影和抗锯齿不作为焦点外沿。"""
    start = 36 * scale * normal.get_width()
    stop = start + normal.get_width()
    before = normal.get_data().cast("I")[start:stop]
    after = focused.get_data().cast("I")[start:stop]
    xs = [x for x, (a, b) in enumerate(zip(before, after)) if delta(a, b) > 12]
    return (xs[0] / scale, (xs[-1] + 1) / scale) if xs else None


def held_like_hover(root, path, target, actual, reference, scale):
    """只标记已经实测与悬停完全同图、且偏离原生按住帧的 GTK 3 状态。"""
    if path.parent.name != "gtk3" or path.stem not in ("switch-pressed", "tabs-pressed"):
        return False
    name = path.name.replace("pressed", "hover")
    hover = read_image(root / path.with_name(name), scale)
    native_hover = read_image(root / target.with_name(name), scale)
    return (actual.get_data() == hover.get_data() and reference.get_data() != native_hover.get_data()
            and actual.get_data() != reference.get_data())


def deviations(root, probes, target, path, reference, actual, framework, control, state, scale):
    errors = []
    if state == "normal":
        expected = probes[str(target.parent)]["geometry"][control]
        width, height = probes[str(path.parent)]["geometry"][control]
        # Widgets 把两侧各 8 像素的滑块留白放在控件外。
        if control == "slider" and framework in ("qt5", "qt6"):
            width += 16
        if abs(width - expected[0]) > 1 or abs(height - expected[1]) > 1:
            errors.append(f"尺寸 {[width, height]}，参考 {expected}")

    def sample(x, y):
        i = (y * actual.get_width() + x) * scale
        a = actual.get_data().cast("I")[i] & 0xffffff
        b = reference.get_data().cast("I")[i] & 0xffffff
        if delta(a, b) > 1:
            errors.append(f"取色 ({x}, {y}) #{a:06x}，参考 #{b:06x}")

    sample(4, 4)
    for x in FILLS.get(control, ()):
        sample(x, 36)
    if control == "suggested" and state == "disabled":
        # 不按字体点阵匹配。在主按钮中央取白字覆盖最完整处，检出文字被重复淡化。
        def brightest(image):
            pixels = image.get_data().cast("I")
            w = image.get_width()
            return max(pixels[y * w + x] & 0xffffff
                       for y in range(28 * scale, 44 * scale) for x in range(96 * scale, 160 * scale))

        a, b = brightest(actual), brightest(reference)
        if delta(a, b) > 1:
            errors.append(f"禁用主按钮文字 #{a:06x}，参考 #{b:06x}")
    if state == "focus":
        def span(file, image):
            normal = read_image(root / file.with_name(f"{control}-normal.png"), scale)
            return focus_span(normal, image, scale)

        expected = span(target, reference)
        bounds = span(path, actual)
        if not bounds or not expected or any(abs(a - b) > 1 for a, b in zip(bounds, expected)):
            errors.append(f"焦点左右边界 {bounds}，参考 {expected}")
        if control == "button":
            sample(73, 36)
    return errors
