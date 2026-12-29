# SPDX-License-Identifier: GPL-3.0-or-later
"""从对象的窗口逻辑坐标分解留白，精确核对布局和事件。"""
from math import isfinite


def number(value):
    return type(value) in (int, float) and isfinite(value)


def vector(values, length):
    if (not isinstance(values, (tuple, list)) or len(values) != length
            or not all(number(v) for v in values)):
        raise ValueError(f"应有 {length} 个有限坐标，收到 {values}")
    return list(values)


def edges(rect):
    x, y, w, h = vector(rect, 4)
    if w <= 0 or h <= 0:
        raise ValueError(f"矩形尺寸必须为正，收到 {rect}")
    return x, y, x + w, y + h


def layout_metrics(obj, container=None, *, direction="ltr"):
    """分开量取容器至选区、选区至图文的四边距离。无法推出的量不返回。"""
    if direction not in ("ltr", "rtl", "vertical"):
        raise ValueError(f"未知图文排列 {direction}")
    result = {}
    names = ("left", "top", "right", "bottom")

    def insets(prefix, outer, inner):
        for name, a, b, sign in zip(names, outer, inner, (1, 1, -1, -1)):
            result[f"{prefix}.{name}"] = (b - a) * sign

    boxes = {}
    for name in ("rect", "icon", "text", "clip", "focusRect"):
        if obj.get(name) is not None:
            boxes[name] = edges(obj[name])
            for side, value in zip(names, boxes[name]):
                result[f"{name}.{side}"] = value
            result[f"{name}.width"], result[f"{name}.height"] = obj[name][2:]
    if obj.get("baseline") is not None:
        if not number(obj["baseline"]):
            raise ValueError("基线必须是逻辑坐标")
        result["baseline"] = obj["baseline"]
    if obj.get("hit") is not None:
        result["hit.x"], result["hit.y"] = vector(obj["hit"], 2)
    if container is not None and "rect" in boxes:
        insets("outer", edges(container), boxes["rect"])
    if "icon" in boxes and "text" in boxes:
        icon, text = boxes["icon"], boxes["text"]
        result["gap"] = {"ltr": text[0] - icon[2], "rtl": icon[0] - text[2],
                         "vertical": text[1] - icon[3]}[direction]
        content = (min(icon[0], text[0]), min(icon[1], text[1]),
                   max(icon[2], text[2]), max(icon[3], text[3]))
        if "rect" in boxes:
            insets("padding", boxes["rect"], content)
        if "focusRect" in boxes:
            insets("focusPadding", boxes["focusRect"], content)
    return result


def report(checks):
    if not checks:
        raise ValueError("缺少独立的预期检查项")
    statuses = {item["status"] for item in checks.values()}
    return {"status": "missing" if "missing" in statuses else
            "difference" if "difference" in statuses else "pass", "checks": checks}


def check_geometry(expected, actual):
    """实测逻辑坐标不设容差，缺项和偏差分别记录。"""
    checks = {}
    for name, wanted in expected.items():
        value = actual.get(name)
        if not number(wanted) or (value is not None and not number(value)):
            raise ValueError(f"{name} 必须为有限数值")
        checks[name] = {"expected": wanted, "actual": value,
                        "delta": None if value is None else value - wanted,
                        "status": "missing" if value is None else
                        "pass" if value == wanted else "difference"}
    return report(checks)


def check_edges(expected, physical, scale, *, reasons=None):
    """仅截图边缘可逐项解释取整或抗锯齿误差。保留物理像素和逻辑差。"""
    if not number(scale) or scale <= 0:
        raise ValueError("倍率必须为正")
    actual = {}
    for key in expected:
        value = physical.get(key)
        if value is not None:
            if type(value) is not int:
                raise ValueError(f"{key} 的物理像素必须是整数")
            actual[key] = value / scale
    checks = check_geometry(expected, actual)["checks"]
    for name, item in checks.items():
        item.update(physical=physical.get(name), scale=scale)
        reason = (reasons or {}).get(name)
        if reason is not None:
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError(f"{name} 缺少取整或抗锯齿说明")
            item["reason"] = reason
            if item["status"] == "difference" and abs(item["delta"]) <= 1:
                item["status"] = "explained"
    return report(checks)


def check_hits(expected, actual):
    """按采样标识核对真实事件坐标和接收对象。显式空目标表示未命中。"""
    checks = {}
    for name, wanted in expected.items():
        point = vector(wanted["hit"], 2)
        target = wanted["target"]
        observed = actual.get(name) or {}
        hit = observed.get("hit")
        delta = None
        if hit is not None:
            delta = [a - b for a, b in zip(vector(hit, 2), point)]
        if hit is None or "target" not in observed:
            status = "missing"
        elif any(delta) or observed["target"] != target:
            status = "difference"
        else:
            status = "pass"
        checks[name] = {"expected": wanted, "actual": actual.get(name),
                        "delta": delta, "status": status}
    return report(checks)
