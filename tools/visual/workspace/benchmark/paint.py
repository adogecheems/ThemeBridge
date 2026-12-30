# SPDX-License-Identifier: GPL-3.0-or-later
"""采集应用主窗口和独立设置窗口的绘制区间。只传递内存文件描述符，不在绘制回调中截图或落盘。"""
from contextlib import contextmanager
from math import floor
import os
import struct
import time


FD = "THEMEBRIDGE_WORKSPACE_FRAME_FD"
SWITCH_HOLD_NS = 20_000_000
RECORD = struct.Struct("=5q")
FIELDS = ("pid", "xid", "startNs", "endNs", "previousWriteNs")
METHOD = {"gtk3": "gdk-frame-clock-v2", "gtk4": "gdk-frame-clock-v2", "libadwaita": "gdk-frame-clock-v2",
          "qt5": "widgets-update-v2", "qt6": "widgets-update-v2",
          "quick": "quick-sync-render-v2", "kirigami": "quick-sync-render-v2"}


def record_gtk(app):
    """在独立的帧时钟上分别记录传输主窗和传统布局首选项。"""
    fd = int(os.environ.pop(FD))
    if fd < 3:
        raise ValueError("没有可用的绘制采集通道或窗口")
    os.set_inheritable(fd, False)
    pid = os.getpid()
    observed = set()

    def attach(window):
        surface = window.get_surface() if hasattr(window, "get_surface") else window.get_window()
        xid = surface.get_xid()
        if xid in observed:
            return
        observed.add(xid)
        clock = window.get_frame_clock()
        start, cost, painted = 0, 0, False

        def begin(_clock):
            nonlocal start, painted
            start, painted = time.monotonic_ns(), False

        def paint(_clock):
            nonlocal painted
            painted = True

        def finish(_clock):
            nonlocal cost
            end = time.monotonic_ns()
            if painted and start:
                if os.write(fd, RECORD.pack(pid, xid, start, end, cost)) != RECORD.size:
                    raise OSError("无法保存 GTK 帧记录")
                cost = time.monotonic_ns() - end

        clock.connect("before-paint", begin)
        clock.connect("paint", paint)
        # 在另行注册的 after 处理器发布实窗快照前结束计时。
        clock.connect("after-paint", finish)

    attach(app.window)
    app.measure_settings = attach


def decode(data):
    if not data or len(data) % RECORD.size:
        raise ValueError("缺少完整的应用绘制记录")
    return [dict(zip(FIELDS, row)) for row in RECORD.iter_unpack(data)]


@contextmanager
def channel(env, method, raw):
    env = dict(env)
    env.pop(FD, None)
    if not method:
        yield env, ()
        return
    fd = os.memfd_create("workspace-paint")
    try:
        if fd < 3:
            raise ValueError("绘制通道占用了标准输入输出")
        env[FD] = str(fd)
        start = time.monotonic_ns()
        yield env, (fd,)
        end = time.monotonic_ns()
        size = os.fstat(fd).st_size
        if size > 100000 * RECORD.size:
            raise ValueError("应用绘制记录过多")
        contents = os.pread(fd, size, 0)
        if len(contents) != size:
            raise ValueError("应用绘制记录未能完整读取")
        raw["paint"] = dict(method=method, openedNs=start, closedNs=end, frames=decode(contents))
    finally:
        os.close(fd)


def check(raw, method):
    trace = raw.get("paint")
    if method is None:
        if "paint" in raw:
            raise ValueError("原计划未启用绘制采集")
        return
    warm = raw["phases"]["warm"]["state"]
    if (not trace or not trace["frames"] or trace["method"] != method
            or method != METHOD[warm["framework"]]):
        raise ValueError("应用绘制采集方式或记录与计划不符")
    first, last = trace["openedNs"], trace["closedNs"]
    if type(first) is not int or type(last) is not int or not 0 < first < last:
        raise ValueError("应用绘制采集时钟无效")
    main = warm["window"]["xid"]
    switch = raw["phases"]["switch"]
    settings = switch["state"]["window"]["xid"]
    if (type(main) is not int or type(settings) is not int or min(main, settings) <= 0
            or (main != settings) != (warm["layout"] == "classic")):
        raise ValueError("首选项与主窗口的绘制归属不符")
    previous = first
    for name in ("selection", "resize", "scroll", "switch"):
        phase = raw["phases"][name]
        origin = phase["originNs"]
        end = origin + phase["endNs"]
        if (type(origin) is not int or type(phase["endNs"]) is not int or not previous <= origin < end <= last
                or name != "switch" and phase["state"]["window"]["xid"] != main or not phase["inputs"]):
            raise ValueError(f"{name} 绘制区间或窗口不符")
        previous = origin
        for event in phase["inputs"]:
            if (type(event["sentNs"]) is not int or type(event["releasedNs"]) is not int or
                    not previous <= origin + event["sentNs"] <= origin + event["releasedNs"] <= end):
                raise ValueError(f"{name} 输入时点不在采集区间内")
            previous = origin + event["releasedNs"]
        previous = end
    check_switch(raw["phases"]["scroll"], switch)
    earliest = switch["originNs"] + switch["inputs"][0]["releaseSentNs"]
    stops = {}
    for index, frame in enumerate(trace["frames"]):
        xid = frame["xid"]
        previous = stops.get(xid, first)
        if (set(frame) != set(FIELDS) or not all(type(v) is int for v in frame.values())
                or frame["pid"] != warm["pid"] or xid not in (main, settings)
                or xid != main and frame["startNs"] < earliest
                or not previous <= frame["startNs"] < frame["endNs"] <= last
                or not 0 <= frame["previousWriteNs"] <= frame["startNs"] - previous
                or xid not in stops and frame["previousWriteNs"] != 0):
            raise ValueError(f"应用第 {index+1} 帧的时序或窗口身份不符")
        stops[xid] = frame["endNs"]


def check_switch(scroll, switch):
    from ..replay.display import hit_point
    if len(switch["inputs"]) != 1 or switch["beforePx"] != scroll["windowPx"]:
        raise ValueError("切换输入次数或来源窗口不符")
    state = scroll["state"]
    window = state["window"]
    event = switch["inputs"][0]
    hit = hit_point(state["objects"]["preferences"], window)
    point = [offset + floor(n * window["scale"]) for n, offset in zip(hit, scroll["windowPx"])]
    if (event.get("target") != "preferences" or event.get("pointPx") != point
            or type(event.get("releaseSentNs")) is not int or type(switch.get("matchedNs")) is not int
            or not event["sentNs"] + SWITCH_HOLD_NS <= event["releaseSentNs"] <= event["releasedNs"]
            <= switch["matchedNs"] <= switch["endNs"]
            or type(switch["settled"]) is not bool or not switch["state"]["active"]
            or switch["state"]["page"] != "preferences"
            or not {"nav.general", "nav.network", "cancel"} <= switch["state"]["objects"].keys()):
        raise ValueError("切换入口、操作时点或目标页面不符")


def transition(trace, phase):
    """取主窗或目标窗的第一帧，终点仅取松开后目标窗口在稳定前的最后一次绘制。"""
    origin = phase["originNs"]
    event = phase["inputs"][0]
    start = origin + event["sentNs"]
    release = origin + event["releaseSentNs"]
    end = origin + phase["endNs"]
    xid = phase["state"]["window"]["xid"]
    frames = [(f["endNs"], i) for i, f in enumerate(trace["frames"])
              if start <= f["startNs"] < f["endNs"] <= end]
    targets = [(stop, i) for stop, i in frames
               if trace["frames"][i]["xid"] == xid and trace["frames"][i]["startNs"] >= release]
    feedback, first = min(frames, default=(None, None))
    complete, final = max(targets) if phase["settled"] and targets else (None, None)
    return dict(feedbackMs=(feedback - start) / 1e6 if feedback else None,
                completeMs=(complete - start) / 1e6 if complete else None,
                switchFrames=dict(feedback=first, complete=final))


def metrics(trace, phase):
    """只取本操作首次输入之后完整起止的帧，不把等待、跨阶段帧或前一帧写入计入绘制。"""
    start = phase["originNs"] + phase["inputs"][0]["sentNs"]
    end = phase["originNs"] + phase["endNs"]
    frames = [(i, row) for i, row in enumerate(trace["frames"]) if start <= row["startNs"] < row["endNs"] <= end]
    stops = [frame["endNs"] for _, frame in frames]
    return dict(frameIndices=[i for i, _ in frames],
                intervalsMs=[(b - a) / 1e6 for a, b in zip(stops, stops[1:])],
                repaintsMs=[(f["endNs"] - f["startNs"]) / 1e6 for _, f in frames])
