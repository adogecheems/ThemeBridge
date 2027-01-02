# SPDX-License-Identifier: GPL-3.0-or-later
"""Render built-in and imported profiles over the GTK engine templates."""
from pathlib import Path
import re
import shutil

from .capabilities import NATIVE_DRAWINGS, drawing_style
from .catalog import METRICS, MIX
from .visual import (BUTTON_HOVER, BUTTON_PRESS, DARK_CARD, LAYOUT, NATIVE_METRICS, NATIVE_STATES,
                     PRIMARY_LIMIT, SIDEBARS, native_colors, press_weight, pressed_weight,
                     suggested_color, surface_weight, window_tint)
from .engines import OVERLAY_TEMPLATES
from .gtk_navigation_css import navigation_css
from .gtk_resources import NATIVE, check_shared, relocate

_GTK3_MARKER = "\n/* ThemeBridge GTK 3 profile */\n"
_SEARCH_INSET = {"enhanced": 9, "soft": 13}


def _colors(palette):
    # Both GTK versions expose these names. Keep status and system accent
    # colors intact unless the profile explicitly defines an accent pair.
    colors = {}
    for key, role in (("window", "window"), ("dialog", "window"), ("view", "view"),
                      ("card", "base"), ("popover", "base"), ("headerbar", "base"),
                      ("sidebar", "window"), ("secondary_sidebar", "window")):
        if role in palette:
            colors[key + "_bg_color"] = palette[role]
        if "text" in palette:
            colors[key + "_fg_color"] = palette["text"]
    if "window" in palette:
        colors["sidebar_backdrop_color"] = palette["window"]
        colors["secondary_sidebar_backdrop_color"] = palette["window"]
    if "border" in palette:
        colors["sidebar_border_color"] = palette["border"]
        colors["secondary_sidebar_border_color"] = palette["border"]
        colors["headerbar_border_color"] = palette["border"]
    if "accent" in palette:
        colors.update(accent_bg_color=palette["accent"], accent_color=palette["ink"])
    return colors


def _named(colors):
    return "".join(f"@define-color {name} {value};\n" for name, value in colors.items())


def _window_tint(profile, changed):
    """窗口用栏位强度的四成。个人主题在当前模式指定的窗口色优先。"""
    if drawing_style(profile) not in ("relaxed", "tinted") or "window" in changed:
        return 0
    return window_tint(profile["mix"]["surface"])


_WINDOW = ("window.background:not(.popup):not(.osd):not(.tooltip):not(.view)"
           ":not(.message):not(.messagedialog):not(.alert)")


def overlay_sheets(profile):
    """静态文件名只由引擎提供，不接受主题内的路径。"""
    drawing = drawing_style(profile)
    if drawing not in NATIVE_DRAWINGS:
        return ("surfaces.css", "profile.css")
    sheets = []
    if profile["mix"]["surface"] or drawing in ("relaxed", "tinted"):
        sheets.append("surfaces.css")
    size = profile["metrics"]
    if drawing == "relaxed" or any(size[key] != NATIVE_METRICS[key] for key in ("radius", "controlHeight")):
        sheets.append("relaxed.css")
    if drawing in ("relaxed", "tinted"):
        sheets.append("tinted.css")
    return tuple(sheets)


def _native_overrides(profile):
    """只给偏离原生值的项目出规则，保留 GTK 为其他状态提供的绘制。"""
    size, mix = profile["metrics"], profile["mix"]
    rules = []
    if size["barHeight"] != NATIVE_METRICS["barHeight"]:
        rules.append("headerbar:not(.default-decoration) { min-height: var(--themebridge-gtk-token-bar-height); }")
    if size["cardRadius"] != NATIVE_METRICS["cardRadius"]:
        rules.append("""list.boxed-list, .card { border-radius: var(--themebridge-gtk-token-card-radius); }
list.boxed-list > row:first-child:not(.expander) {
  border-top-left-radius: var(--themebridge-gtk-token-card-radius);
  border-top-right-radius: var(--themebridge-gtk-token-card-radius);
}
list.boxed-list > row:last-child:not(.expander) {
  border-bottom-left-radius: var(--themebridge-gtk-token-card-radius);
  border-bottom-right-radius: var(--themebridge-gtk-token-card-radius);
}""")
    row = "list:not(.osd) > row:not(.expander):not(:disabled)"
    if drawing_style(profile) not in ("relaxed", "tinted"):
        for field, state in (("hover", ".activatable:hover:not(:selected):not(:active)"),
                             ("selected", ":selected:not(:hover):not(:active)"),
                             ("selectedHover", ":selected:hover:not(:active)")):
            if mix[field] != NATIVE_STATES[field]:
                rules.append(f"{row}{state} {{ background-color: color-mix(in srgb, "
                             f"var(--accent-bg-color) {mix[field]}%, transparent); }}")
    if mix["selectedText"]:
        rules.append(f"{row}:selected {{ color: color-mix(in srgb, var(--accent-color) "
                     "var(--themebridge-gtk-token-selected-text), var(--window-fg-color)); }")
    if not rules:
        return ""
    return "@media (prefers-contrast: no-preference) {\n" + "\n".join(rules) + "\n}\n"


def _variables(colors):
    # 两个侧栏变量由 surfaces.css 在命名色上各混色一次，原生模板也直接引用命名色。
    return "".join(f"  --{key.replace('_', '-')}: {value};\n" for key, value in colors.items()
                   if key not in ("sidebar_bg_color", "secondary_sidebar_bg_color"))


def _native_palette(profile, scheme):
    dark = scheme == "dark"
    palette = profile["palette"][scheme]
    changed = native_colors(palette, dark)
    tint = _window_tint(profile, changed)
    # 调色仅作用于明确修改的角色，不能把参考色板整个盖到系统上。
    names = _colors(changed)
    if "border" in changed:
        names["border_color"] = changed["border"]
    css = _named(names)
    if names:
        css += ":root {\n" + _variables(names) + "}\n"
    if drawing_style(profile) in ("relaxed", "tinted"):
        surface = profile["mix"]["surface"]
        css += ":root {\n"
        for role in ("bar", "sidebar", "tab", "browse"):
            weight = surface_weight(surface, role, dark)
            if role == "browse" and "view" in changed:
                weight = 0
            css += f"  --tb-{role}-weight: {weight}%;\n"
        # 原生深色卡片为半透明白，先固定其未着色的合成结果，避免透出窗口的第二层染色。
        if surface and "base" not in changed:
            base = DARK_CARD if dark else "@card_bg_color"
            weight = surface_weight(surface, "card", dark)
            css += f"  --card-bg-color: color-mix(in srgb, @accent_bg_color {weight}%, {base});\n"
        css += "}\n"
    if tint:
        # 只画窗口自身，栏位仍从原始 --window-bg-color 混色，不重复叠加。
        css += f"{_WINDOW}, .background.tb-window-preview {{\n"
        css += f"  background-color: color-mix(in srgb, var(--accent-bg-color) {tint}%, var(--window-bg-color));\n"
        css += "}\n"
    if "button" in changed:
        css += """box:not(.linked) > button.text-button:not(.flat):not(.suggested-action):not(.destructive-action):not(.opaque):not(.osd):not(:checked):not(:hover):not(:active):not(:disabled),
grid:not(.linked) > button.text-button:not(.flat):not(.suggested-action):not(.destructive-action):not(.opaque):not(.osd):not(:checked):not(:hover):not(:active):not(:disabled),
box:not(.linked) > entry:not(.flat):not(.osd):not(.error):not(.warning):not(.success):not(:disabled),
grid:not(.linked) > entry:not(.flat):not(.osd):not(.error):not(.warning):not(.success):not(:disabled)"""
        css += " { background-color: " + changed["button"] + "; }\n"
    if "muted" in changed:
        css += "label.dim-label { opacity: 1; color: " + changed["muted"] + "; }\n"
    return css


_TEXT_BUTTON = ("button.text-button:not(.flat):not(.suggested-action):not(.destructive-action)"
                ":not(.opaque):not(.toggle):not(.circular):not(.pill):not(.card):not(.osd)"
                ":not(.linked):not(:checked):not(:disabled)")


def _lighting_css(controls, mode, gtk3):
    button = controls.get("button", {})
    gradient = button.get("gradient", {}).get(mode, {})
    outer = button.get("outerShadow", {}).get(mode, {})
    inner = controls.get("entry", {}).get("innerShadow", {}).get(mode, {})
    if not any(layer.get("opacity") for layer in (gradient, outer, inner)):
        return ""

    def rule(target, declarations):
        selectors = ",\n".join(f"{parent}:not(.linked) > {target}" for parent in ("box", "grid"))
        return selectors + " { " + " ".join(declarations) + " }\n"

    def shadow(layer):
        # 按两档实际投影宽度折算。GTK 3 使用 GTK 4 一半的 CSS 模糊半径。
        blur = layer["blur"] / 2 if gtk3 else layer["blur"]
        return (f"{layer['x']}px {layer['y']}px {blur:g}px "
                f"alpha({layer['color']}, {layer['opacity'] / 100})")

    css = ""
    if inner.get("opacity"):
        entry = ("entry:not(.search):not(.flat):not(.osd):not(.error):not(.warning):not(.success)"
                 ":not(:disabled):not(:drop(active))")
        inset = "inset " + shadow(inner)
        # GTK 3 从边框内缘绘制内阴影。把 _entries.scss 的 1px 透明边框计入原有
        # 纵横内距，保持文字起点、总高度及点击区域，焦点环另绘于内阴影上方。
        geometry = ["border-width: 0;", "padding: 1px 9px;"] if gtk3 else []
        css += rule(entry, [*geometry, f"box-shadow: {inset};"])
        if gtk3:
            css += rule(entry + ":focus", [f"box-shadow: inset 0 0 0 2px alpha(@accent_color, 0.5), {inset};"])

    if gradient.get("opacity") or outer.get("opacity"):
        target = _TEXT_BUTTON + ":not(.default):not(.heading):not(.image-button)"
        for state, percent in (("", 0), (":hover", BUTTON_HOVER), (":active", BUTTON_PRESS)):
            declarations = []
            if gradient.get("opacity"):
                direction = {"up": "top", "down": "bottom", "left": "left", "right": "right"}[gradient["direction"]]
                stops = [gradient["from"], gradient["to"]]
                if state == ":active":
                    stops.reverse()
                if percent:
                    stops = [_button_mix(color, percent, gtk3) for color in stops]
                colors = ", ".join(f"alpha({color}, {gradient['opacity'] / 100})" for color in stops)
                if gtk3:
                    # GTK 3 的透明边框占一圈逻辑像素，按整个按钮计算色标，保留原有边框和焦点。
                    declarations.append("background-origin: border-box;")
                declarations.append(f"background-image: linear-gradient(to {direction}, {colors});")
            if outer.get("opacity"):
                cast = "none" if state == ":active" else shadow(outer)
                declarations.append(f"box-shadow: {cast};")
            css += rule(target + state, declarations)
    return css


def _button_mix(color, percent, gtk3):
    return (f"mix({color}, @window_fg_color, {percent / 100})" if gtk3 else
            f"color-mix(in srgb, var(--window-fg-color) {percent}%, {color})")


def _button_css(profile, mode, *, gtk3=False):
    controls = profile.get("controls", {})
    effects = _lighting_css(controls, mode, gtk3)
    # 保留模板已有的过渡属性与缓动，只替换明确声明的时长。
    button_time = controls.get("button", {}).get("transition")
    if button_time is not None:
        target = _TEXT_BUTTON + ":not(.default):not(.heading):not(.image-button)"
        for parent in ("box", "grid"):
            effects += f"{parent}:not(.linked) > {target} {{ transition-duration: {button_time}ms; }}\n"
    switch_time = controls.get("switch", {}).get("transition")
    if switch_time is not None:
        effects += f"switch:not(:disabled) {{ transition-duration: {switch_time}ms; }}\n"
    color = controls.get("button", {}).get("background", {}).get(mode)
    if color is None:
        return effects
    selectors = [f"{parent}:not(.linked) > {_TEXT_BUTTON}" for parent in ("box", "grid")]
    rules = []
    for state, percent in (("", 0), (":hover", BUTTON_HOVER), (":active", BUTTON_PRESS)):
        fill = _button_mix(color, percent, gtk3) if percent else color
        selector = ",\n".join(item + state for item in selectors)
        rules.append(f"{selector} {{ background-color: {fill}; }}\n")
    return "".join(rules) + effects


def render_tokens(profile: dict) -> str:
    # This file is imported by both plain GTK 4 and the libadwaita overlay.
    # The latter uses one file across scheme and accent changes.
    tokens = []
    for name in METRICS + MIX:
        css_name = re.sub("[A-Z]", lambda m: "-" + m[0].lower(), name)
        group, unit = ("metrics", "px") if name in METRICS else ("mix", "%")
        tokens.append(f"  --themebridge-gtk-token-{css_name}: {profile[group][name]}{unit};")
    for name, value in LAYOUT.items():
        css_name = re.sub("[A-Z]", lambda m: "-" + m[0].lower(), name)
        tokens.append(f"  --tb-{css_name}: {value}px;")
    drawing = drawing_style(profile)
    if drawing in ("relaxed", "tinted"):
        mix = profile["mix"]
        hover = "currentColor" if drawing == "relaxed" else "@accent_bg_color"
        tokens.append(f"  --tb-hover-ink: {hover};")
        press = press_weight(mix["hover"], mix["selected"])
        tokens.append(f"  --tb-press-weight: {press}%;")
        pressed = pressed_weight(mix["selected"], mix["selectedHover"])
        tokens.append(f"  --themebridge-gtk-press-weight: {pressed}%;")
    if "relaxed.css" in overlay_sheets(profile):
        tokens.extend([f"  --tb-compact-height: {NATIVE_METRICS['controlHeight']}px;",
                       f"  --tb-compact-radius: {NATIVE_METRICS['radius']}px;"])
    if drawing not in NATIVE_DRAWINGS:
        tokens.extend([f"  --tb-button-hover: {BUTTON_HOVER}%;",
                       f"  --tb-button-press: {BUTTON_PRESS}%;",
                       f"  --tb-primary-limit: {PRIMARY_LIMIT};"])
    if drawing in _SEARCH_INSET:
        tokens.append("  --tb-search-bg: color-mix(in srgb, currentColor 10%, transparent);")
        tokens.append(f"  --tb-search-inset: {_SEARCH_INSET[drawing]}px;")
    css = "".join(f'@import url("{name}");\n' for name in overlay_sheets(profile))
    # 无视觉副作用的加载标记，可以区分原生继承和文件未加载。
    css += "@define-color tb_profile_loaded #010203;\n"
    css += ":root {\n" + "\n".join(tokens) + "\n}\n"
    if drawing in NATIVE_DRAWINGS:
        css += _native_overrides(profile)
    for scheme in ("light", "dark"):
        palette = profile["palette"][scheme]
        button = navigation_css(profile, scheme) + _button_css(profile, scheme)
        if drawing in NATIVE_DRAWINGS:
            overrides = _native_palette(profile, scheme) + button
            if overrides:
                css += f"@media (prefers-contrast: no-preference) and (prefers-color-scheme: {scheme}) {{\n"
                css += overrides + "}\n"
            continue
        colors = _colors(palette)
        css += f"@media (prefers-contrast: no-preference) and (prefers-color-scheme: {scheme}) {{\n"
        css += _named(colors) + ":root {\n"
        colors.update(border_color=palette["border"], tb_button=palette["button"], tb_muted=palette["muted"])
        css += _variables(colors)
        css += "}\n" + button + "}\n"
    return css


def render_overlay(source: Path, target: Path, profile: dict):
    """A libadwaita thumbnail only needs the overlay and its profile variables."""
    css = target / "gtk-4.0"
    css.mkdir()
    for name in ("accent-widgets.css", *overlay_sheets(profile)):
        (css / name).write_text(relocate((source / "gtk-4.0" / name).read_text(), source))
    (css / "tokens.css").write_text(render_tokens(profile))


def _gtk3_cards(size):
    return f"""list.boxed-list, list.content, popover.background {{ border-radius: {size['cardRadius']}px; }}
list.boxed-list > row:first-child:not(.expander), list.content > row:first-child:not(.expander) {{
  border-top-left-radius: {size['cardRadius']}px;
  border-top-right-radius: {size['cardRadius']}px;
  -gtk-outline-top-left-radius: {size['cardRadius']}px;
  -gtk-outline-top-right-radius: {size['cardRadius']}px;
}}
list.boxed-list > row:last-child:not(.expander), list.content > row:last-child:not(.expander) {{
  border-bottom-left-radius: {size['cardRadius']}px;
  border-bottom-right-radius: {size['cardRadius']}px;
  -gtk-outline-bottom-left-radius: {size['cardRadius']}px;
  -gtk-outline-bottom-right-radius: {size['cardRadius']}px;
}}"""


def _gtk3_geometry(size, native):
    css = f"""
headerbar:not(.default-decoration), .titlebar:not(headerbar):not(.default-decoration) {{ min-height: {size['barHeight']}px; }}
"""
    css += _gtk3_controls(size, native)
    if native and any(size[k] != NATIVE_METRICS[k] for k in ("controlHeight", "radius")):
        # 工具项可能用额外的 box 或 grid 包住图标按钮和下拉箭头。
        # GTK 3 的 :not() 不能排除祖先，在这些容器内按标准尺寸重画同一组控件。
        css += _gtk3_controls(NATIVE_METRICS, native, compact=True)
    return css


def _gtk3_controls(size, native, *, compact=False):
    parents = ("box", "grid")
    if native and not compact:
        parents += ("buttonbox.dialog-action-area",)
    if compact:
        bars = ("toolbar", "headerbar", "actionbar", ".primary-toolbar", ".toolbar")
        nested = [f"{bar} {parent}" for bar in bars for parent in parents]
        parents = nested + [f"{parent}{bar}" for bar in bars if bar.startswith(".") for parent in parents]

    def selectors(*controls):
        return ",\n".join(f"{parent}:not(.linked) > {control}"
                           for control in controls for parent in parents)

    radius = size["radius"]
    exclude = ":not(.flat)" if native else ""
    shape = ":not(.circular):not(.pill):not(.osd)"
    text = "button.text-button" + exclude + shape
    image = "button.image-button:not(.flat)" + shape
    icon = "button.image-button:not(.text-button):not(.flat)" + shape
    css = f"""{selectors(text, image)} {{
  min-height: {size['controlHeight'] - 10}px;
  border-radius: {radius}px;
  -gtk-outline-radius: {radius if native else radius - 2}px;
}}
{selectors(icon)} {{
  min-width: {size['controlHeight'] - 10}px;
}}
{selectors("entry:not(.flat):not(.osd)")} {{
  min-height: {size['controlHeight'] - 2}px;
  border-radius: {radius}px;
}}
"""
    if native:
        # 普通按钮向内描边，主按钮的焦点框在外侧，含 1px 间隙和 2px 描边。
        css += f"""{selectors("button.suggested-action:focus:not(.flat)" + shape)} {{
  -gtk-outline-radius: {radius + 3}px;
}}
"""
    return css


def _gtk3_surfaces(colors, mix, changed, dark):
    # 不能改写 view_bg_color，文档、图像和其他自绘视图也使用它。
    def weight(role):
        return surface_weight(mix["surface"], role, dark) / 100

    if mix["surface"] and "base" not in changed:
        base = DARK_CARD if dark else "#ffffff"
        colors["card_bg_color"] = f"mix({base}, @accent_bg_color, {weight('card')})"
    if "view" not in changed:
        colors["tb_browse"] = f"mix(@view_bg_color, @accent_bg_color, {weight('browse')})"
    else:
        colors["tb_browse"] = "@view_bg_color"
    colors.update(tb_tab_bar="@tb_toolbar",
                  tb_tab_checked=f"alpha(@accent_bg_color, {weight('tab')})",
                  tb_tab_checked_hover="@tb_selected_hover", tb_tab_checked_active="@tb_selected_active")


def _gtk3_states(colors, mix, drawing, dark, text_alpha):
    variant = drawing in ("relaxed", "tinted")
    view = "@tb_browse" if variant else "@view_bg_color"
    for name, role in (("selected", "selected"), ("selected_hover", "selectedHover")):
        ratio = mix[role] / 100
        colors["tb_" + name] = f"alpha(@accent_bg_color, {ratio})"
        colors["tb_tree_" + name] = f"mix({view}, @accent_bg_color, {ratio})"
    colors["tb_tree_hover"] = f"mix({view}, @window_fg_color, {0.04 if dark else 0.032})"
    if variant or mix["hover"] != NATIVE_STATES["hover"]:
        ink = "@window_fg_color" if drawing == "relaxed" else "@accent_bg_color"
        hover = mix["hover"] / 100
        # 普通行直接叠色，树表则预混到底色里。预混时须先计入前景本身的透明度。
        tree_hover = round(hover * text_alpha, 5) if drawing == "relaxed" else hover
        colors.update(tb_state_hover=f"alpha({ink}, {hover})",
                      tb_tree_hover=f"mix({view}, {ink}, {tree_hover})",
                      tb_row_hover="@tb_state_hover", tb_boxed_hover="@tb_state_hover",
                      tb_toggle_hover="@tb_state_hover")
    if variant:
        press = press_weight(mix["hover"], mix["selected"]) / 100
        pressed = pressed_weight(mix["selected"], mix["selectedHover"]) / 100
        colors.update(tb_state_active=f"alpha(@accent_bg_color, {press})",
                      tb_selected_active=f"alpha(@accent_bg_color, {pressed})",
                      tb_row_active="@tb_state_active", tb_tab_active="@tb_state_active",
                      tb_checked="@tb_selected", tb_checked_hover="@tb_selected_hover",
                      tb_checked_active="@tb_selected_active", tb_toggle_pressed="@tb_state_active",
                      tb_toggle="@tb_selected", tb_toggle_checked_hover="@tb_selected_hover",
                      tb_toggle_active="@tb_selected_active")


def _gtk3_tree_fill(fill, lift):
    # GTK 3 没有对比色函数。应用可强制 treeview 黑字，主题层只能调整行底色。
    # 8 位 RGB 的最小非零 HSL 亮度为 1/510，故 shade 将非黑前景变为白色。
    # GTK 3 的 mix 允许外推。此式等于 fill + (white - 前景掩码) * lift，
    # 仅在纯黑前景下提亮，灰色、语义色和正常白字均保留原底色。
    return f"mix(shade(currentColor, 510), mix({fill}, white, {lift / (1 + lift)}), {1 + lift})"


def _gtk3_native(profile, dark):
    # GTK 3 用命名色模拟半透明前景，不能先把文字色混到窗口底色再叠到卡片上。
    palette = profile["palette"]["dark" if dark else "light"]
    changed = native_colors(palette, dark)
    tint = _window_tint(profile, changed)
    custom_tree = any(key in changed for key in ("view", "text", "accent"))
    text_alpha = 1 if dark or "text" in changed else 0.8
    changed.setdefault("text", "white" if dark else "rgba(0, 0, 6, 0.8)")
    colors = _colors(changed)
    size, mix = profile["metrics"], profile["mix"]
    drawing = drawing_style(profile)
    variant = drawing in ("relaxed", "tinted")
    bar = pane = mix["surface"] / 100
    if variant:
        bar = surface_weight(mix["surface"], "bar", dark) / 100
        pane = surface_weight(mix["surface"], "sidebar", dark) / 100
        _gtk3_surfaces(colors, mix, changed, dark)
    sidebar, secondary = (changed.get("window", color) for color in SIDEBARS[dark])
    colors.update(headerbar_bg_color=f"mix({palette['base']}, @accent_bg_color, {bar})",
                  secondary_sidebar_bg_color=f"mix({secondary}, @accent_bg_color, {pane})",
                  sidebar_bg_color=f"mix({sidebar}, @accent_bg_color, {pane})",
                  tb_toolbar=f"mix(@window_bg_color, @accent_bg_color, {bar})",
                  tb_selected_ink=f"mix(@window_fg_color, @accent_color, {mix['selectedText'] / 100})")
    if "border" in changed:
        colors.update(tb_border=changed["border"], tb_borders=changed["border"], tb_linked_border=changed["border"])
    if "button" in changed:
        colors["tb_normal"] = changed["button"]
    _gtk3_states(colors, mix, drawing, dark, text_alpha)
    if not variant and not custom_tree and not mix["selectedText"]:
        # libadwaita 的文件选择器单独采用中性选区及焦点，其他树表沿用系统强调色。
        colors["tb_file_focus"] = "#cecece" if dark else "#636363"
        for key, role in (("selected", "selected"), ("selected_hover", "selectedHover")):
            colors["tb_file_" + key] = f"mix(@view_bg_color, #959595, {mix[role] / 100})"
    if dark and not custom_tree and not mix["selectedText"]:
        colors["tb_tree_row"] = "@tb_browse" if variant else "@view_bg_color"
        colors["tb_tree_backdrop"] = "mix(@view_fg_color, @view_bg_color, 0.88)"
        # 纯黑字落在原生深色树表时，常态底色从 #1d1d20 提到 #79797c。
        # 选中与失焦选区分别保留色调和中性反馈，不能和常态混在一起。
        for key in ("tb_tree_row", "tb_tree_hover"):
            colors[key] = _gtk3_tree_fill(colors[key], 0.36)
        for key in ("tb_tree_selected", "tb_tree_selected_hover", "tb_tree_backdrop"):
            colors[key] = _gtk3_tree_fill(colors[key], 0.5)
    css = _GTK3_MARKER + _named(colors) + _gtk3_geometry(size, native=True)
    if tint:
        css += f"{_WINDOW}, dialog.background {{ background-color: mix(@window_bg_color, @accent_bg_color, {tint / 100}); }}\n"
    if size["cardRadius"] != NATIVE_METRICS["cardRadius"]:
        css += _gtk3_cards(size) + "\n"
    if "muted" in changed:
        css += f"label.dim-label {{ color: {changed['muted']}; opacity: 1; }}\n"
    if not variant:
        # 显式修改列表状态时，导航行和普通行使用同一参数。
        for field, state, color in (("selected", ":not(:hover)", "tb_selected"),
                                     ("selectedHover", ":hover", "tb_selected_hover")):
            if mix[field] != NATIVE_STATES[field]:
                css += (f"list.navigation-sidebar > row:selected:not(:active):not(:disabled){state} "
                        f"{{ background-color: @{color}; }}\n")
    if mix["selectedText"]:
        css += "list:not(.osd) > row:selected:not(.expander):not(:disabled) { color: @tb_selected_ink; }\n"
    if drawing == "relaxed" or size["controlHeight"] != NATIVE_METRICS["controlHeight"]:
        # GTK 4 路径栏的视图切换按钮决定整栏高度，GTK 3 只有连体路径按钮。
        css += f"filechooser #pathbarbox .path-bar {{ min-height: {size['controlHeight']}px; }}\n"
        padding = max(2, 2 + (size["controlHeight"] - NATIVE_METRICS["controlHeight"]) / 2)
        css += f"""list.boxed-list:not(.rich-list):not(.data-table):not(.navigation-sidebar) > row:not(.expander):not(.entry):not(.spin):not(.combo):not(.button):not(.property):not(.separator),
list.content:not(.rich-list):not(.data-table):not(.navigation-sidebar) > row:not(.expander):not(.entry):not(.spin):not(.combo):not(.button):not(.property):not(.separator) {{
  padding-top: {padding:g}px;
  padding-bottom: {padding:g}px;
}}
"""
    return css


def _gtk3_profile(profile, dark):
    # GTK 3 has no CSS variables. Rebind named colors and specialize the
    # common controls without changing linked, circular or status buttons.
    palette = profile["palette"]["dark" if dark else "light"]
    colors = _colors(palette)
    size, mix = profile["metrics"], profile["mix"]
    surface = mix["surface"] / 100
    colors.update(headerbar_bg_color=f"mix({palette['base']}, @accent_bg_color, {surface})",
                  sidebar_bg_color=f"mix(@window_bg_color, @accent_bg_color, {surface})",
                  secondary_sidebar_bg_color="@sidebar_bg_color",
                  tb_toolbar="@sidebar_bg_color",
                  tb_button_hover=f"mix({palette['button']}, @window_fg_color, {BUTTON_HOVER / 100})",
                  tb_button_pressed=f"mix({palette['button']}, @window_fg_color, {BUTTON_PRESS / 100})",
                  tb_border=palette["border"], tb_borders=palette["border"],
                  tb_selected_ink=f"mix(@window_fg_color, @accent_color, {mix['selectedText'] / 100})")
    if "accent" in palette:
        colors["tb_suggested"] = suggested_color(palette["accent"])
    for name, role in (("hover", "hover"), ("selected", "selected"), ("selected_hover", "selectedHover")):
        ratio = mix[role] / 100
        colors["tb_" + name] = f"alpha(@accent_bg_color, {ratio})"
        colors["tb_tree_" + name] = f"mix(@view_bg_color, @accent_bg_color, {ratio})"
    search = ""
    drawing = drawing_style(profile)
    if drawing in _SEARCH_INSET:
        # GTK 3 的边框占用一像素。
        inset = _SEARCH_INSET[drawing] - 1
        search = f"""
box:not(.linked) > entry.search:not(.flat):not(.osd):not(.error):not(.warning):not(.success):not(:disabled),
grid:not(.linked) > entry.search:not(.flat):not(.osd):not(.error):not(.warning):not(.success):not(:disabled) {{
  background-color: alpha(@window_fg_color, 0.1);
  padding-left: {inset}px;
  padding-right: {inset}px;
}}
"""
    return _GTK3_MARKER + _named(colors) + _gtk3_geometry(size, native=False) + f"""box:not(.linked) > entry:not(.flat):not(.osd):not(.error):not(.warning):not(.success):not(:disabled),
grid:not(.linked) > entry:not(.flat):not(.osd):not(.error):not(.warning):not(.success):not(:disabled),
box:not(.linked) > button.text-button:not(.flat):not(.suggested-action):not(.destructive-action):not(.osd):not(:checked):not(:hover):not(:active):not(:disabled),
grid:not(.linked) > button.text-button:not(.flat):not(.suggested-action):not(.destructive-action):not(.osd):not(:checked):not(:hover):not(:active):not(:disabled) {{
  background-color: {palette['button']};
}}{search}
label.dim-label {{ color: {palette['muted']}; opacity: 1; }}
list.navigation-sidebar > row, stacksidebar row {{
  min-height: {size['controlHeight'] + 2}px;
  border-radius: {size['radius']}px;
  -gtk-outline-radius: {size['radius']}px;
}}
list.boxed-list > row:not(.expander), list.content > row:not(.expander) {{
  min-height: {size['controlHeight'] + 6}px;
}}
list:not(.osd) > row:selected:not(.expander) {{
  border-radius: {size['radius']}px;
  -gtk-outline-radius: {size['radius']}px;
}}
{_gtk3_cards(size)}
"""


def gtk3_overrides(profile: dict, dark: bool) -> str:
    render = _gtk3_native if drawing_style(profile) in NATIVE_DRAWINGS else _gtk3_profile
    mode = "dark" if dark else "light"
    return render(profile, dark) + navigation_css(profile, mode, gtk3=True) + _button_css(profile, mode, gtk3=True)


def render_gtk3(template: str, profile: dict, dark: bool) -> str:
    # The bundled template already has its own profile. Remove it so a fixed
    # accent cannot leak into a theme that follows the desktop accent.
    base = template.partition(_GTK3_MARKER)[0]
    if drawing_style(profile) not in NATIVE_DRAWINGS:
        base = base.partition(NATIVE)[0]
    return base + gtk3_overrides(profile, dark)


def render_gtk(source: Path, target: Path, dark: bool, profile: dict):
    """私有目录只保存入口和个人参数。旧版自包含模板仍可使用。"""
    index = (source / "index.theme").read_text()
    (target / "index.theme").write_text(index.replace(source.name, target.name))
    shared = check_shared(source)
    for subdir in ("gtk-3.0", "gtk-4.0"):
        if shared:
            folder = target / subdir
            folder.mkdir()
            for sheet in (source / subdir).glob("*.css"):
                (folder / sheet.name).write_text(relocate(sheet.read_text(), source))
        else:
            shutil.copytree(source / subdir, target / subdir)
    (target / "gtk-4.0/tokens.css").write_text(render_tokens(profile))
    for filename in ("gtk.css", "gtk-dark.css"):
        if shared:
            # GTK 4 的局部导入也不能依赖即将撤下的公开名称。
            sheet4 = target / "gtk-4.0" / filename
            css = sheet4.read_text()
            for local in ("libadwaita.css", "libadwaita-tweaks.css", "accent-widgets.css",
                          "tokens.css", *OVERLAY_TEMPLATES):
                pattern = rf"""@import url\(["']{re.escape(local)}["']\);"""
                css = re.sub(pattern, lambda _: (sheet4.parent / local).read_text(), css)
            sheet4.write_text(css)
        sheet = target / "gtk-3.0" / filename
        sheet.write_text(render_gtk3(sheet.read_text(), profile, dark or filename == "gtk-dark.css"))
