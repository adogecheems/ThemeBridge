# SPDX-License-Identifier: GPL-3.0-or-later
"""重读英文 1280×800 GNOME 测试机的整屏原图。窗口坐标包含客户区标题栏。"""
from collections import Counter
from pathlib import Path
import re
from struct import pack

import cairo

from tools.desktop_session.app_plan import PERSONAL, TARGETS
from tools.desktop_session.protocol import check
from tools.takeover.applications import APPS, compatible, feedback, identify_app
from tools.takeover.contract import color_delta

# 粉色浅色、单倍缩放下独立标注的悬停底色，分别来自 TB-147 卡片和 TB-188 工具按钮。
_HOVER = {
    # 标准和海港来自单独的 X11 实窗，同色静止或错误的悬停颜色都不算响应。
    "kdeconnect-app": ("card", {"soft": 0xf0eff0, "enhanced": 0xf9e7ee,
                                "standard": 0xf8f8f9, PERSONAL: 0xeff4f9}),
    "qbittorrent": ("button", {"soft": 0xeae6ea, "enhanced": 0xe7d8e0,
                              "standard": 0xebebed, PERSONAL: 0xd9e3eb}),
}
_CENTERED = {"kdeconnect-app", "qbittorrent"}
_TRANSFER_TITLE = re.compile(r"qBittorrent Enhanced Edition v[0-9]+(?:\.[0-9]+){3}")
_TITLE_LIMIT = 14


class _TitleOffset(ValueError):
    """只在原有单窗位置判据失败时，才有必要寻找另一个独立窗口。"""

    def __init__(self, name, box, offset):
        super().__init__(f"{name} 标题位置异常")
        self.geometry = dict(component="title", box=box, offset=offset, limit=_TITLE_LIMIT,
                             passed=False, singleVerdict="pending", reason=str(self))


class _Frame:
    def __init__(self, path, bounds, reference=None):
        check(not path.is_symlink() and path.is_file(), f"缺少原图或使用了符号链接 {path.name}")
        check(isinstance(bounds, list) and len(bounds) == 4 and all(type(n) is int for n in bounds),
              "缺少窗口边界")
        x, y, w, h = bounds
        check(x >= 0 and y >= 32 and w >= 480 and h >= 300 and x + w <= 1280 and y + h <= 800,
              "窗口超出客体桌面")
        # 只接受固定显示的 8 位 RGB PNG。解析像素前拒绝尺寸不符的头和非完整文件。
        with path.open("rb") as stream:
            header = stream.read(26)
            png = b"\x89PNG\r\n\x1a\n" + pack(">I4sIIBB", 13, b"IHDR", 1280, 800, 8, 2)
            check(header == png, "整屏 PNG 格式不符")
            stream.seek(-12, 2)
            check(stream.read(12) == pack(">I4sI", 0, b"IEND", 0xae426082), "整屏 PNG 内容不完整")
            stream.seek(0)
            image = cairo.ImageSurface.create_from_png(stream)
        check((image.get_width(), image.get_height()) == (1280, 800)
              and image.get_format() == cairo.FORMAT_RGB24, "整屏原图的尺寸或透明度不符")
        data = image.get_data().cast("I")
        stride = image.get_stride() // 4
        self.w, self.h = w, h
        self.reference = reference
        self.panel = data[:32 * stride]
        self.rows = [data[j * stride + x:j * stride + x + w] for j in range(y, y + h)]
        # 通知可能只盖住标题栏。标题文字的笔画间隔恰好可与正文采样步长相同，
        # 在标题区逐像素检查连续性。正文沿用每 5 像素一次、连续 12 点的判据。
        for y in range(6, self.h - 10, 6):
            step = 1 if y < 36 else 5
            start = None
            for x in range(10, self.w - 10, step):
                pixel = self.rows[y][x]
                if pixel >> 8 & 255 < 115 and pixel >> 16 & 255 < 145:
                    if start is None:
                        start = x
                    check(x - start < 55, "窗口有连续暗块，可能被遮挡")
                else:
                    start = None

    def surface(self, name, x, y, w, h, *, step=3, coverage=.94):
        """每个矩形独立取众数，限制不属于该表面的样本占比。"""
        check(x >= 0 and y >= 0 and x + w <= self.w and y + h <= self.h and min(w, h) > 0,
              f"{name} 超出窗口")
        colors = Counter(pixel & 0xffffff for row in self.rows[y:y + h:step]
                         for pixel in row[x:x + w:step])
        value, n = colors.most_common(1)[0]
        check(n >= coverage * colors.total(), f"{name} 取样区不完整")
        return value

    def exposed(self, name, area, *colors):
        """在整个指定分区找不同于该表面的连续色块，包括两帧均出现的浅色遮挡。"""
        left, top, right, bottom = area
        for y in range(top, bottom - 24, 14):
            for x in range(left, right - 24, 14):
                pixel = self.rows[y][x]
                if pixel & 0xffffff in colors:
                    continue
                check(not all(value == pixel for row in self.rows[y:y + 25:6]
                              for value in row[x:x + 25:6]), f"{name} 有异色块或遮挡")

    def lines(self, x, y, w, h, *, threshold=144):
        """按深色文字在每行占用的宽度定位各行，容许点和下行笔画断开。"""
        lines = []
        for j, row in enumerate(self.rows[y:y + h], y):
            if sum((p >> 8 & 255) < threshold for p in row[x:x + w]) >= 6:
                if not lines or j - lines[-1][1] >= 4:
                    lines.append([j, j])
                else:
                    lines[-1][1] = j
        return lines

    def label(self, name, box, widths, *, spaced=False):
        """用前景轮廓宽高、覆盖和间隔核对固定英文标签，保留实际位置。"""
        x, y, w, h = box
        xs, ys = set(), set()
        n = 0
        for j, row in enumerate(self.rows[y:y + h], y):
            for i, pixel in enumerate(row[x:x + w], x):
                if pixel >> 8 & 255 < 144:
                    xs.add(i)
                    ys.add(j)
                    n += 1
        check(xs, f"未看到 {name}")
        width, height = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        check(widths[0] <= width <= widths[1] and 9 <= height <= 19
              and (.3 if spaced else .45) * width <= len(xs) <= .98 * width
              and (.065 if spaced else .09) <= n / (width * height) <= .58,
              f"{name} 文字轮廓不符")
        return [min(xs), min(ys), width, height]

    def title(self, name, widths):
        title = self.label(name, (90, 5, self.w - 180, 29), widths)
        offset = title[0] + title[2] // 2 - self.w // 2
        if self.reference is None:
            if abs(offset) > _TITLE_LIMIT:
                raise _TitleOffset(name, title, offset)
        else:
            check(abs(offset) > _TITLE_LIMIT, "两帧的标题位置偏差不一致")
            peer = self.reference.title(name, widths)
            self.comparison = _compare_frame(self, title, self.reference, peer)
        return title


def _compare_frame(frame, title, reference, peer):
    """只允许标题整体水平平移。用另一入口的对应帧核对整窗，保留偏移与字缘差值。"""
    check(frame.panel != reference.panel, "无法从桌面顶栏区分两次独立采集")
    check(title[1:] == peer[1:], "标题字框的高度、宽度或基线变化")
    x, r, width = title[0], peer[0], title[2]
    # 固定客体的 Qt 窗口右上角关闭图标。防止两张图的装饰同时被盖住。
    cross = (0xc3, 0xe7, 0x7e, 0x3c, 0x3c, 0x7e, 0xe7, 0xc3)
    mask = tuple(sum(((pixel >> 8 & 255) < 144) << n for n, pixel in enumerate(row[-28:-20]))
                 for row in frame.rows[16:24])
    check(mask == cross, "窗口关闭图标有缺损")
    changed = 0
    for y, (a, b) in enumerate(zip(frame.rows, reference.rows, strict=True)):
        if 5 <= y < 34:
            # 字框两侧带上抗锯齿边缘，框外整行要求与另一入口相同。
            check(a[x - 2:x + width + 2] == b[r - 2:r + width + 2], "标题字形或颜色不一致")
            check(a[:90] == b[:90] and a[-90:] == b[-90:] and a[90] == b[90]
                  and all(p == a[90] for row, left in ((a, x), (b, r))
                          for span in (row[90:left - 2], row[left + width + 2:-90]) for p in span),
                  "标题栏装饰或底色不一致")
            continue
        if a == b:
            continue
        check(y >= 39, "标题栏边缘不一致")
        for i, (p, q) in enumerate(zip(a, b, strict=True)):
            if p == q:
                continue
            # 仅允许字缘子像素抗锯齿的微差。二值前景、平坦背景和原有取色判据不变。
            check(color_delta(p, q) <= 3 and (p >> 8 & 255 < 144) == (q >> 8 & 255 < 144)
                  and 2 <= i < frame.w - 2 and y < frame.h - 2
                  and len({v >> 8 & 255 < 144 for line in frame.rows[y - 2:y + 3]
                           for v in line[i - 2:i + 3]}) == 2, "标题外出现内容、轮廓或背景差异")
            changed += 1
    return dict(box=title, referenceBox=peer, dx=x - r, edgePixels=changed)


def ready_for_input(path: Path, app: str, frame: list) -> bool:
    """只等待操作所需的内容出现，不据此判定布局、控件反馈或主题。"""
    try:
        screen = _Frame(path, frame)
        if app == "nautilus":
            # 七个样本的文件名均已出现。排除空目录、加载提示和误入搜索。
            lines = screen.lines(236, 88, 180, screen.h - 118)
            return len(lines) == 7 and all(6 <= end - start <= 24 for start, end in lines)
        if app == "kdeconnect-app":
            return (bool(screen.lines(40, 250, 205, 92))
                    and len(screen.lines(365, 246, 228, 191)) >= 3)
        if app == "qbittorrent":
            return (bool(screen.lines(9, 68, 26, 45, threshold=164))
                    and bool(screen.lines(230, 111, screen.w - 264, 83)))
        return False
    except (OSError, ValueError, cairo.Error):
        return False


def _devices(frame):
    check((frame.w, frame.h) == (992, 760), "设备页窗口尺寸变化")
    labels = dict(title=frame.title("KDE Connect", (104, 112)),
                  sidebar=frame.label("No devices found", (25, 273, 234, 42), (160, 174)),
                  heading=frame.label("No Device Selected", (420, 172, 440, 31), (177, 195)),
                  android=frame.label("KDE Connect Android App", (347, 248, 363, 36), (180, 203)),
                  store=frame.label("F-Droid", (352, 285, 210, 46), (45, 58)))
    # 柔和和染色的卡片行高不同，按实测标签中心定位。第二行不应随第一行变色。
    _, top, _, height = labels["store"]
    center = top + height // 2
    colors = dict(sidebar=frame.surface("上侧栏", 13, 103, 260, 64),
                  lowerSide=frame.surface("下侧栏", 13, 333, 260, 350),
                  bar=frame.surface("设备工具栏", 324, 50, 637, 23),
                  window=frame.surface("设备主区", 310, 540, 662, 190),
                  card=frame.surface("F-Droid", 478, center - 11, 391, 22),
                  nextCard=frame.surface("Play Store", 478, center + 40, 391, 20))
    frame.exposed("设备侧栏", (5, 86, 287, 326), colors["sidebar"])
    frame.exposed("设备下侧栏", (5, 333, 287, 704), colors["lowerSide"])
    frame.exposed("设备主区", (294, 86, frame.w - 4, 260), colors["window"])
    frame.exposed("下载区", (294, 260, frame.w - 4, 520), colors["window"], colors["card"], colors["nextCard"])
    frame.exposed("设备下方", (294, 520, frame.w - 4, frame.h - 4), colors["window"])
    return labels, colors


def _files(frame):
    check(frame.w >= 850 and frame.h >= 520, "文件列表未完全展开")
    labels = dict(title=frame.label("Files", (44, 5, 96, 35), (30, 39)),
                  folder=frame.label("archive", (365, 4, 136, 37), (49, 60)))
    colors = dict(sidebar=frame.surface("侧栏", 18, 461, 135, frame.h - 481),
                  browse=frame.surface("浏览区", 365, 276, 245, 178))
    for i in range(7):
        row = frame.label(f"{i} sample.txt", (235, 96 + 52 * i, 185, 35), (77, 91))
        labels[str(i)] = row
        if i < 3:
            key = ("first", "second", "third")[i]
            colors[key] = frame.surface(f"文件第 {i + 1} 行", 356, row[1] - 5, 249, 21)
    frame.exposed("文件侧栏", (5, 46, 178, frame.h - 8), colors["sidebar"])
    frame.exposed("文件选区", (181, 82, frame.w - 5, 246),
                  colors["browse"], colors["first"], colors["second"], colors["third"])
    frame.exposed("文件其余列表", (181, 246, frame.w - 5, frame.h - 45), colors["browse"])
    return labels, colors


def _transfers(frame):
    check(frame.w >= 840 and frame.h >= 535, "传输列表未完全展开")
    labels = dict(title=frame.title("qBittorrent Enhanced Edition", (312, 330)),
                  menu=frame.label("File 至 Help", (4, 39, 466, 28), (265, 452)))
    # 初始主题和接管后工具栏高度不同。先找左端添加图标，再检查其周围的背景。
    dots = [(x, y) for y in range(68, 115) for x in range(9, 34) if frame.rows[y][x] >> 8 & 255 < 164]
    check(90 <= len(dots) <= 390, "未看到添加种子按钮")
    xs, ys = zip(*dots)
    center = (min(ys) + max(ys)) // 2
    check(11 <= max(xs) - min(xs) <= 23 and 11 <= max(ys) - min(ys) <= 23, "添加种子图标不完整")
    labels["add"] = [min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1]
    labels["headers"] = frame.label("传输表头", (200, center + 21, frame.w - 218, 49),
                                    (400, frame.w - 218), spaced=True)
    labels["tabs"] = frame.label("传输详情标签", (210, frame.h - 62, 535, 31), (393, 535))
    colors = dict(sidebar=frame.surface("状态分类", 14, 210, 92, frame.h - 319, coverage=.45),
                  menu=frame.surface("菜单栏", frame.w - 346, 45, 314, 13),
                  bar=frame.surface("传输工具栏", 332, center - 14, 85, 1, step=1, coverage=.7),
                  button=frame.surface("添加种子", 7, center, 3, 1, step=1),
                  browse=frame.surface("传输列表", 245, 191, frame.w - 300, frame.h - 284))
    frame.exposed("传输列表", (211, 183, frame.w - 30, frame.h - 102), colors["browse"])
    frame.exposed("传输侧栏", (14, 209, 106, frame.h - 148), colors["sidebar"])
    return labels, colors


def _dialog(frame):
    """仅适用于测试机通过 sample.torrent 打开的添加窗口。"""
    check(frame.w >= 800 and frame.h >= 530, "种子对话框没有完整显示")
    title = frame.title("Test.pdf", (69, 76))
    # 固定客体的 Qt 标题字体。逐列核对 T 的横画、句点、p 的下行笔画和 df 的字形。
    x, y, width, height = title
    expected = (3, 3, 3, 12, 12, 12, 3, 3, 3, 1, 0, 4, 7, 8, 8, 8, 8, 8, 6, 1, 0, 0, 4, 6,
                8, 7, 7, 7, 6, 0, 0, 0, 3, 10, 11, 10, 5, 0, 0, 2, 3, 1, 0, 0, 12, 12, 11, 5,
                4, 5, 8, 6, 1, 0, 0, 4, 7, 8, 6, 4, 4, 12, 12, 11, 0, 0, 3, 11, 12, 12, 5, 3)
    ink = [sum((row[i] >> 8 & 255) < 144 for row in frame.rows[y:y + height]) for i in range(x, x + width)]
    check(height == 15 and width == len(expected) and sum(abs(a - b) for a, b in zip(ink, expected)) <= 5,
          "种子文件标题字形不符合 Test.pdf")
    # 控件增高后布局会随之改变，按实际行边界取样。
    fields = frame.lines(6, 43, 401, 62)
    buttons = frame.lines(5, frame.h - 64, 245, 60)
    check(fields and buttons, "种子文件缺少表单或底部操作")
    form = frame.label("Torrent Management Mode", (6, fields[0][0] - 2, 401, 19), (272, 373))
    save = frame.label("Save as .torrent file", (5, buttons[-1][0] - 2, 245, 19), (131, 199))
    # 右侧至少应有表头和一条文件记录。忽略图标与列截断，不能把空表格算作关联已打开。
    lines = [line for line in frame.lines(frame.w - 251, 77, 210, 114) if line[1] > 93]
    check(len(lines) == 2 and all(7 <= b - a <= 18 for a, b in lines), "种子文件列表缺少表头或文件")
    file_list = frame.surface("待添加文件列表", frame.w - 206, 242, 130, frame.h - 382)
    frame.exposed("种子文件列表", (frame.w - 231, 198, frame.w - 49, frame.h - 140), file_list)
    return dict(title=title, form=form, save=save, fileRows=lines, size=[frame.w, frame.h], browse=file_list)


def _identify(app, account, colors):
    style = identify_app(app, colors)
    if style or app == "nautilus":
        return style
    # 仅限固定 GNOME 客体。未接管的两个账号分别使用默认控件和 Fusion、Basic。
    if app == "kdeconnect-app" and account == "fresh":
        expected = dict(sidebar=0xeff0f1, lowerSide=0xeff0f1, bar=0xdee0e2, window=0xf7f7f8, card=0xffffff)
    elif app == "kdeconnect-app":
        expected = dict.fromkeys(("sidebar", "lowerSide", "bar", "window", "card"), 0xfaf9f8)
    else:
        expected = dict(sidebar=0xfaf9f8, menu=0xfaf9f8, bar=0xfefefe, button=0xfdfcfc, browse=0xfaf9f8)
    if all(color_delta(colors[k], v) <= 1 for k, v in expected.items()):
        return "native"
    return None


def _movement(app, original, active, labels):
    """变色须覆盖目标控件，且窗口其余部分稳定。允许状态栏独立刷新。"""
    w, h = original.w, original.h
    if app == "nautilus":
        rect, minimum = (196, 87, w - 20, 252), 60000
    elif app == "qbittorrent":
        _, top, _, height = labels["add"]
        center = top + height // 2
        rect, minimum = (2, center - 21, 45, center + 21), 280
    else:
        _, top, _, height = labels["store"]
        center = top + height // 2
        rect, minimum = (363, center - 34, 920, center + 34), 15000
    left, top, right, bottom = rect
    changed = outside = 0
    for y in range(4, h - (43 if app != "kdeconnect-app" else 5), 3):
        a, b = original.rows[y], active.rows[y]
        for x in range(4, w - 4, 3):
            if a[x] != b[x]:
                if left <= x < right and top <= y < bottom:
                    changed += 1
                else:
                    outside += 1
    check(outside < 180, "控件外出现大范围图像变化")
    return changed * 9 >= minimum


def _same_labels(labels, other):
    return (isinstance(other, dict) and labels.keys() == other.keys()
            and all(isinstance(other[k], list) and len(other[k]) == len(rect)
                    and all(type(b) is int and abs(a - b) <= 1 for a, b in zip(rect, other[k]))
                    for k, rect in labels.items()))


def _foreground(window, app):
    # 正式采集由 app_review 对照进程与原始串口，这里交叉核实每张图使用的标题和边界。
    if not any(window.get(key) is not None for key in ("before", "middle", "after", "dialogView", "cancel")):
        return
    title = "KDE Connect" if app == "kdeconnect-app" else "archive"
    if app == "qbittorrent":
        before = window.get("before")
        title = before.get("title") if isinstance(before, dict) else None
        check(isinstance(title, str) and _TRANSFER_TITLE.fullmatch(title), "传输主窗标题或版本不符")
    keys = ["before", "middle", "after"]
    if app == "qbittorrent" and window["entry"] == "file":
        keys.extend(("dialogView", "cancel"))
    for key in keys:
        dialog = key in ("dialogView", "cancel")
        view = window.get(key)
        check(isinstance(view, dict) and view.get("title") == ("Test.pdf" if dialog else title)
              and view.get("frame") == window["dialogFrame" if dialog else "frame"]
              and view.get("appId") == APPS[app].desktop + ".desktop",
              f"{key} 前台与图像的标题、应用或边界不符")


def _inspect(dest, window, data, reference=None):
    account, app, entry, phase = (window[k] for k in ("account", "application", "entry", "phase"))
    check(all(isinstance(s, str) for s in (account, app, entry, phase)), "窗口记录字段类型无效")
    check(account in ("fresh", "existing") and app in APPS and compatible(app, entry), "未登记的账号或入口")
    sessions = dict(before=0, restored=2, **dict.fromkeys(TARGETS, 1))
    check(phase in sessions and window["style"] == (phase if sessions[phase] == 1 else None), "目标变体与阶段不符")
    index = sessions[phase] + (3 if account == "existing" else 0)

    def read(label):
        expected = f"{index:02}-{phase}-{app}-{entry}-{label}.png"
        key = "image" if label == "main" else label
        check(window.get(key) == expected, f"{label} 原图与入口不符")
        peer = _Frame(dest / reference[key], reference["frame"]) if reference is not None else None
        return _Frame(dest / expected, window["dialogFrame" if label == "dialog" else "frame"], peer)

    data.update(application=app, entry=entry, account=account, phase=phase)
    _foreground(window, app)
    original, active = read("main"), read("active")
    extract = {"kdeconnect-app": _devices, "nautilus": _files, "qbittorrent": _transfers}[app]
    labels, first = extract(original)
    data.update(size=[original.w, original.h], labels=labels, main=first, observed=_identify(app, account, first))
    if app == "kdeconnect-app":
        check(color_delta(first["card"], first["nextCard"]) <= 1, "两行卡片底色不一致")
    current, last = extract(active)
    data.update(active=last)
    check(_same_labels(labels, current), "常态与交互图的内容位置不符")
    if reference is not None:
        a, b = original.comparison, active.comparison
        check(a["box"] == b["box"] == data["geometry"]["box"] and a["referenceBox"] == b["referenceBox"],
              "同一窗口标题在操作前后移动")
        data["geometry"].update(reference=reference["entry"], main=a, active=b)
    if (app, entry) == ("qbittorrent", "file"):
        data["dialog"] = _dialog(read("dialog"))
        check(color_delta(first["browse"], data["dialog"]["browse"]) <= 1, "种子对话框与传输列表颜色不符")
    else:
        check(window.get("dialog") is None and window.get("dialogFrame") is None, "入口有多余弹窗")
    data["feedback"] = _movement(app, original, active, labels) and feedback(app, first, last)
    if app in _HOVER and data["observed"] in TARGETS:
        key, expected = _HOVER[app]
        data["feedback"] &= color_delta(last[key], expected[data["observed"]]) <= 1


def _corroborate(dest, window, data, reference):
    """只供已核对串口、实例与入口的记录使用。另一入口必须独立通过单窗判据。"""
    check(window["phase"] in TARGETS and window["application"] in _CENTERED
          and {window["entry"], reference["entry"]} == {"menu", "terminal"},
          "仅交叉复核固定标题的受管主窗")
    check(all(window[key] and window[key] == reference[key] for key in (
        "account", "session", "manager", "application", "phase", "style", "frame")),
        "对照窗口的账号、登录、应用、阶段或边界不符")
    check(window["before"]["title"] == reference["before"]["title"], "交叉复核的主窗标题不一致")
    check(window["pid"] != reference["pid"] and window["ticks"] != reference["ticks"]
          and window["before"]["sequence"] != reference["before"]["sequence"]
          and (window["exited"] < reference["start"] or reference["exited"] < window["start"]),
          "两个入口没有独立的新实例和窗口")
    for row in (window, reference):
        check(row["issues"] == [], "另有未通过的入口或进程核验")
        for key in ("before", "middle", "after"):
            view = row[key]
            check(view["pid"] == row["pid"] and view["sequence"] == row["before"]["sequence"]
                  and view["focused"] is True and view["hidden"] is False and view["overview"] is False
                  and view["client"] == 0 and [view["sequence"], view["title"]] in view["windows"],
                  "两次操作缺少各自的 Wayland 前台窗口")
    peer = measure(dest, reference, None)
    check(peer["verdict"] == "effective", "另一个入口未独立通过单窗核验")
    _inspect(dest, window, data, reference)
    expected = peer["measured"]
    check(all(data[k] == expected[k] for k in ("main", "active", "size"))
          and dict(data["labels"], title=expected["labels"]["title"]) == expected["labels"],
          "两个入口的取色或非标题内容不一致")


def measure(dest: Path, window: dict, baseline: dict | None, *, reference: dict | None = None) -> dict:
    """只读原图。无法核实窗口或操作时保留原因，未通过的初始记录不能用作恢复对照。"""
    data = {}
    try:
        check(isinstance(window, dict), "窗口记录无效")
        try:
            _inspect(dest, window, data)
        except _TitleOffset as error:
            if reference is None:
                raise
            data["geometry"] = error.geometry
            _corroborate(dest, window, data, reference)
        phase, observed = data["phase"], data["observed"]
        if phase in TARGETS:
            if observed != phase:
                return dict(measured=dict(data, reason="实测色阶不符"), verdict="conflict")
            verdict = "effective"
        else:
            if observed != ("standard" if data["application"] == "nautilus" else "native"):
                return dict(measured=dict(data, reason="接管前或撤销后色阶与客体初始设置不符"), verdict="conflict")
            verdict = "baseline"
            if phase == "restored":
                check(isinstance(baseline, dict) and baseline.get("phase") == "before"
                      and baseline.get("feedback") is True and "reason" not in baseline
                      and all(baseline.get(k) == data[k] for k in ("application", "entry", "account")),
                      "缺少同账号、应用和入口的有效初始对照")
                if (any(data.get(k) != baseline.get(k) for k in ("main", "active", "dialog", "size"))
                        or not _same_labels(data["labels"], baseline.get("labels"))):
                    return dict(measured=dict(data, reason="恢复后色阶或布局与初始不同"), verdict="conflict")
                verdict = "restored"
        check(data["feedback"], "目标控件缺少预期交互反馈")
        return dict(measured=data, verdict=verdict)
    except (ValueError, KeyError, TypeError, OSError, cairo.Error) as error:
        return dict(measured=dict(data, reason=str(error)), verdict="pending")
