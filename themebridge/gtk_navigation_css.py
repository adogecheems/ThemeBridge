# SPDX-License-Identifier: GPL-3.0-or-later
"""把导航规则编译进 GTK 的正常主题入口。未知的工具栏和应用自绘区不接管。"""
from .navigation_states import STATES, evaluate


def _blend(background, foreground, percent):
    if not percent:
        return background
    if percent == 100:
        return foreground
    return f"mix({background}, {foreground}, {percent / 100})"


def _rule(nodes, suffix, fields):
    return ", ".join(n + suffix for n in nodes) + " { " + fields + " }\n"


def _sizes(groups, item, v, horizontal, gtk3):
    outer = v["inset"] + v["margin"]
    safe = max(v["stroke"], v["focusInset"] + v["focusWidth"])
    px, py = max(v["paddingX"], safe), max(v["paddingY"], safe)
    width, height = max(0, v["minWidth"] - 2 * px), max(0, v["minHeight"] - 2 * py)
    icon, gap = v["iconSize"], v["gap"]
    css = _rule(groups, "", f"padding: {outer}px;")
    nodes = [g + item for g in groups]
    css += _rule(nodes, "", f"border: none; margin: 0; padding: {py}px {px}px; min-height: {height}px; "
                 f"min-width: {width}px; border-radius: {v['radius']}px; transition: none; text-shadow: none; "
                 "outline: none; box-shadow: none; opacity: 1;")
    if not gtk3:
        # GTK 4 原生禁用滤镜会再次减淡已解析的禁用前景和背景。
        css += _rule(nodes, ":disabled", "filter: none;")
    if horizontal:
        css += _rule(nodes, ":not(:last-child)", f"margin-bottom: {v['rowGap']}px;")
    else:
        for direction, side in (("ltr", "right"), ("rtl", "left")):
            css += _rule(nodes, f":dir({direction}):not(:last-child)", f"margin-{side}: {v['rowGap']}px;")
    size = f"min-width: {icon}px; min-height: {icon}px; -gtk-icon-shadow: none;"
    if not gtk3:
        size += f" -gtk-icon-size: {icon}px;"
    css += _rule(nodes, " > box > image", size)
    if not gtk3:
        css += _rule(nodes, " > box", f"border-spacing: {gap}px;")
    elif horizontal:
        for direction, side in (("ltr", "left"), ("rtl", "right")):
            css += _rule(nodes, f":dir({direction}) > box > image + label", f"margin-{side}: {gap}px;")
    else:
        css += _rule(nodes, " > box > image + label", f"margin-top: {gap}px;")
    return css


def _suffix(state, selected, gtk3):
    flags = state.split("+")
    selectors = {"selected": selected, "hover": ":hover", "pressed": ":active", "inactive": ":backdrop",
                 "disabled": ":disabled", "focus": ":focus" if gtk3 else ":focus-visible"}
    return "".join(selectors.get(flag, "") for flag in flags)


def navigation_css(profile, mode, *, gtk3=False):
    if "navigation" not in profile.get("controls", {}):
        return ""
    from .navigation_runtime import navigation_rows
    rows = navigation_rows(profile)
    palette = {"accent": "@accent_bg_color", "ink": "@accent_color"} | profile["palette"][mode]
    selected = profile | {"palette": {mode: palette}}
    sidebar = "box.sidebar" if gtk3 else "box.navigation-sidebar"
    # linked 也用于普通工具条。这里只识别侧栏相邻表单的首组。
    upper = sidebar + " + scrolledwindow > viewport > box > box.linked:first-child"
    specs = [("horizontal", [sidebar], " > button.toggle", ":checked"),
             ("horizontal", ["list.navigation-sidebar"], " > row", ":selected"),
             ("vertical", [upper], " > button.toggle", ":checked")]
    css = ""
    for orientation, groups, item, marker in specs:
        row = rows[orientation]
        v = row["values"]
        nodes = [g + item for g in groups]
        css += _sizes(groups, item, v, orientation == "horizontal", gtk3)
        # 同一状态在两种排列中引用同一套颜色。CSS 保留系统强调色的动态名称。
        separate = any(patch["values"].keys() & {"icon", "text"} for patch in row["states"].values())
        for state in STATES:
            colors = evaluate(row, selected, None, state, mode=mode, blend=_blend)["values"]
            suffix = _suffix(state, marker, gtk3)
            fields = f"background: {colors['fill']}; color: {colors['text']};"
            if v["stroke"]:
                fields += f" box-shadow: inset 0 0 0 {v['stroke']}px {colors['border']};"
            if "focus" in state:
                inset = v["focusInset"] + v["focusWidth"]
                fields += f" outline: {v['focusWidth']}px solid {colors['focus']}; outline-offset: -{inset}px;"
            css += _rule(nodes, suffix, fields)
            if separate:
                css += _rule(nodes, suffix + " > box > image", f"color: {colors['icon']};")
    return css
