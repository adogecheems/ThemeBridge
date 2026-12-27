# SPDX-License-Identifier: GPL-3.0-or-later
"""解析版本 2 主题定义，按变体返回独立的参数字典。"""
import re

from themebridge.catalog import validate_tokens
from themebridge.packages import identifier, label
from themebridge.rules import FIXED, MODES, NUMBERS, RGB, ROLES, field_path, keys, validate_parameters


def _merge_group(base, overrides, group, path):
    fields = overrides.get(group, {})
    if not isinstance(fields, dict):
        raise ValueError(f"{path}.{group} 应为对象")
    return base.get(group, {}) | fields


def _colors(colors, path, required, optional=()):
    keys(colors, required, path, optional)
    for name, value in colors.items():
        if not isinstance(value, str) or not re.fullmatch(RGB, value):
            raise ValueError(f"{path}.{name} 应为 #RRGGBB")


def _palette(base, overrides, path):
    keys(overrides, () if base else MODES, path, MODES)
    palette = {mode: _merge_group(base, overrides, mode, path) for mode in MODES}
    fixed = any(role in colors for colors in palette.values() for role in FIXED)
    roles = ROLES + FIXED if fixed else ROLES
    for mode, colors in palette.items():
        _colors(colors, f"{path}.{mode}", roles)
    return palette


def _button_background(data, path):
    controls = data.get("controls", {})
    keys(controls, (), path + ".controls", ("button",))
    button = controls.get("button", {})
    keys(button, (), path + ".controls.button", ("background",))
    background = button.get("background", {})
    _colors(background, path + ".controls.button.background", (), MODES)
    return background


def _settings(base, data, path):
    settings = {group: _merge_group(base, data, group, path) for group in NUMBERS}
    validate_parameters(settings, path + ".")
    settings["palette"] = _palette(base.get("palette", {}), data.get("palette", {}), path + ".palette")
    if "drawingStyle" in data:
        settings["drawingStyle"] = identifier(data["drawingStyle"], path + ".drawingStyle")
    elif "drawingStyle" in base:
        settings["drawingStyle"] = base["drawingStyle"]
    return settings


def resolve_theme(data, tokens):
    """在应用变体覆盖前单独校验默认值，保留原始变体标识和顺序。"""
    if isinstance(data, dict) and "version" in data:
        if type(data["version"]) is not int or data["version"] != 2:
            raise ValueError("version 不受支持，请使用整数 2")
    keys(data, ("format", "version", "id", "name", "defaults", "variants"), "")
    if data["format"] != "ThemeBridge":
        raise ValueError("format 应为 ThemeBridge")
    identifier(data["id"])
    label(data["name"])
    validate_tokens(tokens)

    optional = ("drawingStyle", *NUMBERS, "controls")
    defaults = data["defaults"]
    keys(defaults, ("palette",), "defaults", optional)
    base = _settings(tokens, defaults, "defaults")
    default_background = _button_background(defaults, "defaults")

    variants = data["variants"]
    if not isinstance(variants, dict) or not 1 <= len(variants) <= 12:
        raise ValueError("variants 应包含 1 到 12 个变体")
    result = {}
    names = set()
    for key, item in variants.items():
        path = field_path("variants", key)
        identifier(key, path)
        keys(item, ("name",), path, ("description", "palette", *optional))
        name = label(item["name"], path + ".name")
        if name in names:
            raise ValueError(f"{path}.name 在该主题下存在同名变体 {name}")
        names.add(name)
        variant = _settings(base, item, path)
        variant["name"] = name
        if "description" in item:
            variant["description"] = label(item["description"], path + ".description", 240)

        # 只继承显式指定的控件颜色，缺省模式从本变体合并后的色板取值。
        background = {mode: variant["palette"][mode]["button"] for mode in MODES}
        background.update(default_background)
        background.update(_button_background(item, path))
        variant["controls"] = {"button": {"background": background}}
        result[key] = variant
    return result
