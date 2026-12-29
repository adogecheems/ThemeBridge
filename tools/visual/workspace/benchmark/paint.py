# SPDX-License-Identifier: GPL-3.0-or-later
"""采集应用主窗口的绘制区间。只传递内存文件描述符，不在绘制回调中截图或落盘。"""
from contextlib import contextmanager
import os
import struct
import time


FD = "THEMEBRIDGE_WORKSPACE_FRAME_FD"
RECORD = struct.Struct("=5q")
FIELDS = ("pid", "xid", "startNs", "endNs", "previousWriteNs")
METHOD = {"gtk3": "gdk-frame-clock", "gtk4": "gdk-frame-clock", "libadwaita": "gdk-frame-clock",
          "qt5": "widgets-update", "qt6": "widgets-update",
          "quick": "quick-sync-render", "kirigami": "quick-sync-render"}


def record_gtk(app):
    """只记录主窗口时钟中经过 paint 的帧。更新、布局和绘制都可能落在区间内。"""
    fd = int(os.environ.pop(FD))
    if fd < 3:
        raise ValueError("没有可用的绘制采集通道或窗口")
    os.set_inheritable(fd, False)
    clock = app.window.get_frame_clock()
    xid = None
    pid, start, cost, painted = os.getpid(), 0, 0, False

    def begin(_clock):
        nonlocal start, painted, xid
        # 沿用实窗快照中的原生窗口号，等待第一个传输页，不向窗口发额外请求。
        if xid is None and app.previous and app.previous["page"] == "transfers":
            xid = app.previous["window"]["xid"]
        start, painted = time.monotonic_ns(), False

    def paint(_clock):
        nonlocal painted
        painted = True

    def finish(_clock):
        nonlocal cost
        end = time.monotonic_ns()
        if xid and painted and start:
            if os.write(fd, RECORD.pack(pid, xid, start, end, cost)) != RECORD.size:
                raise OSError("无法保存 GTK 帧记录")
            cost = time.monotonic_ns() - end

    clock.connect("before-paint", begin)
    clock.connect("paint", paint)
    # 在另行注册的 after 处理器发布实窗快照前结束计时。
    clock.connect("after-paint", finish)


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
    previous = first
    for index, frame in enumerate(trace["frames"]):
        if (set(frame) != set(FIELDS) or not all(type(v) is int for v in frame.values())
                or frame["pid"] != warm["pid"] or frame["xid"] != warm["window"]["xid"]
                or not previous <= frame["startNs"] < frame["endNs"] <= last
                or not 0 <= frame["previousWriteNs"] <= frame["startNs"] - previous
                or index == 0 and frame["previousWriteNs"] != 0):
            raise ValueError(f"应用第 {index+1} 帧的时序或主窗口身份不符")
        previous = frame["endNs"]
    previous = first
    for name in ("selection", "resize", "scroll"):
        phase = raw["phases"][name]
        origin = phase["originNs"]
        end = origin + phase["endNs"]
        if (type(origin) is not int or type(phase["endNs"]) is not int or not previous <= origin < end <= last
                or phase["state"]["window"]["xid"] != warm["window"]["xid"] or not phase["inputs"]):
            raise ValueError(f"{name} 绘制区间或窗口不符")
        previous = origin
        for event in phase["inputs"]:
            if (type(event["sentNs"]) is not int or type(event["releasedNs"]) is not int or
                    not previous <= origin + event["sentNs"] <= origin + event["releasedNs"] <= end):
                raise ValueError(f"{name} 输入时点不在采集区间内")
            previous = origin + event["releasedNs"]
        previous = end


def metrics(trace, phase):
    """只取本操作首次输入之后完整起止的帧，不把等待、跨阶段帧或前一帧写入计入绘制。"""
    start = phase["originNs"] + phase["inputs"][0]["sentNs"]
    end = phase["originNs"] + phase["endNs"]
    frames = [(i, row) for i, row in enumerate(trace["frames"]) if start <= row["startNs"] < row["endNs"] <= end]
    stops = [frame["endNs"] for _, frame in frames]
    return dict(frameIndices=[i for i, _ in frames],
                intervalsMs=[(b - a) / 1e6 for a, b in zip(stops, stops[1:])],
                repaintsMs=[(f["endNs"] - f["startNs"]) / 1e6 for _, f in frames])
