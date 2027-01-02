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


SAMPLE_MS = 120
TRACE_MS = (24, 64, SAMPLE_MS, 240)


def _pixels(driver, previous, before, key, obj, scale, px, edge, events):
    # 输入回读后计时。只截目标原始区域；全部采完再编码，避免 PNG 操作干扰后续采集。
    start = time.monotonic_ns()
    trace = driver.options.get("navigationTrace")
    region = [round(value * scale) for value in obj["rect"]]
    frames = []
    xid = driver.display.xid
    for delay in TRACE_MS if trace else (SAMPLE_MS,):
        left = start + delay * 1_000_000 - time.monotonic_ns()
        if left > 0:
            time.sleep(left / 1e9)
        state = driver.read()
        observed = time.monotonic_ns()
        if (not state or state["seq"] < previous["seq"] or not state["active"]
                or state["page"] != before["page"] or state["window"] != before["window"]
                or state["values"] != before["values"] or state["objects"][key]["rect"] != obj["rect"]
                or xid != driver.display.xid):
            raise ValueError("命中取色期间窗口、目标或设置改变")
        image = driver.display.capture_frame(region_px=region)
        sample = dict(targetMs=delay, stateNs=observed-start, captureNs=driver.display.request_ns-start,
                      seq=state["seq"], hover="hover" in state["objects"][key]["states"],
                      colors=_background(image, scale))
        if "pointerPosition" in state:
            sample["pointerPosition"] = state["pointerPosition"]
        frames.append((sample, image))
    for sample, image in frames:
        delay = sample["targetMs"]
        suffix = "" if delay == SAMPLE_MS else f"-{delay}"
        path = driver.output / f"hit-{len(events):02}{suffix}.png"
        image.write_to_png(str(path))
        sample.update(screenshot=path.name, sha256=sha256(path.read_bytes()).hexdigest())
    # 固定用第 120 毫秒的记录判定，不因晚到的帧合格而将失败改判。
    event = dict(next(s for s, _ in frames if s["targetMs"] == SAMPLE_MS),
                 key=key, edge=edge, pointPx=px, before=previous["seq"])
    if trace:
        event["trace"] = [s for s, _ in frames]
    events.append(event)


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


def _verify_frame(sample, path, rect, scale, delay, last_ns):
    if (not isinstance(sample, dict) or sample.get("screenshot") != path.name
            or path.is_symlink() or not path.is_file()
            or sha256(path.read_bytes()).hexdigest() != sample.get("sha256")):
        raise ValueError(f"{path.name} 命中原图缺失或已更改")
    image = cairo.ImageSurface.create_from_png(str(path))
    if ([image.get_width(), image.get_height()] != [round(v*scale) for v in rect[2:]]
            or sample.get("colors") != _background(image, scale)):
        raise ValueError(f"{path.name} 命中原图尺寸或取色不符")
    if (type(sample.get("hover")) is not bool or type(sample.get("seq")) is not int
            or sample.get("targetMs") != delay or type(sample.get("stateNs")) is not int
            or type(sample.get("captureNs")) is not int
            or not max(last_ns, delay * 1_000_000) <= sample["stateNs"] <= sample["captureNs"]):
        raise ValueError(f"{path.name} 命中采集时点或状态无效")
    return sample["captureNs"]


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
                if output is None:
                    raise ValueError("命中复核需要原图目录")
                if type(entry.get("before")) is not int or entry["before"] < previous:
                    raise ValueError(f"{key} {edge} 快照顺序无效")
                samples = entry.get("trace", [entry])
                delays = TRACE_MS if report["options"].get("navigationTrace") else (SAMPLE_MS,)
                if (not isinstance(samples, list) or len(samples) != len(delays)
                        or ("trace" in entry) != bool(report["options"].get("navigationTrace"))):
                    raise ValueError(f"{key} {edge} 取样记录数量不符")
                last_ns, seq = 0, entry["before"]
                for sample, delay in zip(samples, delays):
                    suffix = "" if delay == SAMPLE_MS else f"-{delay}"
                    path = output / f"hit-{number:02}{suffix}.png"
                    last_ns = _verify_frame(sample, path, obj["rect"], scale, delay, last_ns)
                    if sample["seq"] < seq:
                        raise ValueError("快照序号回退")
                    seq = sample["seq"]
                    if delay == SAMPLE_MS and any(entry.get(k) != v for k, v in sample.items()):
                        raise ValueError("主取样记录与原帧不符")
                number += 1
                previous = seq
                continue
            elif entry.get("hover") is not inside or type(entry.get("seq")) is not int or entry["seq"] <= previous:
                raise ValueError(f"{key} {edge} 缺少进入或移出反馈")
            previous = entry["seq"]
    if next(events, None) is not None or previous > steps["modify"]["input"]["beforeSeq"]:
        raise ValueError("额外的导航命中记录或操作时序不符")
