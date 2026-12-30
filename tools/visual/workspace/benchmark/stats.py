# SPDX-License-Identifier: GPL-3.0-or-later
"""从单轮原始记录生成测量工具所需格式，单列窗口服务器观察量。"""
from math import ceil
from statistics import median

from ..measure.performance import summarize_batch
from .paint import metrics as paint_metrics, transition

ACTIONS = ("selection", "resize", "scroll")


def touched(event, window):
    x, y, w, h = window
    left, top, right, bottom = event["boundsPx"]
    return left < x + w and right > x and top < y + h and bottom > y


def updates(phase):
    return [event for event in phase["damage"] if touched(event, phase["windowPx"])]


def phase_metrics(phase):
    events = updates(phase)
    # X11 的 Time 是会回绕的 32 位毫秒数。接收时刻另用本机单调时钟。
    intervals = [(b["serverMs"] - a["serverMs"]) % (1 << 32) for a, b in zip(events, events[1:])]
    inputs = phase["inputs"]
    responses = []
    for index, item in enumerate(inputs):
        start = item["sentNs"]
        end = inputs[index + 1]["sentNs"] if index + 1 < len(inputs) else phase["endNs"]
        change = next((e for e in events if start <= e["firstNs"] < end), None)
        responses.append((change["firstNs"] - start) / 1e6 if change else None)
    valid = sorted(v for v in responses if v is not None)
    return dict(updateIntervalsMs=intervals, nextUpdateMs=responses,
                nextUpdateP95Ms=valid[ceil(.95 * len(valid)) - 1] if valid else None,
                unobserved=len(inputs) - len(valid))


def derive(raw):
    phases = raw["phases"]
    values = {name + "Ms": phases[name]["readyNs"] / 1e6 for name in ("cold", "warm")}
    values.update(idleBytes=raw["memory"]["idle"]["rssBytes"], peakBytes=raw["memory"]["end"]["highWaterBytes"])
    switch = phases["switch"]
    action = switch["inputs"][0]
    start, released = action["sentNs"], action["releasedNs"]
    changed = [event for event in switch["damage"] if event["firstNs"] >= start]
    feedback = [e for e in changed if touched(e, switch["beforePx"]) or touched(e, switch["windowPx"])]
    target = [e for e in changed if e["lastNs"] >= released and touched(e, switch["windowPx"])]
    values["feedbackMs"] = (feedback[0]["firstNs"] - start) / 1e6 if feedback else None
    values["completeMs"] = (target[-1]["lastNs"] - start) / 1e6 if target and switch["settled"] else None
    if "paint" in raw:
        values["windowUpdates"] = dict(feedbackMs=values["feedbackMs"], completeMs=values["completeMs"])
        values.update(transition(raw["paint"], switch))
    for name in ACTIONS:
        values[name] = phase_metrics(phases[name])
        if "paint" in raw:
            values[name].update(paint_metrics(raw["paint"], phases[name]))
    return values


def observation_summary(runs):
    batch = summarize_batch(runs)
    metrics = batch["metrics"]
    # XDamage 的更新间距不能当作实际呈现帧间距，输入到下一次更新也不是纯重绘耗时。
    period = 1000 / runs[0]["environment"]["refreshHz"]
    for name in ACTIONS:
        slow, latency = [], []
        for r in runs:
            intervals = r[name]["updateIntervalsMs"]
            slow.append(100 * sum(t > period for t in intervals) / len(intervals) if intervals else None)
            latency.append(r[name]["nextUpdateP95Ms"])
        for suffix, unit, values in (("slowUpdatesPercent", "%", slow), ("nextUpdateP95Ms", "ms", latency)):
            available = [v for v in values if v is not None]
            metrics[name + "." + suffix] = dict(unit=unit, values=values, proxy=True,
                                                 median=median(available) if available else None,
                                                 ready=len(available) == len(values) and len(values) >= 5)
    return metrics


def variation(first, second):
    result = {}
    for key, a in first.items():
        b = second[key]
        rate = a["unit"] == "%"
        limit = 1 if rate else 10
        change = None
        if a["ready"] and b["ready"] and (rate or a["median"]):
            delta = b["median"] - a["median"]
            change = delta if rate else 100 * delta / a["median"]
        result[key] = dict(change=change, unit="百分点" if rate else "%", limit=limit,
                           over=None if change is None else abs(change) > limit + 1e-10,
                           proxy=a.get("proxy", False))
    return result
