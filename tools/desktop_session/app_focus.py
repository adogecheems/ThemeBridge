# SPDX-License-Identifier: GPL-3.0-or-later
"""等 GNOME 实际映射目标，任何切窗操作都必须另有前台实证。"""
import shlex
import time


def await_process(wait, instances, app):
    ids = wait(lambda: instances(app), f"{app} 未启动", timeout=80)
    if len(ids) != 1 or ids[0] <= 1:
        raise ValueError("未取得唯一应用进程")
    return ids[0]


def visible(window):
    return window.get("mapped") is True and window["hidden"] is False and window["client"] == 0


def foreground(view, pid, desktop):
    return (view and view.get("pid") == pid and view.get("appId") == desktop
            and visible(view) and view["focused"] is True and view["overview"] is False
            and 0 < view["since"] <= view["stamp"] - 1000000)


def console_command(args, ready, gate):
    """Bash 仍是应用的父进程。只有本次终端收到自己的进程号才会执行命令。"""
    return (f'test -t 0 && exec 9<>{shlex.quote(str(gate))} && echo $$ >{shlex.quote(str(ready))} '
            '&& read -r -t 90 -u 9 launch && [[ "$launch" == "$$" ]] || exit 125; '
            'exec 9>&-; ' + shlex.join(args) + '; exit $?')


def console_ready(view, pid, start):
    """要求新打开的 Console 已在前台，避免迟到的终端窗口覆盖应用。"""
    if (isinstance(view, dict) and type(view.get("sequence")) is int and view["sequence"] > 0
            and type(view.get("since")) is int and view["since"] >= start
            and type(view.get("stamp")) is int and foreground(view, pid, "org.gnome.Console.desktop")):
        return view


def candidate(view, pid, desktop):
    """只有明确看到唯一目标已映射、焦点仍在别的应用上，才考虑切窗。"""
    if (not view or not view.get("pid") or view["pid"] == pid or view["overview"]
            or not visible(view) or view["focused"] is not True):
        return None
    windows = [w for w in view["background"] if w["pid"] == pid and w["appId"] == desktop
               and visible(w) and w["focused"] is False and w["title"]
               and w["sequence"] > 0 and w["frame"][2] >= 480 and w["frame"][3] >= 300]
    return windows[0] if len(windows) == 1 else None


def mapped_dialog(view):
    """同一进程的种子弹窗有独立序号。没有映射证据时不切换。"""
    if view and view["title"].startswith("qBittorrent"):
        ids = [seq for seq, title in view["windows"]
               if title == "Test.pdf" and seq > 0 and seq != view["sequence"]]
        if len(ids) == 1:
            return ids[0]


def same_background(first, last, pid, desktop):
    target = candidate(first, pid, desktop)
    return (target and target == candidate(last, pid, desktop)
            and all(first[k] == last[k] for k in ("pid", "sequence", "appId", "since")))


def verify_switch(before, result, process, desktop, start):
    first, last = before["first"], before["last"]
    pid = process["pid"]
    if (before["process"] != process or result["process"] != process
            or not same_background(first, last, pid, desktop)):
        raise ValueError("切窗前目标未稳定映射，或进程发生变化")
    after = result["view"]
    if not (start // 10000 <= process["ticks"] <= first["stamp"] // 10000
            and start < first["stamp"] <= last["stamp"] - 1000000
            and last["stamp"] <= before["sent"] < result["ack"] <= after["stamp"]
            and before["sent"] - last["stamp"] < 2000000
            and before["sent"] <= after["since"]):
        raise ValueError("切窗与进程时间不符")
    target = candidate(last, pid, desktop)
    if not (foreground(after, pid, desktop)
            and all(after[k] == target[k] for k in ("sequence", "wmClass", "appId", "frame", "title"))):
        raise ValueError("切窗后未聚焦原目标窗口")


def acquire(wait, recent, identity, request, pid, desktop, start, clock=lambda: time.monotonic_ns() // 1000):
    """目标自行到达前台时不发送任何按键。超时不映射或切错窗口均为失败。"""
    first = None

    def ready():
        nonlocal first
        view = recent()
        if foreground(view, pid, desktop):
            return view, None
        if not candidate(view, pid, desktop) or view["stamp"] <= start:
            first = None
        elif not first or not same_background(first, view, pid, desktop):
            first = view
        elif view["stamp"] - first["stamp"] >= 1000000:
            return view, first

    view, background = wait(ready, "目标启动后未见稳定的已映射窗口", timeout=85)
    if not background:
        return view, None
    before = dict(first=background, last=view, process=identity(), sent=clock())
    if before["process"]["pid"] != pid or not 0 <= before["sent"] - view["stamp"] < 2000000:
        raise ValueError("切窗前证据过期或进程已变化")
    request("focus", view=before)
    ack = clock()

    def arrived():
        current = recent()
        if foreground(current, pid, desktop) and current["stamp"] >= ack:
            return current

    after = wait(arrived, "切窗后未取得已映射目标的前台", timeout=30)
    result = dict(view=after, ack=ack, process=identity())
    verify_switch(before, result, result["process"], desktop, start)
    return after, result
