# SPDX-License-Identifier: GPL-3.0-or-later
"""轮流命中导航项的四条边及边外相邻像素，核实指针真正进入和离开。"""
import math
import time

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


def verify(report):
    steps = {s["step"]: s for s in report["steps"]}
    network = steps["network"]
    scale = report["options"]["scale"]
    previous = network["state"]["seq"]
    events = iter(report.get("navigationHits", []))
    for key in TARGETS:
        obj = network["state"]["objects"][key]
        for edge, inside, pos in points(obj["rect"], scale):
            entry = next(events, None)
            px = [offset + math.floor(n * scale) for offset, n in zip(network["originPx"], pos)]
            if not entry or (entry.get("key"), entry.get("edge"), entry.get("pointPx")) != (key, edge, px):
                raise ValueError(f"{key} {edge} 命中位置或记录不符")
            if entry.get("hover") is not inside or type(entry.get("seq")) is not int or entry["seq"] <= previous:
                raise ValueError(f"{key} {edge} 缺少进入或移出反馈")
            previous = entry["seq"]
    if next(events, None) is not None or previous > steps["modify"]["input"]["beforeSeq"]:
        raise ValueError("额外的导航命中记录或操作时序不符")
