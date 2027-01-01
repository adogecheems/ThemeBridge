# SPDX-License-Identifier: GPL-3.0-or-later
"""解析版本 2 主题定义，按变体返回独立的参数字典。"""
from copy import deepcopy

from .navigation import resolve_navigation
from .rules import (CONTROL_EFFECTS, MODES, NUMBERS, field_path, identifier, keys, label, validate_controls,
                    validate_palette, validate_parameters, validate_tokens, validate_version)


def _merge_group(base, overrides, group, path):
    fields = overrides.get(group, {})
    if not isinstance(fields, dict):
        raise ValueError(f"{path}.{group} 应为对象")
    return base.get(group, {}) | fields


def _palette(base, overrides, path):
    keys(overrides, () if base else MODES, path, MODES)
    palette = {mode: _merge_group(base, overrides, mode, path) for mode in MODES}
    validate_palette(palette, path)
    return palette


def _controls(data, path):
    controls = data.get("controls", {})
    validate_controls(controls, path + ".controls", source=True)
    return controls


def _resolve_controls(defaults, overrides, palette, explicit):
    result = {}
    for control, effects in CONTROL_EFFECTS.items():
        base = defaults.get(control, {})
        delta = overrides.get(control, {})
        fields = {}
        if control == "button":
            background = {} if explicit else {mode: palette[mode]["button"] for mode in MODES}
            background.update(base.get("background", {}))
            background.update(delta.get("background", {}))
            if background:
                fields["background"] = background
        if "transition" in delta or "transition" in base:
            fields["transition"] = delta.get("transition", base.get("transition"))
        for effect in effects:
            modes = base.get(effect, {}) | delta.get(effect, {})
            if modes:
                fields[effect] = deepcopy(modes)
        if fields:
            result[control] = fields
    return result


def _settings(base, data, path):
    settings = {group: _merge_group(base, data, group, path) for group in NUMBERS}
    validate_parameters(settings, path + ".")
    settings["palette"] = _palette(base.get("palette", {}), data.get("palette", {}), path + ".palette")
    if "drawingStyle" in data:
        settings["drawingStyle"] = identifier(data["drawingStyle"], path + ".drawingStyle")
    elif "drawingStyle" in base:
        settings["drawingStyle"] = base["drawingStyle"]
    return settings


def validate_header(data):
    if isinstance(data, dict) and "version" in data:
        validate_version(data["version"])
    keys(data, ("format", "version", "id", "name", "defaults", "variants"), "")
    if data["format"] != "ThemeBridge":
        raise ValueError("format 应为 ThemeBridge")
    identifier(data["id"])
    label(data["name"])


def resolve_theme(data, tokens, *, explicit_controls=False):
    """目录只传递显式控件值。作者检查时也展示从最终色板继承的值。"""
    validate_header(data)
    validate_tokens(tokens)

    optional = ("drawingStyle", *NUMBERS, "controls")
    defaults = data["defaults"]
    keys(defaults, ("palette",), "defaults", optional)
    base = _settings(tokens, defaults, "defaults")
    default_controls = _controls(defaults, "defaults")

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

        controls = _resolve_controls(default_controls, _controls(item, path), variant["palette"], explicit_controls)
        if controls:
            variant["controls"] = controls
        if any("navigation" in layer.get("controls", {}) for layer in (defaults, item)):
            navigation = resolve_navigation(defaults, item, path)
            if explicit_controls:
                raise ValueError("controls.navigation 目前仅供离线检查，尚无引擎接入。"
                                 "请保留原件，使用检查工具查看布局")
            variant.setdefault("controls", {})["navigation"] = navigation
        result[key] = variant
    return result
