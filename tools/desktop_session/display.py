# SPDX-License-Identifier: GPL-3.0-or-later
"""只连接本次 QEMU 的私有控制套接字。键盘操作固定，无法指定任意按键。"""
from collections import Counter
import json
import socket
import time

from .protocol import check, digest


def overview_shown(path):
    """核实空搜索框、英文提示和收藏栏轮廓，登录初期图标可能还没加载。"""
    import cairo
    frame = cairo.ImageSurface.create_from_png(str(path))
    check((frame.get_width(), frame.get_height()) == (1280, 800), "客体显示尺寸已改变")
    pixels = frame.get_data().cast("I")
    stride = frame.get_stride() // 4

    def channels(x, y):
        value = pixels[y * stride + x]
        return [(value >> shift) & 255 for shift in (0, 8, 16)]

    # 固定英文 1280×800 客体。分别核对搜索框与下方托盘四边相对周围的亮度。
    for x1, y1, x2, y2 in ((484, 60, 432, 60), (795, 60, 855, 60),
                           (640, 47, 640, 39), (640, 78, 640, 86),
                           (640, 691, 640, 679), (640, 785, 640, 797)):
        inside, outside = channels(x1, y1), channels(x2, y2)
        if not all(15 <= a - b <= 55 for a, b in zip(inside, outside)):
            return False
    # 命令退出后 Console 留下只读窗口，收藏栏增加一个图标。两侧必须同时对应同一种宽度。
    def tray_edge(inside, outside):
        return all(15 <= a - b <= 55 for a, b in zip(channels(inside, 706), channels(outside, 706)))

    if not any(tray_edge(left, outer) and tray_edge(1280 - left, 1280 - outer)
               for left, outer in ((442, 420), (402, 370))):
        return False
    # “Type to search”的左右端点和字间空白均须可见，排除空壳或已有查询。
    xs = [x for x in range(485, 767) if any((pixels[y * stride + x] >> 8 & 255) > 130
                                            for y in range(53, 73))]
    if not (68 <= len(xs) <= 84 and 495 <= xs[0] <= 499 and 596 <= xs[-1] <= 600):
        return False
    # 已经输入查询时，边缘会出现强调色。不要在上一次结果后追加文字。
    return all(abs(a - b) <= 5 for a, b in zip(channels(640, 45), channels(640, 48)))


def kde_target(path):
    """限定在当前 1280×800 英文 GNOME 测试镜像内，区分主程序和两个带后缀的搜索结果。"""
    import cairo
    frame = cairo.ImageSurface.create_from_png(str(path))
    check((frame.get_width(), frame.get_height()) == (1280, 800), "客体显示尺寸已改变")
    data, stride = frame.get_data(), frame.get_stride()
    targets = []
    for center in (464, 640, 816):
        xs = [x for x in range(center - 74, center + 74)
              if any(data[y * stride + x * 4] > 135 for y in range(211, 241))]
        check(xs, "GNOME 搜索缺少应用标题")
        width = xs[-1] - xs[0] + 1
        if 87 <= width <= 102:
            targets.append(center)
        else:
            check(105 <= width <= 130, "GNOME 搜索项与已标注的标题不符")
    check(len(targets) == 1, "无法唯一确定主应用")
    return targets[0], 160


def pointed(path, target, locate=None):
    """GNOME 搜索的默认项和指针悬停项均有高亮。另由客体确认点击时的指针坐标。"""
    import cairo
    check((locate or kde_target)(path) == target, "点击前搜索排序变化")
    frame = cairo.ImageSurface.create_from_png(str(path))
    pixels = frame.get_data().cast("I")
    stride = frame.get_stride() // 4
    x, y = target
    for dy in (-12, 0, 12):
        bg = pixels[(y + dy) * stride + 240] >> 8 & 255
        for dx in ((-48, 48) if locate is None else (-60, 60)):
            value = pixels[(y + dy) * stride + x + dx] >> 8 & 255
            if not 10 <= value - bg <= 60:
                return False
    return True


def window_sample(path):
    """拒绝壁纸和刚开始绘制的单色空窗。实际进程与菜单另行核对。"""
    import cairo
    frame = cairo.ImageSurface.create_from_png(str(path))
    check((frame.get_width(), frame.get_height()) == (1280, 800), "客体显示尺寸已改变")
    pixels = frame.get_data().cast("I")
    stride = frame.get_stride() // 4
    area = [pixels[y * stride + x] & 0xffffff
            for y in range(168, 672, 3) for x in range(256, 1024, 3)]
    # 检查浅色或深色应用表面。原有 Basic 样式的主区与侧栏可能完全同色。
    colors = Counter(area)
    surfaces = []
    for color, count in colors.most_common(10):
        channels = color >> 16, (color >> 8) & 255, color & 255
        if max(channels) - min(channels) < 45 and count > len(area) * .025:
            surfaces.append((color, count))
    if sum(n for _, n in surfaces) < len(area) * .45:
        return None
    base = surfaces[0][0] >> 8 & 255
    if sum(abs((rgb >> 8 & 255) - base) > 96 for rgb in area) < 40:
        return None
    # 侧栏的无设备提示和主区的下载卡片都需实际绘制，排除 Console 标题栏、空白页与半帧。
    for x1, x2, y1, y2 in ((163, 411, 211, 370), (500, 900, 278, 558)):
        region = [pixels[y * stride + x] >> 8 & 255
                  for y in range(y1, y2, 2) for x in range(x1, x2, 2)]
        common = Counter(region).most_common(1)[0][0]
        if sum(abs(value - common) > 32 for value in region) < 100:
            return None
    return area


def device_colors(path, bounds):
    """按设备页窗口边界分别核对侧栏上下、工具栏和主区域，保留原色。"""
    import cairo
    frame = cairo.ImageSurface.create_from_png(str(path))
    pixels = frame.get_data().cast("I")
    stride = frame.get_stride() // 4
    x, y, width, height = bounds

    def surface(fx, fy):
        cx, cy = x + round(width * fx), y + round(height * fy)
        area = Counter(pixels[row * stride + col] & 0xffffff
                       for row in range(cy - 8, cy + 8) for col in range(cx - 14, cx + 14))
        return area.most_common(1)[0][0]

    expected = dict(sidebar=0xeae4e9, lowerSide=0xeae4e9, bar=0xf9f4f7, window=0xfaf7fa)
    values = dict(sidebar=surface(.05, .22), lowerSide=surface(.05, .77),
                  bar=surface(.78, .08), window=surface(.75, .81))
    soft = all(abs(((value >> shift) & 255) - ((expected[key] >> shift) & 255)) <= 1
               for key, value in values.items() for shift in (16, 8, 0))
    return dict(measured={key: f"#{value:06x}" for key, value in values.items()}, matchesSoft=soft)


def steady(before, after):
    return bool(before and after and len(before) == len(after)
                and sum(a != b for a, b in zip(before, after)) < .01 * len(after))


class Display:
    def __init__(self, address, dest):
        self.dest = dest
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.socket.settimeout(10)
        deadline = time.monotonic() + 12
        while True:
            try:
                self.socket.connect(str(address))
                break
            except (FileNotFoundError, ConnectionRefusedError):
                if time.monotonic() >= deadline:
                    self.socket.close()
                    raise
                time.sleep(.1)
        self.stream = self.socket.makefile("rb")
        check("QMP" in json.loads(self.stream.readline()), "未连接到测试显示")
        self.send("qmp_capabilities")

    def close(self):
        self.stream.close()
        self.socket.close()

    def send(self, command, **args):
        self.socket.sendall(json.dumps(dict(execute=command, arguments=args)).encode() + b"\n")
        while True:
            line = self.stream.readline()
            check(line, "虚拟显示连接中断")
            item = json.loads(line)
            if "event" not in item:
                check("return" in item, f"虚拟显示请求失败 {item.get('error')}")
                return item["return"]

    def key(self, value):
        self.send("send-key", keys=[dict(type="qcode", data=value)], **{"hold-time": 60})
        time.sleep(.16)

    def shot(self, index, label):
        path = self.dest / f"{index:02}-{label}.png"
        self.send("screendump", filename=str(path), format="png")
        check(path.is_file() and path.stat().st_size > 1024, "未取得可用的桌面原图")
        return dict(name=path.name, sha256=digest(path))

    def move(self, x, y):
        axes = [dict(type="abs", data=dict(axis=axis, value=round(pos * 32767 / span)))
                for axis, pos, span in (("x", x, 1279), ("y", y, 799))]
        self.send("input-send-event", events=axes)

    def click_app(self, index, x, y, *, prefix="", locate=None):
        # 同一虚拟平板跨登录保留上次坐标。若搜索排序没变，直接重复绝对位置可能没有移动事件。
        for attempt in range(3):
            self.move(120 + 40 * attempt, 410 + 30 * attempt)
            time.sleep(.6)
            self.move(x, y)
            for _ in range(5):
                time.sleep(.8)
                point = self.shot(index, prefix + "point")
                if pointed(self.dest / point["name"], (x, y), locate):
                    break
            else:
                continue
            break
        else:
            raise ValueError("测试指针没有移到主程序")
        for pressed in (True, False):
            self.send("input-send-event", events=[dict(type="btn", data=dict(button="left", down=pressed))])
            time.sleep(.24)
        return point

    def search(self, index, *, prefix="", locate=None, query="kde connect"):
        # 元键在登录动画后有时未触发，在确认概览可见之前不要发送搜索词。
        time.sleep(.5 if prefix else 3)
        for attempt in range(3):
            if attempt:
                self.key("esc")
                time.sleep(1)
            view = self.shot(index, prefix + f"overview-{attempt}")
            if not overview_shown(self.dest / view["name"]):
                if attempt == 1:
                    self.move(120, 410)
                    time.sleep(.6)
                    self.move(26, 16)
                    time.sleep(.8)
                    for pressed in (True, False):
                        self.send("input-send-event", events=[
                            dict(type="btn", data=dict(button="left", down=pressed))])
                        time.sleep(.24)
                else:
                    self.key("meta_l")
            ready = False
            for _ in range(6):
                time.sleep(1)
                view = self.shot(index, prefix + f"overview-{attempt}")
                shown = overview_shown(self.dest / view["name"])
                if shown and ready:
                    break
                ready = shown
            else:
                continue
            for code in query:
                self.key("spc" if code == " " else code)
            for frame in range(12):
                time.sleep(1.2)
                menu = self.shot(index, prefix + "menu")
                try:
                    return menu, (locate or kde_target)(self.dest / menu["name"])
                except ValueError:
                    if attempt == 2 and frame == 11:
                        raise
        raise ValueError("未能打开 GNOME 概览并识别应用")

    def act(self, index, action):
        check(type(index) is int and 0 <= index < 6, "显示请求序号无效")
        if action == "menu":
            menu, target = self.search(index)
            point = self.click_app(index, *target)
            time.sleep(1.6)
            self.shot(index, "launch")
            return menu, point
        if action == "window":
            deadline = time.monotonic() + 35
            previous = None
            while time.monotonic() < deadline:
                time.sleep(.8)
                picture = self.shot(index, "window")
                sample = window_sample(self.dest / picture["name"])
                if steady(previous, sample):
                    return (picture,)
                previous = sample
            raise ValueError("未看到已经绘制内容的稳定分栏窗口")
        raise ValueError("未登记的桌面动作")
