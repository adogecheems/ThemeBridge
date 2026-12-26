#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile the shared GNOME design tokens into checked-in GTK and Qt inputs."""
import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
GTK = Path("engines/themebridge-gtk/src")
QT = Path("engines/themebridge-qt/common")
sys.path.insert(0, str(ROOT))
from themebridge.capabilities import API_VERSION, DEFAULT_DRAWING, DRAWING_STYLES
from themebridge.catalog import ACCENTS, COLORS, METRICS, MIX, load_catalog, validate_tokens
from themebridge.custom_gtk import render_tokens
from themebridge.packages import ROLES

NOTICE = "Generated from tokens.json and built-in .tbtheme files by tools/tokens.py. Do not edit."


def kebab(name):
    return re.sub("[A-Z]", lambda match: "-" + match[0].lower(), name)


def rgb_values(colors, roles):
    return ", ".join("0x" + colors[role][1:] for role in roles)


def render_qt(catalog):
    drawings = ", ".join(f'"{name}"' for name in DRAWING_STYLES)
    cpp = [f"// {NOTICE}", "#pragma once", "", "namespace ThemeBridgeTokens {",
           f"inline constexpr int apiVersion = {API_VERSION};",
           f'inline constexpr auto defaultDrawing = "{DEFAULT_DRAWING}";',
           f"inline constexpr const char *drawingStyles[] = {{{drawings}}};", "",
           "struct Accent { const char *name; unsigned int fill, light, dark; };",
           "inline constexpr Accent presets[] = {"]
    for name in ACCENTS:
        rgb = rgb_values(catalog.tokens["accents"][name], COLORS)
        cpp.append(f'    {{"{name}", {rgb}}},')
    cpp.extend(["};", "", "struct Palette {",
                "    unsigned int " + ", ".join(ROLES) + ";",
                "    bool fixed = false;",
                "    unsigned int accent = 0, ink = 0;",
                "};", "", "struct Style {", "    const char *id;",
                "    int " + ", ".join(METRICS) + ";",
                "    int " + ", ".join(MIX) + ";",
                f"    const char *themes[{2 * len(ACCENTS)}];",
                "    Palette light, dark;",
                "    const char *drawingStyle;",
                "};", "inline constexpr Style styles[] = {"])
    # Qt falls back to the first style for unknown GTK theme names.
    for key in (catalog.default, *sorted(set(catalog.styles) - {catalog.default})):
        profile = catalog.profiles[key]
        values = [profile["metrics"][k] for k in METRICS] + [profile["mix"][k] for k in MIX]
        cpp.append('    {"' + key + '", ' + ", ".join(map(str, values)) + ", {")
        for accent in ACCENTS:
            names = (catalog.theme_name(accent, dark, key) for dark in (False, True))
            cpp.append("        " + ", ".join(f'"{name}"' for name in names) + ",")
        cpp.append("    },")
        for mode in ("light", "dark"):
            colors = profile["palette"][mode]
            values = rgb_values(colors, ROLES)
            if "accent" in colors:
                values += ", true, " + rgb_values(colors, ("accent", "ink"))
            cpp.append(f"        {{{values}}},")
        cpp.append(f'        "{profile.get("drawingStyle", "")}",')
        cpp.append("    },")
    cpp.extend(["};", "} // namespace ThemeBridgeTokens"])
    return "\n".join(cpp) + "\n"


def render_sass(data):
    """Compile the resolved sizes, mixing ratios and system accent presets."""
    validate_tokens(data)
    sass = [f"// {NOTICE}", "@use 'sass:list';", "@use 'sass:map';", "", "$palette: ("]
    for name in ACCENTS:
        colors = [data["accents"][name][k] for k in COLORS]
        sass.append(f"  '{name}': ({', '.join(colors)}),")
    sass.extend([");", "$colors: map.get($palette, '@ACCENT@');",
                 "$fill: list.nth($colors, 1);", "$light: list.nth($colors, 2);",
                 "$dark: list.nth($colors, 3);", ""])
    for name in METRICS + MIX:
        is_metric = name in METRICS
        value = data["metrics" if is_metric else "mix"][name]
        sass.append(f"${kebab(name)}: {value}{'px' if is_metric else ''};")
    return "\n".join(sass) + "\n"


def render(catalog):
    profile = catalog.profiles[catalog.default]
    return {
        GTK / "sass/_accent.scss.in": render_sass(catalog.resolve()),
        GTK / "theme-light/gtk4/tokens.css": f"/* {NOTICE} */\n" + render_tokens(profile),
        QT / "tokens.h": render_qt(catalog),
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
