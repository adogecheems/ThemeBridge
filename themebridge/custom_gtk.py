# SPDX-License-Identifier: GPL-3.0-or-later
"""Materialize a validated profile using the bundled GTK assets, without Sass."""
from pathlib import Path
import re
import shutil

from .catalog import METRICS, MIX


def _colors(palette):
    # Both GTK versions expose these names. Keep status and system accent
    # colors intact unless the profile explicitly defines an accent pair.
    colors = {}
    for key, role in (("window", "window"), ("dialog", "window"), ("view", "view"),
                      ("card", "base"), ("popover", "base"), ("headerbar", "base"),
                      ("sidebar", "window"), ("secondary_sidebar", "window")):
        colors[key + "_bg_color"] = palette[role]
        colors[key + "_fg_color"] = palette["text"]
    colors["sidebar_backdrop_color"] = palette["window"]
    colors["sidebar_border_color"] = palette["border"]
    colors["headerbar_border_color"] = palette["border"]
    if "accent" in palette:
        colors.update(accent_bg_color=palette["accent"], accent_color=palette["ink"])
    return colors


def _named(colors):
    return "".join(f"@define-color {name} {value};\n" for name, value in colors.items())


def _gtk4(profile):
    # This file is imported by both plain GTK 4 and the libadwaita overlay.
    # The latter uses one file across scheme and accent changes.
    tokens = []
    for name in METRICS + MIX:
        css_name = re.sub("[A-Z]", lambda m: "-" + m[0].lower(), name)
        group, unit = ("metrics", "px") if name in METRICS else ("mix", "%")
        tokens.append(f"  --themebridge-gtk-token-{css_name}: {profile[group][name]}{unit};")
    css = ":root {\n" + "\n".join(tokens) + "\n}\n"
    for scheme in ("light", "dark"):
        palette = profile["palette"][scheme]
        colors = _colors(palette)
        css += f"@media (prefers-contrast: no-preference) and (prefers-color-scheme: {scheme}) {{\n"
        css += _named(colors) + ":root {\n"
        colors.update(border_color=palette["border"], tb_button=palette["button"], tb_muted=palette["muted"])
        for key, value in colors.items():
            css += f"  --{key.replace('_', '-')}: {value};\n"
        css += "}\n}\n"
    return css + """
@media (prefers-contrast: no-preference) {
  box:not(.linked) > button.image-button:not(.text-button):not(.flat):not(.circular):not(.pill):not(.osd) {
    min-width: var(--themebridge-gtk-token-control-height);
    min-height: var(--themebridge-gtk-token-control-height);
    padding: 0;
    border-radius: var(--themebridge-gtk-token-radius);
  }
  box:not(.linked) > button.text-button:not(.flat):not(.suggested-action):not(.destructive-action):not(.opaque):not(.osd):not(:checked):not(:hover):not(:active),
  box:not(.linked) > entry:not(.flat):not(.osd) {
    background-color: var(--tb-button);
  }
  label.dim-label { color: var(--tb-muted); opacity: 1; }
}
"""


def _gtk3(profile, dark):
    # GTK 3 has no CSS variables. Rebind named colors and specialize the
    # common controls without changing linked, circular or status buttons.
    palette = profile["palette"]["dark" if dark else "light"]
    colors = _colors(palette)
    size, mix = profile["metrics"], profile["mix"]
    surface = mix["surface"] / 100
    colors.update(headerbar_bg_color=f"mix({palette['base']}, @accent_bg_color, {surface})",
                  sidebar_bg_color=f"mix(@window_bg_color, @accent_bg_color, {surface})",
                  borders=palette["border"])
    return "\n" + _named(colors) + f"""
headerbar, .titlebar:not(headerbar) {{ min-height: {size['barHeight']}px; }}
.primary-toolbar, .toolbar {{ background-color: @sidebar_bg_color; }}
box:not(.linked) > button.text-button:not(.circular):not(.osd) {{
  min-height: {size['controlHeight'] - 10}px;
  border-radius: {size['radius']}px;
  -gtk-outline-radius: {size['radius'] - 2}px;
}}
box:not(.linked) > entry:not(.flat):not(.osd) {{
  min-height: {size['controlHeight'] - 2}px;
  border-radius: {size['radius']}px;
  background-color: {palette['button']};
}}
box:not(.linked) > button.text-button:not(.flat):not(.suggested-action):not(.destructive-action):not(.osd):not(:checked):not(:hover):not(:active) {{
  background-color: {palette['button']};
}}
label.dim-label {{ color: {palette['muted']}; opacity: 1; }}
list.boxed-list, list.content, popover.background {{ border-radius: {size['cardRadius']}px; }}
list:not(.osd) > row.activatable:not(.expander):not(:selected):not(:disabled):hover {{
  background-color: alpha(@accent_bg_color, {mix['hover'] / 100});
}}
list:not(.osd) > row:selected:not(.expander):not(:disabled) {{
  background-color: alpha(@accent_bg_color, {mix['selected'] / 100});
  color: mix(@window_fg_color, @accent_color, {mix['selectedText'] / 100});
  border-radius: {size['radius']}px;
}}
list:not(.osd) > row:selected:not(.expander):not(:disabled):hover {{
  background-color: alpha(@accent_bg_color, {mix['selectedHover'] / 100});
}}
"""


def render_gtk(bundle: Path, target: Path, accent: str, dark: bool, profile: dict):
    """Write one self-contained theme in a private staging directory."""
    source = bundle / "themes" / (f"ThemeBridge-{accent}" + ("-dark" if dark else ""))
    index = (source / "index.theme").read_text()
    (target / "index.theme").write_text(index.replace(source.name, target.name))
    for subdir in ("gtk-3.0", "gtk-4.0"):
        shutil.copytree(source / subdir, target / subdir)
    (target / "gtk-4.0/tokens.css").write_text(_gtk4(profile))
    for filename in ("gtk.css", "gtk-dark.css"):
        with (target / "gtk-3.0" / filename).open("a") as stream:
            stream.write(_gtk3(profile, dark or filename == "gtk-dark.css"))
