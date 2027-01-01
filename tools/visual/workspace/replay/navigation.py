# SPDX-License-Identifier: GPL-3.0-or-later
"""轮流命中导航项的四条边及边外相邻像素，核实指针真正进入和离开。"""
from hashlib import sha256
import math
import sys
import time

import cairo

from .display import hit_point

TARGETS = ("nav.general", "stacked.general")


def points(rect, scale):
    x, y, width, height = rect
    unit = 1 / scale
    mid_x, mid_y = x + width / 2, y + height / 2
    for edge, ix, iy, dx, dy in (
            ("left", x, mid_y, -unit, 0), ("right", x + width - unit, mid_y, unit, 0),
            ("top", mid_x, y, 0, -unit), ("bottom", mid_x, y + height - unit, 0, unit)):
        yield edge, True, [ix, iy]
        yield edge, False, [ix + dx, iy + dy]


def _region(image, rect, scale):
    # 逐行复制原始像素，避免二次绘制、插值或图像缩放。
    x, y, w, h = [round(v * scale) for v in rect]
    if x < 0 or y < 0 or min(w, h) <= 0 or x+w > image.get_width() or y+h > image.get_height():
        raise ValueError("导航范围超出窗口")
    data, stride = image.get_data(), image.get_stride()
    pixels = bytearray()
    for row in range(y, y+h):
        start = row * stride + x * 4
        pixels.extend(data[start:start+w*4])
    return cairo.ImageSurface.create_for_data(pixels, cairo.FORMAT_RGB24, w, h)


def _background(image, scale):
    # 取样点在左右内距中，避开文字、图标、圆角与焦点线。
    data = image.get_data()
    start = image.get_height() // 2 * image.get_stride()
    colors = []
    for x in (4 * scale, image.get_width() - 4 * scale - 1):
        offset = start + 4 * x
        value = int.from_bytes(data[offset:offset+4], sys.byteorder)
        colors.append(f"#{value & 0xffffff:06x}")
    return colors


def _pixels(driver, previous, before, key, obj, scale, px, edge, events):
    # 固定等待一帧以上，无论是否正确都保存同一时点的快照和原图，不重试挑帧。
    time.sleep(.12)
    state = driver.read()
    if (not state or state["seq"] < previous["seq"] or not state["active"]
            or state["page"] != before["page"] or state["window"] != before["window"]
            or state["values"] != before["values"] or state["objects"][key]["rect"] != obj["rect"]):
        raise ValueError("命中取色期间窗口、目标或设置改变")
    image = _region(driver.display.capture_frame(), obj["rect"], scale)
    path = driver.output / f"hit-{len(events):02}.png"
    image.write_to_png(str(path))
    events.append(dict(key=key, edge=edge, pointPx=px, seq=state["seq"], before=previous["seq"],
                       hover="hover" in state["objects"][key]["states"], colors=_background(image, scale),
                       screenshot=path.name, sha256=sha256(path.read_bytes()).hexdigest()))


def probe(driver):
    before = driver.history["network"]
    scale = driver.options["scale"]
    display = driver.display
    events = []
    driver.report["navigationHits"] = events
    for key in TARGETS:
        obj = before["objects"][key]
        for edge, inside, pos in points(obj["rect"], scale):
            # 边外点也必须属于同一个窗口。边内点需在裁切后的可见区中。
            target = dict(obj, hit=pos) if inside else dict(hit=pos)
            hit_point(target, before["window"])
            previous = driver.read()
            if not previous or not previous["active"]:
                raise ValueError("核对导航命中前窗口未激活")
            px = display.move_to(target, previous["window"])
            if driver.options["navigationProbe"] == "pixels":
                _pixels(driver, previous, before, key, obj, scale, px, edge, events)
                continue
            deadline = time.monotonic() + 1.5
            while True:
                state = driver.read()
                if state and state["seq"] > previous["seq"]:
                    row = state["objects"][key]
                    hover = "hover" in row["states"]
                    if hover == inside:
                        if (state["page"] != before["page"] or state["window"] != before["window"]
                                or not state["active"] or row["rect"] != obj["rect"]
                                or state["values"] != before["values"]):
                            raise ValueError(f"{key} 复核期间目标或设置改变")
                        events.append(dict(key=key, edge=edge, hover=hover, pointPx=px, seq=state["seq"]))
                        break
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"{key} {edge} 边界未收到预期的指针反馈 {pos}")
                time.sleep(.01)


def verify(report, output=None):
    steps = {s["step"]: s for s in report["steps"]}
    network = steps["network"]
    scale = report["options"]["scale"]
    previous = network["state"]["seq"]
    events = iter(report.get("navigationHits", []))
    number = 0
    for key in TARGETS:
        obj = network["state"]["objects"][key]
        for edge, inside, pos in points(obj["rect"], scale):
            entry = next(events, None)
            px = [offset + math.floor(n * scale) for offset, n in zip(network["originPx"], pos)]
            if not entry or (entry.get("key"), entry.get("edge"), entry.get("pointPx")) != (key, edge, px):
                raise ValueError(f"{key} {edge} 命中位置或记录不符")
            if report["options"].get("navigationProbe") == "pixels":
                path = output / f"hit-{number:02}.png"
                number += 1
                if (entry.get("screenshot") != path.name or not path.is_file()
                        or sha256(path.read_bytes()).hexdigest() != entry.get("sha256")):
                    raise ValueError(f"{key} {edge} 原图缺失或已更改")
                image = cairo.ImageSurface.create_from_png(str(path))
                if ([image.get_width(), image.get_height()] != [round(v*scale) for v in obj["rect"][2:]]
                        or entry.get("colors") != _background(image, scale)):
                    raise ValueError(f"{key} {edge} 原图尺寸或取色不符")
                if (type(entry.get("hover")) is not bool or type(entry.get("seq")) is not int
                        or type(entry.get("before")) is not int or not previous <= entry["before"] <= entry["seq"]):
                    raise ValueError(f"{key} {edge} 快照时序或悬停字段无效")
            elif entry.get("hover") is not inside or type(entry.get("seq")) is not int or entry["seq"] <= previous:
                raise ValueError(f"{key} {edge} 缺少进入或移出反馈")
            previous = entry["seq"]
    if next(events, None) is not None or previous > steps["modify"]["input"]["beforeSeq"]:
        raise ValueError("额外的导航命中记录或操作时序不符")
