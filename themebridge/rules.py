# SPDX-License-Identifier: GPL-3.0-or-later
"""版本 2 的公共字段规则。Python 直接使用，tools/tokens.py 同步生成 Qt 校验表。"""
import json
import re

VERSION = 2
ACCENTS = "blue teal green yellow orange red pink purple slate".split()
COLORS = ("fill", "light", "dark")
IDENTIFIER = r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*"
ID_LIMIT = 32
RGB = r"#[0-9a-fA-F]{6}"
MODES = ("light", "dark")
ROLES = ("window", "base", "view", "text", "muted", "button", "border")
FIXED = ("accent", "ink")
NUMBERS = {
    "metrics": {"radius": (4, 256), "cardRadius": (1, 256),
                "controlHeight": (26, 256), "barHeight": (1, 256)},
    "mix": dict.fromkeys(("surface", "hover", "selected", "selectedHover", "selectedText"), (0, 100)),
}
# 左侧尺寸乘以系数后不能大于右侧尺寸。
BOUNDS = (("radius", 1, "cardRadius"), ("radius", 2, "controlHeight"),
          ("controlHeight", 1, "barHeight"))
PROFILE_FIELDS = ("style", *NUMBERS, "palette")


def field_path(section, key):
    if not key or not key.isprintable():
        key = ascii(key)
    if len(key) > 80:
        key = key[:80] + "…"
    return f"{section}.{key}" if section else key


def parse_json(text):
    """保留键的顺序和重复项，沿原始路径报告重复字段。"""
    class Pairs(list):
        pass

    def unpack(value, path):
        if not isinstance(value, Pairs):
            return value  # 版本 2 的字段均不接受数组。
        data = {}
        for key, item in value:
            field = field_path(path, key)
            if key in data:
                raise ValueError(f"{field} 是重复字段")
            data[key] = unpack(item, field)
        return data

    return unpack(json.loads(text, object_pairs_hook=Pairs), "")


def keys(data, required, section, optional=()):
    if not isinstance(data, dict):
        raise ValueError(f"{section or '主题配置'} 应为对象")
    for name in required:
        if name not in data:
            raise ValueError(f"缺少字段 {field_path(section, name)}")
    for name in data:
        if name not in required and name not in optional:
            raise ValueError(f"未知字段 {field_path(section, name)}")


def validate_version(version):
    if type(version) is not int or version != VERSION:
        raise ValueError(f"version 不受支持，请使用整数 {VERSION}")


def _validate_color(value, path):
    if not isinstance(value, str) or not re.fullmatch(RGB, value):
        raise ValueError(f"{path} 应为 #RRGGBB")


def validate_colors(colors, path, required, optional=()):
    keys(colors, required, path, optional)
    for name, value in colors.items():
        _validate_color(value, f"{path}.{name}")


def validate_palette(palette, path="palette"):
    keys(palette, MODES, path)
    fixed = any(isinstance(colors, dict) and any(role in colors for role in FIXED)
                for colors in palette.values())
    roles = ROLES + FIXED if fixed else ROLES
    for mode in MODES:
        validate_colors(palette[mode], f"{path}.{mode}", roles)


def validate_parameters(data, prefix=""):
    """先补齐变体继承的默认值，再校验完整的尺寸关系。"""
    for group, ranges in NUMBERS.items():
        values = data[group]
        keys(values, ranges, prefix + group)
        for role, (lower, upper) in ranges.items():
            number = values[role]
            if type(number) is not int or not lower <= number <= upper:
                raise ValueError(f"{prefix}{group}.{role} 应为 {lower} 到 {upper} 之间的整数")
    metrics = data["metrics"]
    for left, factor, right in BOUNDS:
        if metrics[left] * factor > metrics[right]:
            limit = "的一半" if factor == 2 else ""
            raise ValueError(f"{prefix}metrics.{left} 不能超过 {prefix}metrics.{right}{limit}")


def valid_id(value):
    return isinstance(value, str) and len(value) <= ID_LIMIT and re.fullmatch(IDENTIFIER, value) is not None


def validate_tokens(data):
    keys(data, ("accents", "metrics", "mix"), "tokens.json")
    keys(data["accents"], ACCENTS, "accents")
    for name, entry in data["accents"].items():
        keys(entry, ("label", *COLORS), name)
        if not isinstance(entry["label"], str) or not entry["label"].strip():
            raise ValueError(f"{name}.label 不能为空")
        for role in COLORS:
            value = entry[role]
            if not isinstance(value, str) or not re.fullmatch(RGB, value):
                raise ValueError(f"{name}.{role} 应为 #RRGGBB")
    validate_parameters(data)


def identifier(value, path="id"):
    if not valid_id(value):
        raise ValueError(f"{path} 应以小写字母开头，最多 {ID_LIMIT} 位，只能包含小写字母、数字和分隔用的连字符")
    return value


def label(value, path="name", limit=40):
    if (not isinstance(value, str) or not value or value != value.strip()
            or len(value) > limit or not value.isprintable()):
        raise ValueError(f"{path} 应为 1 到 {limit} 个可显示字符，首尾不能有空格")
    return value


CONTROL_EFFECTS = {"button": ("gradient", "outerShadow"), "entry": ("innerShadow",), "switch": ()}
SHADOW_LIMITS = {"x": (-8, 8), "y": (-8, 8), "blur": (0, 12)}


def validate_controls(controls, path="controls", *, source=False):
    """源文件按明暗模式声明完整效果，部署快照仅携带已解析的控件。"""
    keys(controls, (), path, (*CONTROL_EFFECTS, "navigation"))
    if not source and "navigation" in controls:
        from .navigation import validate_snapshot
        validate_snapshot(controls["navigation"], path + ".navigation")
    if not source and not controls:
        raise ValueError(f"缺少字段 {path}.button")
    for control, effects in CONTROL_EFFECTS.items():
        if control not in controls:
            continue
        group = controls[control]
        section = f"{path}.{control}"
        if control == "switch":
            keys(group, ("transition",), section)
        elif control == "button":
            keys(group, (), section, ("background", "transition", *effects))
            if not source and not group:
                raise ValueError(f"缺少字段 {section}.background")
        else:
            keys(group, (), section, effects)
            if not group:
                raise ValueError(f"{section} 需要内阴影字段")
        if "transition" in group:
            duration = group["transition"]
            if type(duration) is not int or not 0 <= duration <= 2000:
                raise ValueError(f"{section}.transition 应为 0 到 2000 之间的整数毫秒")
        if "background" in group:
            validate_colors(group["background"], section + ".background", (), MODES)
        for effect in effects:
            if effect not in group:
                continue
            field = f"{section}.{effect}"
            modes = group[effect]
            keys(modes, (), field, MODES)
            if not modes:
                raise ValueError(f"{field} 需要至少一种明暗模式")
            for mode, layer in modes.items():
                location = f"{field}.{mode}"
                limits = {"opacity": (0, 100)}
                if effect == "gradient":
                    keys(layer, ("from", "to", "direction", *limits), location)
                    for stop in ("from", "to"):
                        _validate_color(layer[stop], f"{location}.{stop}")
                    if layer.get("direction") not in ("up", "down", "left", "right"):
                        raise ValueError(f"{location}.direction 应为 up、down、left 或 right")
                else:
                    limits.update(SHADOW_LIMITS)
                    keys(layer, ("color", *limits), location)
                    _validate_color(layer["color"], location + ".color")
                for key, (lower, upper) in limits.items():
                    value = layer.get(key)
                    if type(value) is not int or not lower <= value <= upper:
                        raise ValueError(f"{location}.{key} 应为 {lower} 到 {upper} 之间的整数")


def validate_profile(profile, expected_style=None):
    """检查交给引擎的个人主题配置。"""
    if isinstance(profile, dict) and "version" in profile:
        validate_version(profile["version"])
    keys(profile, ("version", *PROFILE_FIELDS), "", ("drawingStyle", "controls"))
    if "drawingStyle" in profile and not valid_id(profile["drawingStyle"]):
        raise ValueError("drawingStyle 应为有效的绘制风格标识")
    style = profile["style"]
    if not isinstance(style, str) or not style.startswith("user-") or len(style) > 6 + 2 * ID_LIMIT:
        raise ValueError("style 应为个人主题的风格标识")
    parts = style[5:]
    if not any(c == "-" and valid_id(parts[:i]) and valid_id(parts[i + 1:])
               for i, c in enumerate(parts)):
        raise ValueError("style 应包含有效的主题和变体标识")
    if expected_style is not None and style != expected_style:
        raise ValueError("style 与请求的风格标识不符")
    validate_parameters(profile)
    validate_palette(profile["palette"])
    if "controls" in profile:
        validate_controls(profile["controls"])
