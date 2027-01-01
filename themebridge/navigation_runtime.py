# SPDX-License-Identifier: GPL-3.0-or-later
"""为每一种外观编译一份供 GTK 和 Qt 后端共同读取的完整导航规则。"""
from .navigation import ORIENTATIONS
from .navigation_states import STATES, evaluate
from .visual import LAYOUT, NATIVE_METRICS


def layout_for(selected):
    height = selected["metrics"]["controlHeight"]
    layout = {name: LAYOUT[name] for name in ("actionPadding", "actionSpacing", "buttonSpacing", "indicatorSize")}
    # 页头使用主题工具条高度。分栏之间的留白已包含在两组导航自身的外距中。
    # 单个文本按钮的内距包含边线。固定标题行可以容纳大字号，超出仍允许自然增长。
    return dict(layout, version=2, controlHeight=height,
                barHeight=selected["metrics"]["barHeight"], columnSpacing=0,
                groupTitleHeight=LAYOUT["layoutSpacing"] * 3,
                comboWidth=LAYOUT["iconSize"] * 9, spinWidth=LAYOUT["iconSize"] * 8 + LAYOUT["largeSpacing"],
                buttonPadding=LAYOUT["buttonPadding"] + 1, buttonPaddingY=LAYOUT["smallSpacing"],
                actionHeight=LAYOUT["actionHeight"] + height - NATIVE_METRICS["controlHeight"])


def compile_navigation(selected, accent, mode, high_contrast):
    navigation = selected["controls"]["navigation"]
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
