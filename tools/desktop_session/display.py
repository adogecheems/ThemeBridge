# SPDX-License-Identifier: GPL-3.0-or-later
"""只连接本次 QEMU 的私有控制套接字。键盘操作固定，无法指定任意按键。"""
from collections import Counter
import json
import socket
import time

from .protocol import check, digest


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


def window_sample(path):
    """拒绝壁纸和刚开始绘制的单色空窗。实际进程与菜单另行核对。"""
    import cairo
    frame = cairo.ImageSurface.create_from_png(str(path))
    check((frame.get_width(), frame.get_height()) == (1280, 800), "客体显示尺寸已改变")
    pixels = frame.get_data().cast("I")
    stride = frame.get_stride() // 4
    area = [pixels[y * stride + x] & 0xffffff
            for y in range(168, 672, 3) for x in range(256, 1024, 3)]
    # 分栏窗口应已有两个大面积低彩度色块和可辨认的图标或文字。
    colors = Counter(area)
    surfaces = []
    for color, count in colors.most_common(10):
        channels = color >> 16, (color >> 8) & 255, color & 255
        if max(channels) - min(channels) < 45 and count > len(area) * .025:
            surfaces.append((color, count))
    if len(surfaces) < 2 or sum(n for _, n in surfaces) < len(area) * .45:
        return None
    base = surfaces[0][0] >> 8 & 255
    if sum(abs((rgb >> 8 & 255) - base) > 96 for rgb in area) < 40:
        return None
    return area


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

    def click_app(self, x, y):
        axes = [dict(type="abs", data=dict(axis=axis, value=round(pos * 32767 / span)))
                for axis, pos, span in (("x", x, 1279), ("y", y, 799))]
        self.send("input-send-event", events=axes)
        time.sleep(.35)
        for pressed in (True, False):
            self.send("input-send-event", events=[dict(type="btn", data=dict(button="left", down=pressed))])
            time.sleep(.1)

    def act(self, index, action):
        check(type(index) is int and 0 <= index < 6, "显示请求序号无效")
        if action == "menu":
            time.sleep(1.2)
            self.key("esc")
            time.sleep(.5)
            self.key("meta_l")
            time.sleep(1)
            for code in "kde connect":
                self.key("spc" if code == " " else code)
            time.sleep(2)
            menu = self.shot(index, "menu")
            self.click_app(*kde_target(self.dest / menu["name"]))
            return menu
        if action == "window":
            deadline = time.monotonic() + 35
            previous = None
            while time.monotonic() < deadline:
                time.sleep(.8)
                picture = self.shot(index, "window")
                sample = window_sample(self.dest / picture["name"])
                if steady(previous, sample):
                    return picture
                previous = sample
            raise ValueError("未看到已经绘制内容的稳定分栏窗口")
        raise ValueError("未登记的桌面动作")
