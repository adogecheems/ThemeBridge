# SPDX-License-Identifier: GPL-3.0-or-later
"""核对隔离 X11 顶层、实际指针和一次悬停引起的局部变化。"""
import ctypes as c
import json
import shutil
import time

from ..contract import digest, write
from .images import Region, require
from .plan import SIZES, folder

# 固定版本及窗口尺寸下的控件命中点和原有取样区，均为单倍物理像素。
TARGETS = {
    "xournalpp": ((57, 47), (39, 29, 76, 66)),
    "rygel-preferences": ((536, 25), (512, 6, 572, 43)),
    "vlc": ((19, 603), (1, 584, 42, 619)),
}
MIN_CHANGED = 25
LIMIT_NS = 5_000_000_000
MAX_FRAMES = 8


def cursor(win):
    root, child = c.c_ulong(), c.c_ulong()
    rx, ry, wx, wy, mask = c.c_int(), c.c_int(), c.c_int(), c.c_int(), c.c_uint()
    ok = win.x.XQueryPointer(win.display, win.root, c.byref(root), c.byref(child),
                             c.byref(rx), c.byref(ry), c.byref(wx), c.byref(wy), c.byref(mask))
    require(ok and root.value == win.root, "读不到当前显示的指针")
    rect = win.attributes(win.xid)
    owners = win.property(win.xid, b"_NET_WM_PID")
    require(len(owners) == 1 and win.process.poll() is None, "目标进程无法确认或已退出")
    return dict(atNs=time.monotonic_ns(), pid=owners[0], xid=win.xid, child=child.value,
                point=[rx.value, ry.value], mask=mask.value, mapped=rect.map_state,
                bounds=[rect.x, rect.y, rect.width, rect.height])


def check_cursor(sample, app, pid, xid, *, initial=False):
    require(all(type(sample[key]) is int for key in ("atNs", "pid", "xid", "child", "mask", "mapped"))
            and 0 < sample["atNs"] and sample["mask"] >= 0 and sample["child"] >= 0
            and all(type(x) is int for x in sample["bounds"] + sample["point"]),
            "指针记录类型或时间不符")
    require(sample["xid"] == xid and sample["pid"] == pid and sample["mapped"] == 2
            and sample["bounds"] == [0, 0, *SIZES[app]], "悬停期间窗口、进程或边界改变")
    require(not sample["mask"] & 0x1f00, "悬停期间鼠标按键未松开")
    if initial:
        # 圆角窗口左上角可能露出根窗口。
        require(sample["point"] == [1, 1] and sample["child"] in (0, xid), "悬停前未移出目标或窗口被遮挡")
    else:
        require(sample["child"] == xid, "悬停点被其他窗口遮挡")
        require(sample["point"] == list(TARGETS[app][0]), "指针未命中指定控件")


def pixels(path, app):
    size = SIZES[app]
    image = Region(path, [0, 0, *size])
    require((image.image.get_width(), image.image.get_height()) == size, "悬停原图尺寸不符")
    return list(image.area(*TARGETS[app][1], 1))


def change_count(first, path, app):
    return sum(a != b for a, b in zip(first, pixels(path, app), strict=True))


def capture(win, dest, app):
    """只移动一次。保留首次稳定画面，后续只等待同一个窗口的同一范围。"""
    baseline = pixels(dest/"main.png", app)
    trace = dict(version=1, initial=cursor(win), frames=[])
    try:
        pid, xid = win.process.pid, win.xid
        check_cursor(trace["initial"], app, pid, xid, initial=True)
        start = trace["startNs"] = time.monotonic_ns()
        win.move(*TARGETS[app][0])
        trace["moved"] = cursor(win)
        check_cursor(trace["moved"], app, pid, xid)
        time.sleep(.24)
        for index in range(MAX_FRAMES):
            path = dest/f"hover-{index:02d}.png"
            frame = dict(before=cursor(win))
            trace["frames"].append(frame)
            check_cursor(frame["before"], app, pid, xid)
            win.capture(path, SIZES[app])
            frame["after"] = cursor(win)
            check_cursor(frame["after"], app, pid, xid)
            frame.update(sha256=digest(path), changedPixels=change_count(baseline, path, app))
            if (frame["changedPixels"] >= MIN_CHANGED or
                    frame["after"]["atNs"] - start >= LIMIT_NS or index + 1 == MAX_FRAMES):
                break
            time.sleep(.12)
        # 即使没有变化也保存末图。离线复核区分无反应、取帧超时和目标丢失。
        shutil.copyfile(path, dest/"active.png")
        return trace
    finally:
        write(dest/"hover.json", trace)


def audit(root, row):
    app, pid, xid = row["application"], row["pid"], row["xid"]
    dest = root/folder(row)
    trace = row["action"].get("hover")
    marker = dest/"hover.json"
    require(trace and not marker.is_symlink() and json.loads(marker.read_text()) == trace,
            "悬停证据缺失或与动作不符")
    require(type(trace["version"]) is int and trace["version"] == 1, "悬停记录版本不符")
    check_cursor(trace["initial"], app, pid, xid, initial=True)
    check_cursor(trace["moved"], app, pid, xid)
    frames = trace["frames"]
    start, previous = trace["startNs"], trace["moved"]["atNs"]
    require(type(start) is int and trace["initial"]["atNs"] < start < previous
            and isinstance(frames, list) and 1 <= len(frames) <= MAX_FRAMES, "悬停顺序或样本数量错误")
    expected = {f"hover-{i:02d}.png" for i in range(len(frames))}
    require({p.name for p in dest.glob("hover-*.png")} == expected, "悬停帧有缺失或未登记")
    baseline = pixels(dest/"main.png", app)
    for index, frame in enumerate(frames):
        path = dest/f"hover-{index:02d}.png"
        before, after = frame["before"], frame["after"]
        check_cursor(before, app, pid, xid)
        check_cursor(after, app, pid, xid)
        require(previous < before["atNs"] < after["atNs"], "悬停帧时序不符")
        previous = after["atNs"]
        require(not path.is_symlink() and digest(path) == frame["sha256"], "悬停原图摘要不符")
        count = change_count(baseline, path, app)
        require(type(frame["changedPixels"]) is int and frame["changedPixels"] == count, "悬停变化数量不符")
        if index + 1 < len(frames):
            require(count < MIN_CHANGED, "跳过了已有反馈的首帧")
    require(digest(dest/"active.png") == frames[-1]["sha256"], "末张原图与反馈证据不符")
    require(previous - start <= LIMIT_NS, "悬停取帧超时")
    require(count >= MIN_CHANGED, "指针已命中，目标控件没有可辨认的反馈")
    return dict(samples=len(frames), firstChanged=frames[0]["changedPixels"], elapsedNs=previous-start)
