# SPDX-License-Identifier: GPL-3.0-or-later
"""按运行计算慢帧率和重绘 P95，再按批次取中位数并复核超限。"""
from math import ceil, isclose
from statistics import median

from .geometry import number

_DIRECT = ("coldMs", "warmMs", "feedbackMs", "completeMs", "idleBytes", "peakBytes")
_ACTIONS = ("scroll", "resize", "selection")
_ENVIRONMENT = ("machine", "framework", "layout", "scenario", "renderer", "refreshHz",
                "font", "scale", "data", "actionCount")
_UNITS = {name: "ms" if name.endswith("Ms") else "B" for name in _DIRECT}
for _action in _ACTIONS:
    _UNITS[_action + ".slowPercent"] = "%"
    _UNITS[_action + ".repaintP95Ms"] = "ms"


def _positive(value):
    return number(value) and value > 0


def _measure(run):
    result = {}
    for name in _DIRECT:
        value = run.get(name)
        result[name] = value if _positive(value) else None
    for end, start in (("completeMs", "feedbackMs"), ("peakBytes", "idleBytes")):
        if result[end] and result[start] and result[end] < result[start]:
            raise ValueError(f"{run['id']} 的 {end} 小于 {start}")
    period = 1000 / run["environment"]["refreshHz"]
    for action in _ACTIONS:
        event = run.get(action) or {}
        frames = event.get("intervalsMs")
        paints = event.get("repaintsMs")
        result[action + ".slowPercent"] = (
            100 * sum(t > period for t in frames) / len(frames)
            if frames and all(map(_positive, frames)) else None)
        # 最近秩，先在单次运行内取样，避免长回放支配整批。
        result[action + ".repaintP95Ms"] = (
            sorted(paints)[ceil(len(paints) * 0.95) - 1]
            if paints and all(map(_positive, paints)) else None)
    return result


def _validate(runs):
    if not runs:
        raise ValueError("缺少性能运行记录")
    env = runs[0].get("environment") or {}
    for key in _ENVIRONMENT:
        if not env.get(key):
            raise ValueError(f"缺少性能环境字段 {key}")
    for key in ("refreshHz", "scale", "actionCount"):
        if not _positive(env[key]):
            raise ValueError(f"环境字段 {key} 必须为正")
    ids = set()
    for run in runs:
        if run.get("environment") != env:
            raise ValueError("不同环境的性能记录不可合并")
        if not run.get("id") or run["id"] in ids:
            raise ValueError("缺少或重复运行标识")
        ids.add(run["id"])
        if not run.get("version") or not number(run.get("load")) or run["load"] < 0:
            raise ValueError(f"{run['id']} 缺少有效版本或系统负载")


def summarize_batch(runs):
    """汇总同环境、同版的原始运行。缺值逐项标出，未满五次不出验收结论。"""
    _validate(runs)
    if len({run["version"] for run in runs}) != 1:
        raise ValueError("同批统计要求相同构建版本")
    measured = [_measure(run) for run in runs]
    metrics = {}
    for name, unit in _UNITS.items():
        values = [item[name] for item in measured]
        valid = [v for v in values if v is not None]
        metrics[name] = {"unit": unit, "values": values,
                         "median": median(valid) if valid else None,
                         "ready": len(valid) == len(runs) and len(valid) >= 5}
    return {"version": runs[0]["version"], "runs": runs, "metrics": metrics}


def _difference(reference, candidate, name, *, calibration=False):
    a, b = (batch["metrics"][name] for batch in (reference, candidate))
    old, new = a["median"], b["median"]
    rate = a["unit"] == "%"
    limit = 1 if rate else 10
    result = {"old": old, "new": new, "unit": a["unit"], "delta": None,
              "change": None, "changeUnit": "百分点" if rate else "%",
              "limit": limit, "over": None}
    if not a["ready"] or not b["ready"]:
        return result
    diff = new - old
    change = diff if rate else 100 * diff / old
    value = abs(change) if calibration else change
    result.update(delta=diff, change=change, over=value > limit and not isclose(value, limit, rel_tol=1e-12))
    return result


def assess_performance(old_a, old_b, comparison, repeat=None, *, precision_ok):
    """用旧版两批检查波动，核对交替运行的新旧版。超限须用独立批次确认。"""
    if type(precision_ok) is not bool:
        raise ValueError("须说明计量精度是否足够")
    _validate(old_a + old_b + comparison + (repeat or []))
    a, b = summarize_batch(old_a), summarize_batch(old_b)
    if a["version"] != b["version"]:
        raise ValueError("波动检查须使用同一旧版")
    batches = {"calibrationA": a, "calibrationB": b}
    candidate = None
    for label, runs in (("comparison", comparison), ("repeat", repeat)):
        if runs is None:
            continue
        versions = [run["version"] for run in runs]
        others = set(versions) - {a["version"]}
        if (a["version"] not in versions or len(others) != 1
                or any(x == y for x, y in zip(versions, versions[1:]))):
            raise ValueError("对照和复测须交替运行旧版与新版")
        version = others.pop()
        if candidate is not None and version != candidate:
            raise ValueError("复测与对照的新版不一致")
        candidate = version
        batches[label] = [summarize_batch([r for r in runs if r["version"] == v])
                          for v in (a["version"], version)]
        batches[label + "Order"] = [run["id"] for run in runs]

    checks = {}
    for name in _UNITS:
        calibration = _difference(a, b, name, calibration=True)
        first = _difference(*batches["comparison"], name)
        second = _difference(*batches["repeat"], name) if repeat is not None else None
        status = "pending"
        if not precision_ok:
            reason = "计量精度不足"
        elif calibration["over"] is None or first["over"] is None or (
                second is not None and second["over"] is None):
            reason = "缺测或有效运行不足五次"
        elif calibration["over"]:
            reason = "旧版波动超限"
        elif first["over"] and second is None:
            reason = "超限，需独立复测"
        elif second is not None and first["over"] != second["over"]:
            reason = "对照与复测结论不一致"
        elif first["over"]:
            status, reason = "fail", "独立复测确认超限"
        else:
            status, reason = "pass", "在预算内"
        checks[name] = {"status": status, "reason": reason, "calibration": calibration,
                        "comparison": first, "repeat": second}
    states = {item["status"] for item in checks.values()}
    return {"status": "fail" if "fail" in states else "pending" if "pending" in states else "pass",
            "precisionOk": precision_ok, "checks": checks, "batches": batches}
