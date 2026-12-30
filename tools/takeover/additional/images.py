# SPDX-License-Identifier: GPL-3.0-or-later
"""从实窗原图识别内容与主题。只覆盖粉色、浅色、单倍缩放。"""
from collections import Counter

import cairo

from .routes import CASES


def item_center(path):
    """按第一行任务文字定位复选框，避开输入框及动态焦点。"""
    screen = cairo.ImageSurface.create_from_png(str(path))
    pixels = screen.get_data().cast("I")
    stride = screen.get_stride() // 4
    lines = [y for y in range(87, 145) if any((pixels[y * stride + x] & 255) < 160 for x in range(51, 78))]
    if len(lines) < 5:
        raise ValueError("首行没有可辨认的清单内容")
    return (lines[0] + lines[-1]) // 2


# 独立于主题运行时，按 Adwaita 粉色浅色的区域和控件预设量取。
PALETTE = {
    "soft": dict(window=0xfaf7fa, sidebar=0xeae4e9, bar=0xf9f4f7, browse=0xfffcfd, field=0xe6e4e6),
    "enhanced": dict(window=0xf8f1f6, sidebar=0xe7d2de, bar=0xf5e5ed, browse=0xfdf6f9, field=0xe5dee3),
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def near(a, b):
    return all(abs((a >> n & 255) - (b >> n & 255)) <= 1 for n in (0, 8, 16))


class Region:
    def __init__(self, path, bounds):
        self.image = cairo.ImageSurface.create_from_png(str(path))
        require(len(bounds) == 4 and all(type(v) is int for v in bounds), "窗口坐标必须是整数")
        x, y, w, h = bounds
        require(x >= 0 and y >= 0 and w >= 360 and h >= 240 and x + w <= self.image.get_width()
                and y + h <= self.image.get_height(), "原图中的窗口被截断或边界不符")
        self.w, self.h = w, h
        self.stride = self.image.get_stride() // 4
        self.offset = y * self.stride + x
        self.pixels = self.image.get_data().cast("I")

    def at(self, x, y):
        return self.pixels[self.offset + self.stride * y + x] & 0xffffff

    def area(self, left, top, right, bottom, step=2):
        require(0 <= left < right <= self.w and 0 <= top < bottom <= self.h, "应用区域超出边界")
        return (self.at(x, y) for y in range(top, bottom, step) for x in range(left, right, step))

    def ink(self, *box):
        return sum((c >> 8 & 255) < 170 for c in self.area(*box))

    def color(self, *box):
        counts = Counter(self.area(*box))
        color, n = counts.most_common(1)[0]
        require(n > counts.total() * .7, "取色区被遮挡或包含意外内容")
        return color


def xournal(image, entry):
    w, h = image.w, image.h
    require(w >= 650 and h >= 490 and image.ink(3, 2, 410, 78) > 170, "缺少笔记菜单或工具")
    tools = image.area(6, 20, 438, 160)
    require(sum((c & 255) - (c >> 16) > 90 for c in tools) > 28, "缺少笔记工具图标")
    require(sum(c == 0xffffff for c in image.area(w // 2 - 80, 195, w // 2 + 80, h - 110, 4))
            > (h - 305) * 7, "纸张被遮挡或染色")
    if entry == "file":
        # 绿色笔迹仅在测试文档中出现。缩略图不能代替原纸张。
        require(sum(near(c, 0x21786a) for c in image.area(153, 120, w - 40, h - 90, 3)) > 24,
                "未找到关联文件中的绿色笔迹")
    else:
        require(sum((image.at(w // 2, y) & 255) - (image.at(w // 2, y) >> 16) > 60
                    for y in range(182, h - 80)) >= 3, "缺少新建笔记的横线")
    return dict(bar=image.color(w - 112, 6, w - 60, 18),
                sidebar=image.color(26, h - 145, 78, h - 92))


def rygel(image, entry):
    w, h = image.w, image.h
    require(w >= 410 and h >= 460 and image.ink(15, 12, 253, 76) > 50
            and image.ink(15, 70, 280, 175) > 68 and image.ink(7, h // 2 - 14, 140, h // 2 + 70) > 15,
            "缺少共享标题、媒体目录或网络标签")
    require(sum((c >> 8 & 255) < 230 for c in image.area(w - 72, 5, w - 10, 48)) > 30,
            "缺少共享开关")
    browse = image.color(w - 131, 122, w - 44, 177)
    require((browse >> 8 & 255) >= 235 and browse == image.color(w - 131, h - 153, w - 44, h - 97), "媒体和网络列表背景不同")
    return dict(window=image.color(1, 132, 10, h - 100), browse=browse)


def vlc(image, entry):
    w, h = image.w, image.h
    require(w >= 480 and h >= 310 and image.ink(4, 4, 423, 24) > 45, "缺少播放器菜单")
    require(image.color(8, 100, 74, h - 72) == 0 and image.color(w - 80, 100, w - 10, h - 72) == 0,
            "播放器画面被遮挡")
    cone = image.area(w // 2 - 65, h // 2 - 80, w // 2 + 65, h // 2 + 84)
    require(sum((c >> 16) > 190 and 80 < (c >> 8 & 255) < 199 and c & 255 < 70 for c in cone) > 70,
            "缺少播放器中心的交通锥")
    duration = image.ink(w - 52, h - 51, w - 3, h - 37, 1)
    require((duration > 55) == (entry == "file"), "播放器时长和入口不符")
    return dict(bar=image.color(w - 99, 5, w - 51, 19),
                window=image.color(w // 2 - 60, h - 26, w // 2 + 60, h - 5))


def editor(image, entry):
    w, h = image.w, image.h
    require(w >= 1380 and h >= 650, "曲线画布可能遮挡编辑区")
    require(image.color(35, 110, 142, 260) == 0xffffff and image.ink(145, 126, 888, 611, 4) > 60,
            "缺少曲线和控制点")
    require(image.ink(w - 350, 28, w - 248, 75) > 8 and image.ink(w - 350, 68, w - 75, 161) > 70
            and image.ink(w - 505, 273, w - 75, h - 20, 4) > 50, "时长、曲线代码或控制点编辑框不可见")
    return dict(window=image.color(36, 7, 326, 22), field=image.color(w - 225, 46, w - 114, 55))


def checklist(image, entry):
    w, h = image.w, image.h
    require(w >= 480 and h >= 340 and image.ink(14, 12, 90, 40) >= 20
            and image.ink(19, 49, 137, 82) >= 16 and sum((c >> 8 & 255) < 212 for c in image.area(w - 68, 47, w - 22, 86)) >= 6,
            "缺少清单标题、输入框或添加按钮")
    require(image.ink(w // 2 - 126, h // 2 - 4, w // 2 + 126, h // 2 + 85) >= 28
            or (image.ink(48, 87, 130, 148) >= 8 and image.ink(w - 85, 87, w - 16, 158) >= 12),
            "缺少清单空状态或可操作的任务")
    return dict(window=image.color(30, h - 77, w - 50, h - 28), field=image.color(159, 57, 334, 68))


def measure(path, app, entry, bounds):
    require((app, entry) in CASES, "入口与应用不符")
    image = Region(path, bounds)
    if app == "mediawriter":
        from .mediawriter import surfaces
        return surfaces(image, PALETTE)
    sample = {"xournalpp": xournal, "rygel-preferences": rygel, "vlc": vlc,
              "qmleasing-qt5": editor, "checklist": checklist}[app]
    measured = sample(image, entry)
    style = next((key for key, palette in PALETTE.items()
                  if all(near(palette[name], value) for name, value in measured.items())), None)
    return dict(measured=measured, style=style)
