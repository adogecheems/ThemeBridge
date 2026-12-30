# SPDX-License-Identifier: GPL-3.0-or-later
"""Qt 两组隔离自测共用的滚轮取样。"""
import time

from .spec import validate


def wait_scroll(window, read, step, history, *, timeout):
    # 快照只在内容变化时发布。首个滚轮事件后可能多次读到相同的中间帧。
    # 与统一回放一样，必须连续静止 550 毫秒，期间每次读取都核对业务和对象。
    stable = since = None
    start = time.monotonic()

    def poll():
        nonlocal stable, since
        state = read()
        now = time.monotonic()
        if not state or not validate.matches(state, step["expect"], history, step["sample"]):
            stable = since = None
            return
        values = state["values"]
        if values.get("scrollMoving"):
            stable = since = None
            return
        if stable != state["seq"]:
            stable, since = state["seq"], now
            print(f"滚动候选 {round((now - start) * 1000)} ms，序号 {stable}，位置 {values['scroll']}", flush=True)
        if now - since >= .55:
            return state

    return window.wait(poll, timeout=timeout)


def scroll_history(history, current):
    positions = {name: (state["seq"], state["values"]["scroll"])
                 for name, state in history.items() if "scroll" in state["values"]}
    return f"历史滚动（序号，位置）{positions}，当前序号 {current['seq']}，位置 {current['values'].get('scroll')}"
