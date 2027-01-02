# SPDX-License-Identifier: GPL-3.0-or-later
"""为每一种外观编译一份供 GTK 和 Qt 后端共同读取的完整导航规则。"""
from math import floor

from .navigation import ORIENTATIONS, validate_snapshot
from .navigation_states import STATES, evaluate
from .visual import LAYOUT, NATIVE_METRICS, suggested_color


def layout_for(selected):
    height = selected["metrics"]["controlHeight"]
    layout = {name: LAYOUT[name] for name in ("actionPadding", "actionSpacing", "buttonSpacing", "indicatorSize")}
    # 页头使用主题工具条高度。分栏之间的留白已包含在两组导航自身的外距中。
    # 单个文本按钮的内距包含边线。固定标题行可以容纳大字号，超出仍允许自然增长。
    return dict(layout, version=2, controlHeight=height,
                barHeight=selected["metrics"]["barHeight"], columnSpacing=0,
                groupTitleHeight=LAYOUT["layoutSpacing"] * 3,
                comboWidth=LAYOUT["iconSize"] * 9, spinWidth=LAYOUT["iconSize"] * 8 + LAYOUT["largeSpacing"],
                # 步进区按图标和两侧留白分配，含内侧分隔线。增大行高时不挤压数字。
                spinStepWidth=LAYOUT["iconSize"] + 2 * LAYOUT["largeSpacing"] + 1,
                buttonPadding=LAYOUT["buttonPadding"] + 1, buttonPaddingY=LAYOUT["smallSpacing"],
                actionHeight=LAYOUT["actionHeight"] + height - NATIVE_METRICS["controlHeight"])


def settings_for_font(layout, logical_pixels):
    """由正文逻辑字号求表单下限，输入始终是未经字号调整的布局。"""
    if (logical_pixels is None or not 0 < logical_pixels < (2**31 - 1) // 2
            or "buttonPaddingY" not in layout):
        return dict(layout)
    line = floor(1.5 * logical_pixels + 0.5)
    height = max(layout["controlHeight"], line + 2 * layout["buttonPaddingY"])
    return dict(layout, controlHeight=height,
                actionHeight=layout["actionHeight"] + height - layout["controlHeight"])


def compile_settings(selected, accent, mode, high_contrast):
    """整页采用同一套已解析颜色和尺寸，布局单独查询保留旧字段。"""
    sizes = layout_for(selected)
    colors = selected["palette"][mode]
    metrics = selected["metrics"]
    if high_contrast:
        window, text = ("#ffffff", "#000000") if mode == "light" else ("#000000", "#ffffff")
        paint = dict(window=window, card=window, button=window, text=text, border=text,
                     accent=text, onAccent=window, stroke=2)
    else:
        primary = suggested_color(colors.get("accent", accent["fill"]))
        background = selected.get("controls", {}).get("button", {}).get("background", {})
        paint = dict(window=colors["window"], card=colors["base"], text=colors["text"],
                     button=background.get(mode, colors["button"]), border=colors["border"],
                     accent=primary, onAccent="#ffffff", stroke=1)
    paint.update(radius=metrics["radius"], cardRadius=metrics["cardRadius"])
    return dict(sizes, paint=paint)


def navigation_rows(selected):
    navigation = selected["controls"]["navigation"]
    # 源码解析带有逐字段出处，部署快照只含最终值。两种输入共用一个颜色求值器。
    if "states" in navigation:
        validate_snapshot(navigation)
        states = {}
        for name in STATES:
            patch = navigation["states"].get(name, {})
            states[name] = {"values": patch, "sources": {key: [] for key in patch}}
        navigation = {key: {"values": navigation[key], "states": states} for key in ORIENTATIONS}
    return navigation


def compile_navigation(selected, accent, mode, high_contrast):
    navigation = navigation_rows(selected)
    result = {"version": 2}
    colors = []
    for orientation in ORIENTATIONS:
        row = navigation[orientation]
        states = {state: evaluate(row, selected, accent, state, mode=mode,
                                  high_contrast=high_contrast)["values"] for state in STATES}
        colors.extend(states.values())
        result[orientation] = {"values": dict(row["values"]), "states": states}
    # 仅在每个状态的文字与图标都同色时复用旧数据格式。
    if all(paint["icon"] == paint["text"] for paint in colors):
        result["version"] = 1
        for paint in colors:
            del paint["icon"]
    return result
