#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Usage: tests/test-widgets.sh [theme directory] [output directory]
# Set CHECK_EXTENSIONS=1 to require sidebar, table and symbol adaptation.
# Omit it to also capture an older plugin for comparison.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
theme=$(cd -- "${1:-$here/../build}" && pwd)
out="${2:-$here/../build/screenshots}"
mkdir -p -- "$out"
out=$(cd -- "$out" && pwd)
tmp=$(mktemp -d "$out/.test.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp" XDG_CONFIG_HOME="$tmp/config" XDG_DATA_HOME="$tmp/share"
export XDG_RUNTIME_DIR="$tmp/run" XDG_CACHE_HOME="$tmp/cache"
mkdir -m 700 "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" "$XDG_RUNTIME_DIR" "$XDG_CACHE_HOME"
export GSETTINGS_BACKEND=keyfile QT_QPA_PLATFORM=offscreen QT_STYLE_OVERRIDE=ThemeBridgeQt
# 固定离屏字体的基准 DPI，避免 Qt 5 叠加登录环境中的自动缩放，偏移像素取样。
export QT_FONT_DPI="${QT_FONT_DPI:-96}"
export QT_SCALE_FACTOR="${QT_SCALE_FACTOR:-1}" QT_FORCE_STDERR_LOGGING=1 QT_LOGGING_TO_CONSOLE=1
unset XDG_SESSION_TYPE QT_SCREEN_SCALE_FACTORS
export XDG_CURRENT_DESKTOP=GNOME QT_QPA_PLATFORMTHEME=generic

gsettings set org.gnome.desktop.interface font-name 'Sans 10'
gsettings set org.gnome.desktop.interface icon-theme Adwaita
gsettings set org.gnome.desktop.interface accent-color pink
gsettings set org.gnome.desktop.interface enable-animations false
gsettings set org.gnome.desktop.a11y.interface high-contrast false
for major in 5 6; do
    export QT_PLUGIN_PATH="$theme/qt$major"
    test -f "$QT_PLUGIN_PATH/styles/libthemebridgeqt$major.so" || { echo "Missing Qt $major plugin" >&2; exit 1; }
    "${CXX:-c++}" -std=c++17 -fPIC "$here/Widgets.cpp" -o "$tmp/widgets" \
        $(pkg-config --cflags --libs "Qt${major}Widgets" "Qt${major}Test")
    for mode in light dark; do
        gsettings set org.gnome.desktop.interface color-scheme "prefer-$mode"
        "$tmp/widgets" "$mode" "$out/qt$major-$mode.png"
    done
done
