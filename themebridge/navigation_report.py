# SPDX-License-Identifier: GPL-3.0-or-later
"""按主题声明和显式输入解释单个导航项，独立报告引擎接入情况。"""
from .capabilities import FRAMEWORKS, query
from .navigation import BASE, resolve_navigation
from .navigation_layout import layout_navigation
from .navigation_states import evaluate, replay

EFFECT = "navigation.layout"


def _origin(field, data, name, accent):
    """把当前变体内的相对来源还原成主题或项目参数的路径。"""
    if field.startswith("accent."):
        return "tokens.json.accents." + accent + "." + field.split(".")[1]
    if not field.startswith(("palette.", "mix.")) and field != "drawingStyle":
        return field
    for path, layer in ((f"variants.{name}", data["variants"][name]), ("defaults", data["defaults"])):
        for key in field.split("."):
            if key not in layer:
                break
            layer = layer[key]
        else:
            return path + "." + field
    return "tokens.json." + field


def _paint(layout, values, colors):
    r = layout["rects"]
    radius = layout["radius"]
    ink = colors["values"]
    steps = [
        dict(op="clip", rect=r["clip"], radius=radius),
        dict(op="fill", rect=r["selection"], radius=radius, color=ink["fill"]),
    ]
    if colors["visible"]["border"]:
        steps.append(dict(op="stroke", rect=r["item"], radius=radius,
                          width=values["stroke"], color=ink["border"]))
    steps.append(dict(op="icon", rect=r["icon"], color=ink["icon"]))
    steps.append(dict(op="label", rect=r["label"], lines=layout["lines"], color=ink["text"]))
    if colors["visible"]["focus"]:
        steps.append(dict(op="focus", rect=r["focus"], width=values["focusWidth"],
                          radius=max(0, radius - values["focusInset"]), color=ink["focus"]))
    steps.append(dict(op="restore"))
    return steps


def inspect_navigation(data, tokens, name, variant, *, orientation, width, advances, line_height,
                       ascent, scale, direction, mode, accent, high_contrast, state=None, events=None):
    path = f"variants.{name}"
    navigation = variant["controls"].get("navigation")
    if navigation is None:
        navigation = resolve_navigation(data["defaults"], data["variants"][name], path)
    if orientation not in navigation:
        raise ValueError("input.orientation 请选择 horizontal 或 vertical")
    if accent not in tokens["accents"]:
        raise ValueError("input.accent 请使用 tokens.json 中的强调色标识")
    row = navigation[orientation]
    values = row["values"]
    layout = layout_navigation(values, orientation, width=width, advances=advances,
                               line_height=line_height, ascent=ascent, direction=direction, scale=scale)
    if events is not None:
        if state is not None or not events or len(events) > 64:
            raise ValueError("input.events 请单独提供 1 至 64 步，不要同时指定 state")
        sequence = replay(events)
    else:
        sequence = [dict(state="normal" if state is None else state)]
    frames = []
    for step in sequence:
        colors = evaluate(row, variant, tokens["accents"][accent], step["state"],
                          mode=mode, high_contrast=high_contrast)
        colors["sources"] = {key: [_origin(s, data, name, accent) for s in paths]
                             for key, paths in colors["sources"].items()}
        frames.append(step | colors | {"paint": _paint(layout, values, colors)})

    profile = {"style": name, **variant}
    engines = query(profile, effects=(EFFECT,))["frameworks"]
    return {
        "component": "settings.sidebar.navigation", "base": BASE, "variant": name,
        "input": dict(orientation=orientation, width=width, advances=advances, lineHeight=line_height,
                      ascent=ascent, scale=scale, direction=direction, mode=mode,
                      accent=accent, highContrast=high_contrast),
        "values": values, "sources": row["sources"], "layout": layout, "frames": frames,
        "colorInput": dict(palette=variant["palette"][mode], mix=variant["mix"],
                           accent=tokens["accents"][accent]),
        "navigationSupport": {key: engines[key]["navigation"] for key in FRAMEWORKS},
        "engineSupport": {key: engines[key]["unsupportedEffects"].get(EFFECT, "supported")
                          for key in FRAMEWORKS},
    }
