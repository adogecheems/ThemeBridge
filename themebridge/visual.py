# SPDX-License-Identifier: GPL-3.0-or-later
"""对齐 libadwaita 的绘制基准。GTK 直接读取，Qt 由 tools/tokens.py 生成。"""

# 原生模板保留未修改的系统颜色。判断覆盖时独立比较每个角色和每种明暗模式，
# 避免修改某个主题（包括内置主题）的参数影响其他主题的继承。
NATIVE_PALETTE = (
    dict(window="#fafafb", base="#ffffff", view="#ffffff", text="#2e2e32",
         muted="#606066", button="#e6e6e7", border="#dddddd"),
    dict(window="#222226", base="#2e2e32", view="#1d1d20", text="#f5f5f6",
         muted="#c2c2c6", button="#38383b", border="#434346"),
)
NATIVE_METRICS = dict(radius=9, cardRadius=12, controlHeight=34, barHeight=46)
# 设置页标题和操作文字使用相同的强调字重，正文与可编辑内容保留系统字号。
# 指示器尺寸以逻辑像素为单位，圆点按直径给出。
FORM_STYLE = dict(formStrongWeight=700, formCheckRadius=6, formRadioDot=8, formChoiceStroke=2)
# 复选框中心线坐标。各端等比缩放并绘制圆头和圆角，镜像界面不翻转勾号。
FORM_MARK = dict(size=20, stroke=2.5,
                 tick=((4.5, 10), (8.5, 14), (15.5, 6.5)), dash=((5, 10), (15, 10)))
# 各框架共享的模板尺寸，单位为逻辑像素。独立表单行与紧凑导航行使用不同的高度和内距。
# 变体放宽内容控件时，按 controlHeight 相对基准的差值增加行高。
LAYOUT = dict(
    windowMargin=24, contentMargin=12, layoutSpacing=12,
    smallSpacing=4, mediumSpacing=6, largeSpacing=8,
    toolbarSpacing=6, buttonSpacing=6, buttonPadding=16,
    navigationInset=6, navigationPadding=14, navigationSpacing=8, navigationHeight=36, navigationGap=2,
    iconSize=16, indicatorSize=20, focusWidth=2,
    actionHeight=54, actionPadding=14, actionSpacing=12,
)
NATIVE_STATES = dict(hover=7, selected=25, selectedHover=32)
# 正文中的选区独立于列表和导航。失焦时仅保留前景色的低强度叠色。
EDITOR_STATES = dict(textSelection=30, retainedSelection=10)
SIDEBARS = (("#ebebed", "#f3f3f5"), ("#2e2e32", "#28282c"))
DARK_CARD = "#333337"
BUTTON_HOVER = 6
BUTTON_PRESS = 22
WINDOW_SHARE = 40
# 各区域相对 mix.surface 的比例，分别为浅色与深色。均从区域自身底色混入一次。
SURFACE_SHARES = {
    "browse": (38, 40),
    "card": (25, 33),
    "bar": (90, 90),
    "sidebar": (120, 120),
    "tab": (188, 180),
}
PRIMARY_LIMIT = .134
BUTTON_DURATION = 200
BUTTON_EASING = (.25, .46, .45, .94)


def native_colors(palette, dark):
    defaults = NATIVE_PALETTE[dark]
    return {key: color for key, color in palette.items() if color.lower() != defaults.get(key)}


def window_tint(surface):
    """窗口与栏位使用同一原色，按整数百分比四舍五入。"""
    return (surface * WINDOW_SHARE + 50) // 100


def surface_weight(surface, role, dark):
    """按整数百分比四舍五入，个人主题的高混色值也不能超过纯强调色。"""
    return min(100, (surface * SURFACE_SHARES[role][dark] + 50) // 100)


def press_weight(hover, selected):
    """未选中项按下时处于悬停和选中之间。"""
    return (hover + selected + 1) // 2


def pressed_weight(selected, selected_hover):
    """已选中项按下时再走一次选中到选中悬停的色差，保持在可用范围。"""
    return min(100, max(0, selected_hover + (selected_hover - selected)))


def suggested_color(accent: str) -> str:
    """Leave room for the 10% white hover overlay, as in GTK 4 and Qt."""
    def linear(c):
        return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4

    def encode(n):
        srgb = n * 12.92 if n <= .0031308 else 1.055 * n ** (1 / 2.4) - .055
        return int(255 * srgb + .5)

    rgb = [linear(int(accent[i:i + 2], 16) / 255) for i in (1, 3, 5)]
    y = sum(w * c for c, w in zip(rgb, (.2126, .7152, .0722)))
    limit = PRIMARY_LIMIT
    if y <= limit:
        return accent
    return "#" + "".join(f"{encode(c * limit / y):02x}" for c in rgb)
