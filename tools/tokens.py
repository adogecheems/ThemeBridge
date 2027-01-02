#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile the shared GNOME design tokens into checked-in GTK and Qt inputs."""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
GTK = Path("engines/themebridge-gtk/src")
QT = Path("engines/themebridge-qt/common")
sys.path.insert(0, str(ROOT))
from themebridge import navigation, navigation_runtime, navigation_states, rules, visual
from themebridge.capabilities import API_VERSION, DEFAULT_DRAWING, DRAWING_STYLES
from themebridge.catalog import ACCENTS, COLORS, METRICS, MIX, load_catalog, validate_tokens
from themebridge.custom_gtk import render_tokens, suggested_color

NOTICE = "Generated from tokens.json and built-in .tbtheme files by tools/tokens.py. Do not edit."


def kebab(name):
    return re.sub("[A-Z]", lambda match: "-" + match[0].lower(), name)


def rgb_values(colors, roles):
    return ", ".join("0x" + colors[role][1:] for role in roles)


def visual_rules():
    """Qt 对内置和运行时主题使用相同的原生基准和过渡曲线。"""
    lines = ["namespace ThemeBridgeVisual {", "using ThemeBridgeTokens::Palette;",
             "inline constexpr Palette nativePalette[] = {"]
    for colors in visual.NATIVE_PALETTE:
        lines.append("    {" + rgb_values(colors, rules.ROLES) + "},")
    lines += ["};", "inline constexpr unsigned int sidebars[][2] = {"]
    for primary, secondary in visual.SIDEBARS:
        lines.append(f"    {{0x{primary[1:]}, 0x{secondary[1:]}}},")
    lines += ["};", f"inline constexpr unsigned int darkCard = 0x{visual.DARK_CARD[1:]};"]
    constants = (visual.NATIVE_METRICS | visual.LAYOUT | visual.FORM_STYLE
                 | visual.NATIVE_STATES | visual.EDITOR_STATES)
    for name, n in constants.items():
        lines.append(f"inline constexpr int {name} = {n};")
    mark = visual.FORM_MARK
    lines.append(f"inline constexpr int formMarkSize = {mark['size']};")
    lines.append(f"inline constexpr double formMarkStroke = {mark['stroke']};")
    for name in ("tick", "dash"):
        points = ", ".join(f"{{{x}, {y}}}" for x, y in mark[name])
        lines.append(f"inline constexpr QPointF form{name.title()}[] = {{{points}}};")
    for role, (light, dark) in visual.SURFACE_SHARES.items():
        lines.append(f"inline constexpr int {role}Share[] = {{{light}, {dark}}};")
    lines += ["inline constexpr int surfaceWeight(int surface, int share) {",
              "    const int weight = (surface * share + 50) / 100;",
              "    return weight > 100 ? 100 : weight;",
              "}",
              "inline constexpr int pressWeight(int hover, int selected) {",
              "    return (hover + selected + 1) / 2;",
              "}",
              f"inline constexpr int buttonHover = {visual.BUTTON_HOVER};",
              f"inline constexpr int buttonPress = {visual.BUTTON_PRESS};",
              f"inline constexpr int windowShare = {visual.WINDOW_SHARE};",
              f"inline constexpr int buttonDuration = {visual.BUTTON_DURATION};",
              "inline constexpr double buttonEasing[] = {" + ", ".join(map(str, visual.BUTTON_EASING)) + "};",
              f"inline constexpr double primaryLimit = {visual.PRIMARY_LIMIT};",
              "} // namespace ThemeBridgeVisual"]
    return lines


def render_qt(catalog):
    drawings = ", ".join(f'"{name}"' for name in DRAWING_STYLES)
    cpp = [f"// {NOTICE}", "#pragma once", "#include <QPointF>", "", "namespace ThemeBridgeTokens {",
           f"inline constexpr int apiVersion = {API_VERSION};",
           f'inline constexpr auto defaultDrawing = "{DEFAULT_DRAWING}";',
           f"inline constexpr const char *drawingStyles[] = {{{drawings}}};", "",
           "struct Accent { const char *name; unsigned int fill, light, dark; };",
           "inline constexpr Accent presets[] = {"]
    for name in ACCENTS:
        rgb = rgb_values(catalog.tokens["accents"][name], COLORS)
        cpp.append(f'    {{"{name}", {rgb}}},')
    cpp.extend(["};", "", "struct Palette {",
                "    unsigned int " + ", ".join(rules.ROLES) + ";",
                "    bool fixed = false;",
                "    unsigned int accent = 0, ink = 0;",
                "    int buttonBackground = -1;",
                "};", "", "struct Style {", "    const char *id;",
                "    int " + ", ".join(METRICS) + ";",
                "    int " + ", ".join(MIX) + ";",
                "    const char *theme, *variant;",
                "    Palette light, dark;",
                "    const char *drawingStyle;",
                "};", "inline constexpr Style styles[] = {"])
    # 未应用或配置损坏时使用首项。
    for key in (catalog.default, *sorted(set(catalog.styles) - {catalog.default})):
        profile = catalog.profiles[key]
        values = [profile["metrics"][k] for k in METRICS] + [profile["mix"][k] for k in MIX]
        identity = catalog.styles[key]
        cpp.append('    {"' + key + '", ' + ", ".join(map(str, values)) + ",")
        cpp.append(f'        "{identity["theme_id"]}", "{identity["variant_id"]}",')
        for mode in ("light", "dark"):
            colors = profile["palette"][mode]
            values = rgb_values(colors, rules.ROLES)
            if "accent" in colors:
                values += ", true, " + rgb_values(colors, ("accent", "ink"))
            background = profile.get("controls", {}).get("button", {}).get("background", {})
            if mode in background:
                if "accent" not in colors:
                    values += ", false, 0, 0"
                values += ", 0x" + background[mode][1:]
            cpp.append(f"        {{{values}}},")
        cpp.append(f'        "{profile.get("drawingStyle", "")}",')
        cpp.append("    },")
    cpp.extend(["};", "} // namespace ThemeBridgeTokens", "", *visual_rules()])
    return "\n".join(cpp) + "\n"


def render_rules():
    """把 Python 使用的字段和约束编译成 Qt 5/6 共用的校验表。"""
    lines = ["// Generated from themebridge/rules.py by tools/tokens.py. Do not edit.",
             "#pragma once", '#include "tokens.h"', "", "namespace ThemeBridgeRules {",
             "using ThemeBridgeTokens::Style;",
             f"inline constexpr int version = {rules.VERSION};",
             f"inline constexpr int idLimit = {rules.ID_LIMIT};"]
    for name, value in (("identifier", rules.IDENTIFIER), ("rgb", rules.RGB)):
        lines.append(f'inline constexpr auto {name} = R"(\\A{value}\\z)";')
    for name, keys in (("fields", rules.PROFILE_FIELDS), ("groups", rules.NUMBERS),
                       ("modes", rules.MODES), ("roles", rules.ROLES), ("fixedRoles", rules.FIXED),
                       ("navigationLengths", navigation.LENGTHS), ("navigationStates", navigation_states.STATES),
                       ("navigationInks", navigation_states.FIELDS), ("orientations", navigation.ORIENTATIONS)):
        values = ", ".join(f'"{key}"' for key in keys)
        lines.append(f"inline constexpr const char *{name}[] = {{{values}}};")
    layout = navigation_runtime.layout_for({"metrics": visual.NATIVE_METRICS})
    template = json.dumps(layout, separators=(",", ":"))
    lines.append(f'inline constexpr auto settingsLayout = R"({template})";')
    lines += ["", "struct Number { const char *group, *key; int lower, upper; int Style::*member; };",
              "inline constexpr Number numbers[] = {"]
    for group, fields in rules.NUMBERS.items():
        for key, (lo, hi) in fields.items():
            lines.append(f'    {{"{group}", "{key}", {lo}, {hi}, &Style::{key}}},')
    lines += ["};", "", "struct Bound { const char *key; int factor; int Style::*left, Style::*right; };",
              "inline constexpr Bound bounds[] = {"]
    for left, factor, right in rules.BOUNDS:
        lines.append(f'    {{"{left}", {factor}, &Style::{left}, &Style::{right}}},')
    lines += ["};", "} // namespace ThemeBridgeRules", ""]
    return "\n".join(lines)


def render_sass(data):
    """Compile the resolved sizes, mixing ratios and system accent presets."""
    validate_tokens(data)
    sass = [f"// {NOTICE}", "@use 'sass:list';", "@use 'sass:map';", "", "$palette: ("]
    for name in ACCENTS:
        colors = [data["accents"][name][k] for k in COLORS]
        sass.append(f"  '{name}': ({', '.join(colors)}),")
    sass.extend([");", "$suggested: ("])
    for name in ACCENTS:
        fill = data["accents"][name]["fill"]
        sass.append(f"  '{name}': {suggested_color(fill)},")
    sass.extend([");", "$primary: map.get($suggested, '@ACCENT@');",
                 "$colors: map.get($palette, '@ACCENT@');",
                 "$fill: list.nth($colors, 1);", "$light: list.nth($colors, 2);",
                 "$dark: list.nth($colors, 3);", ""])
    for name in METRICS + MIX:
        is_metric = name in METRICS
        value = data["metrics" if is_metric else "mix"][name]
        sass.append(f"${kebab(name)}: {value}{'px' if is_metric else ''};")
    sass.extend(f"$tb-{kebab(name)}: {n}px;" for name, n in visual.LAYOUT.items())
    sass.extend(f"$tb-{kebab(name)}: {n / 100};" for name, n in visual.EDITOR_STATES.items())
    curve = ", ".join(map(str, visual.BUTTON_EASING))
    sass.extend([f"$button-duration: {visual.BUTTON_DURATION}ms;",
                 f"$button-easing: cubic-bezier({curve});"])
    return "\n".join(sass) + "\n"


def render(catalog):
    profile = catalog.profiles[catalog.default]
    return {
        GTK / "sass/_accent.scss.in": render_sass(catalog.resolve()),
        GTK / "theme-light/gtk4/tokens.css": f"/* {NOTICE} */\n" + render_tokens(profile),
        QT / "tokens.h": render_qt(catalog),
        QT / "profile_rules.h": render_rules(),
    }


def generate(root, check=False):
    catalog = load_catalog(root)
    changed = []
    for relative, content in render(catalog).items():
        target = root / relative
        if target.is_file() and target.read_bytes() == content.encode():
            continue
        changed.append(relative)
        if not check:
            target.write_bytes(content.encode())
    return changed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check generated inputs without writing them")
    args = parser.parse_args()
    try:
        changed = generate(ROOT, args.check)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    for path in changed:
        print("Out of date" if args.check else "Generated", path)
    if args.check and changed:
        sys.exit("Run python3 tools/tokens.py to refresh engine inputs.")
