# SPDX-License-Identifier: GPL-3.0-or-later
"""只向 QEMU 私有虚拟显示发送预先登记的键鼠动作。"""
from functools import partial
import time

from .app_plan import valid_action
from .display import kde_target
from .protocol import check

QUERY = {"kdeconnect-app": "kde connect", "nautilus": "nautilus", "qbittorrent": "qbittorrent"}


def target(app, path):
    import cairo
    if app == "kdeconnect-app":
        return kde_target(path)
    frame = cairo.ImageSurface.create_from_png(str(path))
    check((frame.get_width(), frame.get_height()) == (1280, 800), "客体显示尺寸已改变")
    data, stride = frame.get_data(), frame.get_stride()
    xs = [x for x in range(250, 1030)
          if any(data[y * stride + x * 4] > 135 for y in range(211, 241))]
    lo, hi = (69, 80) if app == "qbittorrent" else (22, 40)
    check(xs and lo <= xs[-1] - xs[0] <= hi and abs(xs[0] + xs[-1] - 1280) <= 10,
          "缺少唯一的目标标题")
    return (640, 160)


def chord(display, *keys):
    display.send("send-key", keys=[dict(type="qcode", data=k) for k in keys], **{"hold-time": 80})
    time.sleep(.24)


def interact(display, index, action, data):
    valid_action(index, action, data)
    app, op = data["application"], data["operation"]
    if op == "menu":
        locate = partial(target, app)
        prefix = action.removesuffix("menu")
        shot, (x, y) = display.search(index, prefix=prefix, query=QUERY[app], locate=locate)
        point = display.click_app(index, x, y, prefix=prefix, locate=locate)
        return shot, point
    if op == "cycle":
        display.shot(index, action)
        chord(display, "alt", "grave_accent")
        return ()
    if op == "focus":
        source = display.shot(index, action)
        chord(display, "alt", "tab")
        return (source,)
    if op in ("folder", "retry"):
        display.shot(index, action)
        if op == "retry":
            display.key("esc")
            time.sleep(1)
        # 等待主目录初始化，防止首个快捷键丢失后将地址误输为搜索词。
        time.sleep(1.5)
        chord(display, "ctrl", "l")
        time.sleep(.7)
        for key in "/home/" + ("fresh" if index < 3 else "existing") + "/archive":
            display.key("slash" if key == "/" else key)
        display.key("ret")
        time.sleep(1)
        return ()
    if op == "cancel":
        display.key("esc")
        return ()
    if op == "exit":
        # 操作帧和光标位置已记录。下一窗口映射时，指针不应仍在上一窗口的悬停落点。
        display.move(12, 12)
        if app == "kdeconnect-app":
            chord(display, "alt", "f4")
        else:
            chord(display, "ctrl", "q")
        return ()
    if op == "active":
        if app == "nautilus":
            display.key("home")
            chord(display, "shift", "down")
        display.move(*hover_position(app, data["view"]["frame"]))
        return (feedback_frame(display, index, action, app, data["view"]["frame"]),)
    display.move(12, 12)
    if op == "dialog":
        time.sleep(.8)
        return (display.shot(index, action),)
    from .app_images import ready_for_input
    for attempt in range(12):
        time.sleep(.9)
        image = display.shot(index, action)
        path = display.dest / image["name"]
        if ready_for_input(path, app, data["view"]["frame"]):
            return (image,)
        path.rename(path.with_name(f"{path.stem}-loading-{attempt}.png"))
    raise ValueError("等待窗口内容超时 " + action)


def hover_position(app, frame):
    x, y, w, h = frame
    check(x >= 0 and y >= 0 and x + w <= 1280 and y + h <= 800 and w > 440 and h >= 300,
          "鼠标目标不在完整窗口中")
    dx, dy = {"kdeconnect-app": (w * .62, h * .41), "qbittorrent": (22, 91),
              "nautilus": (w * .63, 216)}[app]
    return round(x + dx), round(y + dy)


def feedback_frame(display, index, action, app, frame):
    """等待控件重绘。未见变化仍提交末帧，交由独立判据复核。"""
    import cairo
    from .app_images import ready_for_input
    x, y = hover_position(app, frame)

    def area(path):
        surface = cairo.ImageSurface.create_from_png(str(path))
        pixels = surface.get_data().cast("I")
        stride = surface.get_stride() // 4
        return [pixels[row * stride + col] for row in range(y - 12, y + 8)
                for col in range(x - 16, x + 16)]

    before = area(display.dest / f'{index:02}-{action.removesuffix("active")}main.png')
    for attempt in range(5):
        time.sleep(.55)
        image = display.shot(index, action)
        path = display.dest / image["name"]
        if attempt == 4 or (ready_for_input(path, app, frame)
                            and sum(a != b for a, b in zip(area(path), before)) > 32):
            return image
        path.rename(path.with_name(f"{path.stem}-wait-{attempt}.png"))
