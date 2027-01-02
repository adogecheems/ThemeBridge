# SPDX-License-Identifier: GPL-3.0-or-later
"""离线解析设置导航的状态覆盖、颜色与键鼠输入。"""
import re

from .rules import FIXED, MODES, RGB, ROLES, field_path, keys, validate_colors
from .visual import press_weight, pressed_weight

FIELDS = ("fill", "text", "icon", "border", "focus")
FLAGS = ("selected", "hover", "pressed", "focus", "disabled", "inactive")
# 按下时使用独立反馈。失活或禁用时仍保留选区。
STATES = tuple(
    "+".join(filter(None, (selection, interaction))) or "normal"
    for selection in ("", "selected")
    for interaction in ("", "hover", "pressed", "focus", "hover+focus", "pressed+focus",
                        "disabled", "inactive", "disabled+inactive")
)


def _canonical(state, path):
    if state == "normal":
        return state
    parts = state.split("+") if isinstance(state, str) else []
    ordered = [flag for flag in FLAGS if flag in parts]
    name = "+".join(ordered)
    if name not in STATES or len(ordered) != len(parts):
        raise ValueError(f"{path} 状态组合无效，请单用 normal 或以 + 连接不同状态 "
                         f"{', '.join(FLAGS)}。pressed 代替 hover，disabled 和 inactive "
                         "仅能与 selected 或彼此组合")
    return name


def validate_ink(color, source):
    if not isinstance(color, str) or not (
            re.fullmatch(RGB, color) or color.startswith("@") and color[1:] in ROLES + FIXED):
        raise ValueError(f"{source} 请填写 #RRGGBB 或 @色板角色")


def _merge_rules(layers):
    """变体逐字段覆盖默认层相同条件下的声明。"""
    rules = {}
    for layer, prefix in layers:
        path = prefix + ".states"
        patches = layer.get("states", {})
        if not isinstance(patches, dict):
            raise ValueError(f"{path} 应为对象")
        seen = {}
        for name, patch in patches.items():
            origin = field_path(path, name)
            selector = _canonical(name, origin)
            if selector in seen:
                raise ValueError(f"{origin} 与 {seen[selector]} 重复，请合并为 {selector}")
            seen[selector] = origin
            keys(patch, (), origin, FIELDS)
            if not patch:
                raise ValueError(f"{origin} 请至少指定一个颜色字段")
            rule = rules.setdefault(selector, {})
            for field, color in patch.items():
                source = f"{origin}.{field}"
                validate_ink(color, source)
                rule[field] = (color, source)

    return rules


def resolve_states(layers):
    """为每个可达状态逐字段检查同优先级冲突。"""
    rules = _merge_rules(layers)
    resolved = {}
    for name in STATES:
        active = set(name.split("+"))
        values, sources = {}, {}
        matching = [key for key in sorted(rules) if set(key.split("+")) <= active]
        for field in FIELDS:
            applicable = [key for key in matching if field in rules[key]]
            if not applicable:
                continue
            rank = max(key.count("+") for key in applicable)
            winners = [rules[key][field] for key in applicable if key.count("+") == rank]
            sources[field] = [source for _, source in winners]
            if len({color for color, _ in winners}) > 1:
                raise ValueError(" 和 ".join(sources[field]) + f" 冲突，请指定 states.{name}.{field}")
            values[field] = winners[0][0]
        resolved[name] = {"values": values, "sources": sources}
    return resolved


def _blend(background, foreground, percent):
    def channel(i):
        a, b = (int(color[i:i + 2], 16) for color in (background, foreground))
        return (a * (100 - percent) + b * percent + 50) // 100

    return "#" + "".join(f"{channel(i):02x}" for i in (1, 3, 5))


def _fill_weight(mix, flags):
    selected = "selected" in flags
    if "pressed" in flags:
        if selected:
            return ("selected", "selectedHover"), pressed_weight(mix["selected"], mix["selectedHover"])
        return ("hover", "selected"), press_weight(mix["hover"], mix["selected"])
    if "hover" in flags:
        role = "selectedHover" if selected else "hover"
        return (role,), mix[role]
    if selected:
        return ("selected",), mix["selected"]
    return (), 0


def _base_colors(variant, accent, mode, flags, blend):
    palette, mix = variant["palette"][mode], variant["mix"]
    origins = {role: f"palette.{mode}.{role}" for role in palette}
    if "accent" not in palette:
        keys(accent, ("fill", mode), "accent", ("label", *MODES))
        validate_colors({k: accent[k] for k in ("fill", mode)}, "accent", ("fill", mode))
        palette = palette | {"accent": accent["fill"], "ink": accent[mode]}
        origins.update(accent="accent.fill", ink=f"accent.{mode}")

    selected = "selected" in flags
    roles, weight = _fill_weight(mix, flags)
    foreground = "muted" if {"inactive", "disabled"} & flags else "text"
    neutral_hover = "hover" in flags and not selected and variant.get("drawingStyle") == "relaxed"
    tint = "text" if neutral_hover else "accent"
    values = dict(fill=blend(palette["window"], palette[tint], weight),
                  text=palette[foreground], border=palette["border"], focus=palette["ink"])
    sources = dict(fill=[origins["window"]], text=[origins[foreground]],
                   border=[origins["border"]], focus=[origins["ink"]])
    if roles:
        sources["fill"].extend([origins[tint], *("mix." + role for role in roles)])
        if tint == "text":
            sources["fill"].append("drawingStyle")
    if selected and foreground == "text":
        values["text"] = blend(values["text"], palette["ink"], mix["selectedText"])
        sources["text"].extend([origins["ink"], "mix.selectedText"])
    return values, sources, palette, origins


def _contrast(mode, flags):
    paper, ink = ("#ffffff", "#000000") if mode == "light" else ("#000000", "#ffffff")
    if "selected" in flags:
        paper, ink = ink, paper
    weight = 25 if "pressed" in flags else 12 if "hover" in flags else 0
    text = _blend(ink, paper, 35) if {"disabled", "inactive"} & flags else ink
    return dict(fill=_blend(paper, ink, weight), text=text, border=ink, focus=ink)


def evaluate(row, variant, accent, state="normal", *, mode="light", high_contrast=False, blend=_blend):
    """row 是单个排列的解析结果。accent 使用 tokens.json 中一种强调色的完整记录。"""
    state = _canonical(state, "state")
    if mode not in MODES or type(high_contrast) is not bool:
        raise ValueError("mode 应为 light 或 dark，high_contrast 应为布尔值")
    flags = set(state.split("+"))
    if high_contrast:
        values = _contrast(mode, flags)
        values["icon"] = values["text"]
        sources = {key: [f"highContrast.{mode}.{state}.{key}"] for key in FIELDS}
    else:
        values, sources, palette, origins = _base_colors(variant, accent, mode, flags, blend)
        # 两个前景色共用基础色，随后独立接收状态覆盖。
        values["icon"] = values["text"]
        sources["icon"] = list(sources["text"])
        patch = row["states"][state]
        for key, color in patch["values"].items():
            sources[key] = list(patch["sources"][key])
            if color.startswith("@"):
                role = color[1:]
                color = palette[role]
                sources[key].append(origins[role])
            values[key] = color
    visible = dict(fill=True, text=True, icon=True, border=row["values"]["stroke"] > 0, focus="focus" in flags)
    return dict(state=state, values=values, sources=sources, visible=visible)


def replay(events, *, selected=False):
    """按单项事件复算可见状态。释放只提交在项内开始且仍有效的按下。"""
    if type(selected) is not bool:
        raise ValueError("selected 应为布尔值")
    inside = keyboard = disabled = inactive = False
    held = None
    frames = []
    for index, event in enumerate(events):
        activated = False
        if event in ("enter", "leave", "pointer"):
            keyboard = False
            if held == "key":
                held = None
            if event != "pointer":
                inside = event == "enter"
        elif event == "press":
            keyboard = False
            held = "pointer" if inside and not (disabled or inactive) else None
        elif event == "keyboard":
            keyboard = not (disabled or inactive)
            if held == "pointer":
                held = None
        elif event == "key-down":
            if keyboard and not (disabled or inactive):
                held = "key"
        elif event in ("release", "key-up"):
            if (event == "release" and held == "pointer") or (event == "key-up" and held == "key"):
                activated = held == "key" or inside
                selected = selected or activated
                held = None
        elif event in ("cancel", "blur"):
            held = None
            if event == "blur":
                keyboard = False
        elif event in ("disable", "enable"):
            disabled = event == "disable"
            if disabled:
                held = None
                keyboard = False
        elif event in ("deactivate", "activate"):
            inactive = event == "deactivate"
            if inactive:
                held = None
        else:
            raise ValueError(f"events[{index}] 未知导航事件 {event!r}")
        flags = ["selected"] if selected else []
        if disabled or inactive:
            if disabled:
                flags.append("disabled")
            if inactive:
                flags.append("inactive")
        else:
            if inside or held == "key":
                flags.append("pressed" if held else "hover")
            if keyboard:
                flags.append("focus")
        frames.append(dict(event=event, state="+".join(flags) or "normal", activated=activated))
    return frames
