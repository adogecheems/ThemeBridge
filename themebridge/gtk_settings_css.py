# SPDX-License-Identifier: GPL-3.0-or-later
"""GTK 的原生入口和隔离回放共用样式生成器，不导入图形库。"""
from math import atan2, degrees, hypot
import re

if __package__:
    from .visual import FORM_MARK, FORM_STYLE
else:
    # 预览宿主只提供独立的导航模块目录，按相邻文件取同一份定义。
    from pathlib import Path
    from runpy import run_path
    _visual = run_path(str(Path(__file__).with_name("visual.py")))
    FORM_MARK, FORM_STYLE = _visual["FORM_MARK"], _visual["FORM_STYLE"]

LENGTHS = ("margin", "inset", "minWidth", "minHeight", "paddingX", "paddingY", "rowGap",
           "gap", "iconSize", "stroke", "radius", "focusInset", "focusWidth")
STATES = tuple(
    "+".join(filter(None, (selection, interaction))) or "normal"
    for selection in ("", "selected")
    for interaction in ("", "hover", "pressed", "focus", "hover+focus", "pressed+focus",
                        "disabled", "inactive", "disabled+inactive")
)


def navigation_sheet(name, row, version, gtk4):
    values = row["values"]
    if (set(row) != {"values", "states"} or set(values) != set(LENGTHS)
            or set(row["states"]) != set(STATES)):
        raise ValueError(f"{name} 导航尺寸或状态集合不符")
    for key in LENGTHS:
        size = values[key]
        minimum = int(key in ("iconSize", "minHeight", "focusWidth"))
        if type(size) is not int or not minimum <= size <= 4096:
            raise ValueError(f"{name}.{key} 的尺寸无效")
    outer = values["inset"] + values["margin"]
    stroke = values["stroke"]
    safe = max(stroke, values["focusInset"] + values["focusWidth"])
    px = max(values["paddingX"], safe)
    py = max(values["paddingY"], safe)
    width = max(0, values["minWidth"] - 2 * px)
    height = max(0, values["minHeight"] - 2 * py)
    group = ".tb-navigation-" + name
    item = group + " > button.tb-navigation-item"
    # GTK 内容区的最小请求不含边框和内距。焦点使用内阴影，不改变分配。
    reset = """
        background: transparent;
        border: none;
        box-shadow: none;
        min-width: 0;
        min-height: 0;
        margin: 0;
        padding: 0;
        outline: none;
        opacity: 1;
        text-shadow: none;
        transition: none;
        animation: none;
    """
    spacing = "border-spacing: 0;" if gtk4 else ""
    effect = "" if gtk4 else "-gtk-icon-effect: none;"
    css = f"""
    {group}, {item}, {item} > box, {item} > box > * {{ {reset} {spacing} }}
    {group} {{ padding: {outer}px; }}
    {item} > box > label {{ font-weight: bold; }}
    {item} {{
        min-width: {width}px;
        min-height: {height}px;
        border-radius: {values['radius']}px;
        padding: {py}px {px}px;
    }}
    {item} > box > image {{
        -gtk-icon-shadow: none;
        {effect}
    }}
    """
    for state in STATES:
        colors = row["states"][state]
        fields = {"fill", "text", "border", "focus"}
        if version == 2:
            fields.add("icon")
        if fields != set(colors):
            mismatch = ", ".join(sorted(fields ^ set(colors)))
            raise ValueError(f"{name}.{state} 的颜色字段不符 {mismatch}")
        for key in fields:
            if not re.fullmatch(r"#[0-9a-fA-F]{6}", colors[key]):
                raise ValueError(f"{name}.{state}.{key} 的颜色无效")
        # 从外边界向内分层，焦点与普通描边重叠时焦点在上。
        rings = []
        if "focus" in state:
            inset = values["focusInset"]
            if inset:
                if stroke:
                    rings.append((min(inset, stroke), "border"))
                if inset > stroke:
                    rings.append((inset, "fill"))
            rings.append((inset + values["focusWidth"], "focus"))
        if stroke:
            rings.append((stroke, "border"))
        shadow = ", ".join(f"inset 0 0 0 {end}px {colors[field]}" for end, field in rings) or "none"
        selector = f"{item}.tb-{state.replace('+', '-')}"
        css += f"""
        {selector} {{
            background-color: {colors['fill']};
            box-shadow: {shadow};
        }}
        {selector}, {selector} > box > * {{ color: {colors['text']}; }}
        {selector} > box > image {{ color: {colors.get('icon', colors['text'])}; }}
        """
    return css


def _validate_paint(paint):
    fields = {"window", "card", "text", "button", "border", "accent", "onAccent"}
    if not isinstance(paint, dict) or paint.keys() != fields | {"radius", "cardRadius", "stroke"}:
        raise ValueError("设置页绘制字段不符")
    for key in fields:
        if not isinstance(paint[key], str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", paint[key]):
            raise ValueError(f"设置页 paint.{key} 颜色无效")
    if (any(type(paint[k]) is not int for k in ("radius", "cardRadius", "stroke"))
            or not 4 <= paint["radius"] <= paint["cardRadius"] <= 256 or paint["stroke"] not in (1, 2)):
        raise ValueError("设置页圆角或描边尺寸无效")


def _mark(path, size, color):
    # GTK 3 和 4 都能在原生指示器上叠加渐变。线段的渐变垂直于中心线，
    # 各端点用同半径圆盘封口，半选横线直接取矩形。全程只用主题尺寸和已校验颜色。
    scale = size / FORM_MARK["size"]
    radius = FORM_MARK["stroke"] * scale / 2
    points = [(x * scale, y * scale) for x, y in FORM_MARK[path]]
    layers, bounds, positions = [], [], []
    for x, y in points:
        # 明确圆盘的实际半径。省略时 GTK 3 会按最远角计算渐变范围，
        # 用分数长度指定的重复色标会向外扩散，短线端点也会变粗。
        layers.append(f"radial-gradient(circle {radius:g}px at {x:g}px {y:g}px, "
                      f"{color} 100%, transparent 100%)")
        bounds.append("100% 100%")
        positions.append("0 0")
    for (x, y), (u, v) in zip(points, points[1:]):
        dx, dy = u - x, v - y
        if dy == 0:
            layers.append(f"linear-gradient({color}, {color})")
            bounds.append(f"{abs(dx):g}px {2 * radius:g}px")
            positions.append(f"{min(x, u):g}px {y - radius:g}px")
        else:
            angle = degrees(atan2(dy, dx)) % 360
            middle = abs(dx * dy) / hypot(dx, dy)
            begin, end = middle - radius, middle + radius
            layers.append(f"linear-gradient({angle:g}deg, transparent {begin:g}px, {color} {begin:g}px, "
                          f"{color} {end:g}px, transparent {end:g}px)")
            bounds.append(f"{abs(dx):g}px {abs(dy):g}px")
            positions.append(f"{min(x, u):g}px {min(y, v):g}px")
    return f"""
        -gtk-icon-source: none;
        background-image: {", ".join(layers)};
        background-size: {", ".join(bounds)};
        background-position: {", ".join(positions)};
        background-repeat: no-repeat;
    """


def _choices(layout, selection_color):
    paint, size = layout["paint"], layout.get("indicatorSize")
    stroke = FORM_STYLE["formChoiceStroke"]
    radius = FORM_STYLE["formCheckRadius"]
    dot = FORM_STYLE["formRadioDot"]
    if size is None or size < max(dot, 2 * stroke + 1):
        return ""
    mark = paint["onAccent"]
    # 普通选中用原强调色。高对比度采用解析后的前景与背景配对。
    fill = paint["accent"] if paint["stroke"] == 2 else selection_color
    # 受管行和后缀分开识别。指示器外沿始终是同一个盒子，保留原生焦点与命中区。
    def nodes(name, state=""):
        return ",\n    ".join(f"{parent}:not(:disabled) > {name}{state}"
                              for parent in (".tb-settings-choice", ".tb-settings-row"))

    return f"""
    {nodes("check")}, {nodes("radio")} {{
        background-image: none;
        border: none;
        min-width: {size}px;
        min-height: {size}px;
        padding: 0;
        box-shadow: none;
    }}
    {nodes("check", ":not(:checked):not(:indeterminate)")},
    {nodes("radio", ":not(:checked):not(:indeterminate)")} {{
        background-color: {paint["card"]};
        box-shadow: inset 0 0 0 {stroke}px {paint["border"]};
    }}
    {nodes("check")} {{
        border-radius: {radius}px;
    }}
    {nodes("radio")} {{
        border-radius: 100%;
    }}
    {nodes("check", ":checked")}, {nodes("check", ":indeterminate")},
    {nodes("radio", ":checked")}, {nodes("radio", ":indeterminate")} {{
        background-image: none;
        background-color: {fill};
        color: {mark};
        box-shadow: none;
    }}
    {nodes("radio", ":checked:not(:indeterminate)")} {{
        -gtk-icon-source: none;
        background-color: {mark};
        box-shadow: inset 0 0 0 {(size - dot) / 2:g}px {fill};
    }}
    {nodes("check", ":checked:not(:indeterminate)")} {{
        {_mark("tick", size, mark)}
    }}
    {nodes("check", ":indeterminate")}, {nodes("radio", ":indeterminate")} {{
        {_mark("dash", size, mark)}
    }}
    """


def _spin_steps(layout):
    if "spinStepWidth" not in layout:
        return ""
    paint = layout["paint"]
    spin = "spinbutton.tb-settings-button:not(.vertical)"
    # 让原生按钮占满步进区，内描边不额外挤占输入区和命中宽度。
    return f"""
    {spin} {{
        border: none;
        padding: 0;
    }}
    {spin} > button {{
        min-width: {layout["spinStepWidth"]}px;
        margin: 0;
        padding: 0;
        border: none;
    }}
    {spin}:dir(ltr) > button {{
        box-shadow: inset {paint["stroke"]}px 0 {paint["border"]};
    }}
    {spin}:dir(rtl) > button {{
        box-shadow: inset -{paint["stroke"]}px 0 {paint["border"]};
    }}
    """


def _scale_track(paint, indicator_size):
    # 仅接管受管设置行的活动滑轨。颜色选择器及禁用态沿用宿主行为。
    scale = ".tb-settings-row scale:not(.color):not(:disabled)"
    css = f"""
    {scale} trough {{
        background-image: none;
        background-color: {paint["border"]};
        border: none;
        box-shadow: none;
        padding: 0;
    }}
    {scale}.horizontal trough, {scale}.horizontal trough highlight {{
        min-height: 4px;
    }}
    {scale}.vertical trough, {scale}.vertical trough highlight {{
        min-width: 4px;
    }}
    """
    if paint["stroke"] == 2:
        css += f"""
        {scale} trough highlight {{
            background-image: none;
            background-color: {paint["accent"]};
            color: {paint["onAccent"]};
            border: none;
            box-shadow: none;
            padding: 0;
            margin: 0;
        }}
        """
        if indicator_size:
            handle = f"{scale}.horizontal:not(.marks-before):not(.marks-after):not(.fine-tune)"
            css += f"""
            {handle} trough slider {{
                background: {paint["onAccent"]};
                border: 1px solid {paint["border"]};
                border-radius: 100%;
                box-shadow: none;
                min-width: {indicator_size}px;
                min-height: {indicator_size}px;
                margin: {(4 - indicator_size - 2) / 2:g}px;
                padding: 0;
            }}
            """
    return css


def _surfaces(layout, gtk4, selection_color):
    paint = layout["paint"]
    # 用内描边保留内容区及命中位置。宿主标题既可能是框架的标签，也可能是同级控件。
    window, card, text = (paint[key] for key in ("window", "card", "text"))
    border, stroke = paint["border"], paint["stroke"]
    button, primary, on_primary = (paint[key] for key in ("button", "accent", "onAccent"))
    radius = paint["radius"]
    outline = f"inset 0 0 0 {stroke}px {border}" if stroke > 1 else "none"
    # 普通 GTK 的文本框和下拉按钮在内容区外预留了 1px。复用此空间画第一层，
    # 其余描边画在内部，保持文字、箭头及焦点命中位置。Adw 窗口沿用无边框布局。
    fields = ""
    if stroke > 1:
        host = "window:not(.tb-settings-window) " if gtk4 else ""
        combo = "dropdown.tb-settings-button > button" if gtk4 else "combobox.tb-settings-button button.combo"
        fields = f"""
        {host}entry.tb-settings-button, {host}{combo} {{
            border: 1px solid {border};
            box-shadow: inset 0 0 0 {stroke - 1}px {border};
        }}
        """
    input_focus = ":focus-within" if gtk4 else ":focus"
    return f"""
    .tb-settings-page, .tb-settings-page > box, .tb-settings-page scrolledwindow > viewport,
    headerbar.tb-settings-bar, .tb-settings-bar.top-bar headerbar {{
        background: {window};
        color: {text};
        box-shadow: none;
    }}
    .tb-settings-frame, .tb-settings-frame > border, .tb-settings-title {{
        background: transparent;
        border-color: transparent;
        box-shadow: none;
        color: {text};
    }}
    .tb-settings-title, headerbar.tb-settings-bar label.tb-settings-heading,
    .tb-settings-bar.top-bar headerbar label.heading,
    button.tb-settings-button, button.tb-settings-button > label,
    dropdown.tb-settings-button > button label, combobox.tb-settings-button button.combo cellview {{
        font-size: inherit;
        font-weight: {FORM_STYLE["formStrongWeight"]};
    }}
    .tb-settings-card {{
        background: {card};
        color: {text};
        border-radius: {paint["cardRadius"]}px;
        box-shadow: inset 0 0 0 {stroke}px {border};
    }}
    .tb-settings-list > .tb-settings-row:not(:hover):not(:active),
    .tb-settings-list > .tb-settings-row.tb-settings-passive {{
        background-color: transparent;
    }}
    .tb-settings-footer, .tb-settings-footer > revealer > box {{
        background: {card};
        color: {text};
        box-shadow: inset 0 {stroke}px {border};
    }}
    button.tb-settings-button, entry.tb-settings-button, spinbutton.tb-settings-button,
    dropdown.tb-settings-button > button, combobox.tb-settings-button button.combo {{
        background: {button};
        color: {text};
        border-radius: {radius}px;
        box-shadow: {outline};
        text-shadow: none;
    }}
    {fields}
    spinbutton.tb-settings-button > text, spinbutton.tb-settings-button > entry,
    spinbutton.tb-settings-button > button:not(:hover):not(:active) {{
        background: transparent;
        color: {text};
    }}
    entry.tb-settings-button{input_focus}, spinbutton.tb-settings-button{input_focus} {{
        box-shadow: inset 0 0 0 2px {primary};
    }}
    button.tb-settings-button.suggested-action {{
        background: {primary};
        color: {on_primary};
    }}
    button.tb-settings-button:hover, dropdown.tb-settings-button > button:hover,
    combobox.tb-settings-button button.combo:hover {{
        background-color: mix({button}, {text}, 0.08);
    }}
    button.tb-settings-button:active, dropdown.tb-settings-button > button:active,
    combobox.tb-settings-button button.combo:active {{
        background-color: mix({button}, {text}, 0.16);
    }}
    button.tb-settings-button.suggested-action:hover {{
        background-color: mix({primary}, {on_primary}, 0.10);
    }}
    button.tb-settings-button.suggested-action:active {{
        background-color: mix({primary}, {on_primary}, 0.20);
    }}
    """ + _choices(layout, selection_color) + _scale_track(paint, layout.get("indicatorSize")) + _spin_steps(layout)


def settings_sheet(layout, gtk4, *, selection_color=None):
    if type(layout["version"]) is not int or layout["version"] not in (1, 2):
        raise ValueError("设置布局版本不匹配")
    fields = ("actionHeight", "actionPadding", "actionSpacing", "controlHeight", "buttonSpacing")
    if layout["version"] == 2:
        fields += ("barHeight", "columnSpacing", "groupTitleHeight", "comboWidth", "spinWidth",
                   "buttonPadding", "buttonPaddingY")
        if "indicatorSize" in layout:
            fields += ("indicatorSize",)
        if "spinStepWidth" in layout:
            fields += ("spinStepWidth",)
    for key in fields:
        value = layout.get(key)
        if type(value) is not int or not int(key.endswith("Height")) <= value <= 4096:
            raise ValueError(f"设置布局 {key} 的尺寸无效")
    painted = layout["version"] == 2 and "paint" in layout
    if painted:
        _validate_paint(layout["paint"])
        # 隔离预览采用宿主主题的已解析角色。原生资源只保存已校验的十六进制颜色。
        if selection_color is None:
            selection_color = "@accent_bg_color"
        elif not isinstance(selection_color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", selection_color):
            raise ValueError("选中颜色无效")
    if (len(layout) != len(fields) + 1 + int(painted) or layout["actionHeight"] < layout["controlHeight"]
            or any(layout.get(key) == 0 for key in ("comboWidth", "spinWidth"))
            or ("spinStepWidth" in fields and not 0 < 2 * layout["spinStepWidth"] < layout["spinWidth"])):
        raise ValueError("设置布局字段或尺寸不符")
    spacing = "border-spacing: 0;" if gtk4 else ""
    # 整行最小请求包含分隔线，保留应用指定的较大请求和字体自然高度。
    css = f"""
    .tb-settings-row {{
        min-height: 0;
        padding: 0 {layout['actionPadding']}px;
        margin: 0;
    }}
    .tb-settings-content, .tb-settings-spacing {{
        {spacing}
        margin: 0;
        padding: 0;
        min-height: 0;
    }}
    .tb-settings-button {{
        min-height: 0;
        padding-top: 0;
        padding-bottom: 0;
        margin: 0;
    }}
    """
    if layout["version"] == 1:
        return css
    # 沿用旧契约时保留宿主指示器。新契约用统一外框，保留主题的颜色及符号。
    indicator = ""
    if "indicatorSize" in layout:
        inner = layout["indicatorSize"] - 6
        if inner < 1:
            raise ValueError("指示器尺寸不足以容纳描边及图形")
        if not gtk4:
            indicator = f"min-height: {inner}px; min-width: {inner}px; padding: 1px; border-width: 2px;"
    # 盒装列表的原生下边框会让相邻行的内容高度相差一个像素。
    return css + (_surfaces(layout, gtk4, selection_color) if painted else "") + f"""
    .tb-settings-row, .tb-settings-frame > border, .tb-settings-list {{
        border-width: 0;
    }}
    .tb-settings-check-row {{
        padding: 0;
    }}
    .tb-settings-choice {{
        {spacing}
        padding: 0;
        margin: 0;
    }}
    checkbutton.tb-settings-row {{
        {spacing}
    }}
    .tb-settings-choice > radio, .tb-settings-choice > check,
    .tb-settings-row > check {{
        margin: 0;
        {indicator}
    }}
    .tb-settings-choice > label, .tb-settings-row > check + label {{
        margin: 0;
    }}
    .tb-settings-choice > label:dir(ltr), .tb-settings-row > check + label:dir(ltr) {{
        margin-left: {layout['buttonSpacing']}px;
    }}
    .tb-settings-choice > label:dir(rtl), .tb-settings-row > check + label:dir(rtl) {{
        margin-right: {layout['buttonSpacing']}px;
    }}
    .tb-settings-frame > border {{
        padding: 0;
        margin: 0;
    }}
    headerbar.tb-settings-bar, .tb-settings-bar.top-bar headerbar {{
        padding-top: 0;
        padding-bottom: 0;
        margin: 0;
        border-width: 0;
        min-height: {layout['barHeight']}px;
    }}
    .tb-settings-bar > windowhandle > box {{
        padding-top: 0;
        padding-bottom: 0;
    }}
    .tb-settings-footer > revealer > box {{
        border-width: 0;
        margin: 0;
        padding: {layout['actionPadding']}px;
    }}
    button.tb-settings-button {{
        min-width: 0;
        border-width: 0;
        padding: {layout['buttonPaddingY']}px {layout['buttonPadding']}px;
    }}
    dropdown.tb-settings-button > button,
    spinbutton.tb-settings-button > text {{
        padding-top: {layout['buttonPaddingY']}px;
        padding-bottom: {layout['buttonPaddingY']}px;
        min-height: 0;
    }}
    combobox.tb-settings-button button.combo {{
        padding-top: 0;
        padding-bottom: 0;
        min-height: 0;
    }}
    .tb-settings-content > .title {{
        margin-top: 0;
        margin-bottom: 0;
    }}
    window.tb-settings-window.solid-csd {{
        padding: 0;
    }}
    """


def settings_resource(profile, accent, gtk4):
    """打包当前变体的两种外观。两种外观共用尺寸，样式只作用于已匹配的控件。"""
    from .navigation_runtime import compile_navigation, compile_settings
    if "navigation" not in profile.get("controls", {}):
        return "[layout]\nversion=0\n"
    result = ["[layout]", "version=1"]
    for mode in ("light", "dark"):
        navigation = compile_navigation(profile, accent, mode, False)
        layout = compile_settings(profile, accent, mode, False)
        if mode == "light":
            for name in ("horizontal", "vertical"):
                for key in ("gap", "iconSize", "rowGap"):
                    result.append(f"{name}-{key}={navigation[name]['values'][key]}")
            result += [f"{key}={value}" for key, value in layout.items()
                       if key not in ("version", "paint") and (key != "spinStepWidth" or "paint" in layout)]
        css = "".join(navigation_sheet(name, navigation[name], navigation["version"], gtk4)
                      for name in ("horizontal", "vertical"))
        fill = profile["palette"][mode].get("accent", accent["fill"])
        css += settings_sheet(layout, gtk4, selection_color=fill)
        result.append(f"{mode}=" + " ".join(css.split()))
    return "\n".join(result) + "\n"


def write_settings(folder, profile, accent):
    for gtk4 in (False, True):
        path = folder / ("gtk-4.0" if gtk4 else "gtk-3.0") / "navigation.ini"
        path.write_text(settings_resource(profile, accent, gtk4))
