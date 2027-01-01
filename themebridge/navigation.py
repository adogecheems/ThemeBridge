# SPDX-License-Identifier: GPL-3.0-or-later
"""设置侧栏导航项。两种排列在同一主题内解析，不访问桌面或工具包。"""
from copy import deepcopy

from .navigation_states import FIELDS, STATES, resolve_states, validate_ink
from .rules import keys
from .visual import LAYOUT

BASE = "adwaita-1"
ORIENTATIONS = ("horizontal", "vertical")
# 所有长度为整数逻辑像素。值 0 可取消留白与普通描边，不能隐藏焦点。
COMMON = dict(inset=LAYOUT["navigationInset"], gap=LAYOUT["navigationSpacing"],
              iconSize=LAYOUT["iconSize"], minHeight=LAYOUT["navigationHeight"],
              minWidth=0, rowGap=LAYOUT["navigationGap"], focusWidth=LAYOUT["focusWidth"],
              focusInset=0, stroke=0, radius=6)
PROFILES = {
    "horizontal": dict(margin=0, paddingX=LAYOUT["navigationPadding"], paddingY=0),
    "vertical": dict(margin=LAYOUT["windowMargin"], paddingX=6, paddingY=6),
}
LENGTHS = (*COMMON, *PROFILES["horizontal"])


def _check_length(field, value, path):
    if isinstance(value, str) and value.startswith("@"):
        if value[1:] not in LENGTHS:
            raise ValueError(f"{path} 引用未知的 {value}，请引用同一导航项的尺寸字段")
        return
    minimum = int(field in ("minHeight", "iconSize", "focusWidth"))
    if type(value) is not int or not minimum <= value <= 4096:
        raise ValueError(f"{path} 应为 {minimum} 至 4096 的整数逻辑像素或 @字段名")


def _layer(item, path):
    node = item.get("controls", {}).get("navigation", {})
    keys(node, (), path, ("base", "states", *ORIENTATIONS, *LENGTHS))
    if node.get("base", BASE) != BASE:
        raise ValueError(f"{path}.base 未知，请使用 {BASE}")
    for field, value in node.items():
        if field in ORIENTATIONS:
            keys(value, (), f"{path}.{field}", LENGTHS)
            for name, length in value.items():
                _check_length(name, length, f"{path}.{field}.{name}")
        elif field in LENGTHS:
            _check_length(field, value, f"{path}.{field}")
    return node, path


def _lengths(orientation, layers):
    raw = COMMON | PROFILES[orientation]
    origins = {k: f"{BASE}.{orientation}.{k}" if k in PROFILES[orientation]
               else f"{BASE}.{k}" for k in raw}
    for layer, path in layers:
        for patch, prefix in ((layer, path), (layer.get(orientation, {}), path + "." + orientation)):
            for field in raw.keys() & patch.keys():
                raw[field] = patch[field]
                origins[field] = f"{prefix}.{field}"

    values, sources = {}, {}

    def visit(field, chain):
        if field in chain:
            trace = " → ".join((*chain, field))
            raise ValueError(f"{origins[field]} 循环引用 {trace}，请将其中一项改为整数")
        if field in values:
            return
        value = raw[field]
        sources[field] = [origins[field]]
        if isinstance(value, str):
            target = value[1:]
            visit(target, (*chain, field))
            sources[field].extend(sources[target])
            value = values[target]
        _check_length(field, value, origins[field])
        values[field] = value

    for name in LENGTHS:
        visit(name, ())
    return {"values": values, "sources": sources}


def resolve_navigation(defaults, variant, path):
    """共同声明先于本层排列覆盖，变体优先于默认层。引用指向本排列最终值。"""
    base = _layer(defaults, "defaults.controls.navigation")
    override = _layer(variant, path + ".controls.navigation")
    layers = (base, override)
    states = resolve_states(layers)
    return {key: _lengths(key, layers) | {"states": deepcopy(states)} for key in ORIENTATIONS}


def snapshot(navigation):
    """部署时只保留最终尺寸与逐状态覆盖，配色在外观切换后重新求值。"""
    states = navigation["horizontal"]["states"]
    return {key: dict(navigation[key]["values"]) for key in ORIENTATIONS} | {
        "states": {name: dict(row["values"]) for name, row in states.items() if row["values"]}}


def validate_snapshot(value, path="controls.navigation"):
    """快照不允许重新继承、引用尺寸、换序状态或附带来源路径。"""
    keys(value, (*ORIENTATIONS, "states"), path)
    for orientation in ORIENTATIONS:
        prefix = path + "." + orientation
        keys(value[orientation], LENGTHS, prefix)
        for name, length in value[orientation].items():
            if type(length) is not int:
                raise ValueError(f"{prefix}.{name} 应为已求值的整数逻辑像素")
            _check_length(name, length, prefix + "." + name)
    keys(value["states"], (), path + ".states", STATES)
    for state, patch in value["states"].items():
        prefix = f"{path}.states.{state}"
        keys(patch, (), prefix, FIELDS)
        if not patch:
            raise ValueError(f"{prefix} 请至少指定一个颜色字段")
        for field, color in patch.items():
            validate_ink(color, prefix + "." + field)
