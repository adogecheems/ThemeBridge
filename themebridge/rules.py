# SPDX-License-Identifier: GPL-3.0-or-later
"""版本 1 的公共字段规则。Python 直接使用，tools/tokens.py 同步生成 Qt 校验表。"""
import json
import re

VERSION = 1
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
            return value  # 版本 1 的字段均不接受数组。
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
        raise ValueError(f"version 只支持整数 {VERSION}")


def validate_palette(palette):
    keys(palette, MODES, "palette")
    fixed = any(isinstance(colors, dict) and any(role in colors for role in FIXED)
                for colors in palette.values())
    roles = ROLES + FIXED if fixed else ROLES
    for mode in MODES:
        colors = palette[mode]
        keys(colors, roles, f"palette.{mode}")
        for role in roles:
            value = colors[role]
            if not isinstance(value, str) or not re.fullmatch(RGB, value):
                raise ValueError(f"palette.{mode}.{role} 应为 #RRGGBB")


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


def validate_profile(profile, expected_style=None):
    """检查交给引擎的个人主题配置。早期部署的版本 1 配置省略了 version。"""
    if isinstance(profile, dict) and "version" in profile:
        validate_version(profile["version"])
    keys(profile, PROFILE_FIELDS, "", ("version", "drawingStyle"))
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
