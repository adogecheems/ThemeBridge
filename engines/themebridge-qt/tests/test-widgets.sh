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
cleanup() {
    if [[ ${bus_pid:-} =~ ^[1-9][0-9]+$ ]]; then kill "$bus_pid" || true; fi
    rm -rf -- "$tmp"
}
bus_pid=
trap cleanup EXIT
export HOME="$tmp" XDG_CONFIG_HOME="$tmp/config" XDG_DATA_HOME="$tmp/share"
export XDG_RUNTIME_DIR="$tmp/run" XDG_CACHE_HOME="$tmp/cache"
mkdir -m 700 "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" "$XDG_RUNTIME_DIR" "$XDG_CACHE_HOME"
export GSETTINGS_BACKEND=keyfile QT_QPA_PLATFORM=offscreen QT_STYLE_OVERRIDE=ThemeBridgeQt
# 固定离屏字体的基准 DPI，避免 Qt 5 叠加登录环境中的自动缩放，偏移像素取样。
export QT_FONT_DPI="${QT_FONT_DPI:-96}"
export QT_SCALE_FACTOR="${QT_SCALE_FACTOR:-1}" QT_FORCE_STDERR_LOGGING=1 QT_LOGGING_TO_CONSOLE=1
unset XDG_SESSION_TYPE QT_SCREEN_SCALE_FACTORS
export XDG_CURRENT_DESKTOP=GNOME QT_QPA_PLATFORMTHEME=generic

# 先切断宿主总线，再在临时用户目录下启动独立会话。
unset DBUS_SESSION_BUS_ADDRESS DBUS_STARTER_ADDRESS DBUS_STARTER_BUS_TYPE
DBUS_SESSION_BUS_ADDRESS=$(dbus-daemon --session --fork --print-address=1 --print-pid=3 3>"$tmp/bus.pid")
export DBUS_SESSION_BUS_ADDRESS
read -r bus_pid < "$tmp/bus.pid"
[[ "$HOME" == "$out"/.test.???????? && "$XDG_CONFIG_HOME" == "$HOME/config" &&
   "$GSETTINGS_BACKEND" == keyfile && "$DBUS_SESSION_BUS_ADDRESS" == unix:* &&
   "$bus_pid" =~ ^[1-9][0-9]+$ ]] || { echo "拒绝在未隔离的会话中写设置" >&2; exit 1; }
gsettings set org.gnome.desktop.interface font-name 'Sans 10'
gsettings set org.gnome.desktop.interface icon-theme Adwaita
gsettings set org.gnome.desktop.interface accent-color pink
gsettings set org.gnome.desktop.interface enable-animations false
gsettings set org.gnome.desktop.a11y.interface high-contrast false
if [[ ${CHECK_EXTENSIONS:-0} == 1 ]]; then
    form_profile() {
        cd "$here/../../.."
        python3 -m tools.visual.navigation_profile tests/fixtures/settings.tbtheme --mode dark --high-contrast "$@"
    }
    navigation=$(form_profile)
    layout=$(form_profile --settings-layout)
fi
glyphs=()
if pkg-config --exists pangocairo; then glyphs+=(-DCHECK_FORM_GLYPHS); fi
for major in 5 6; do
    export QT_PLUGIN_PATH="$theme/qt$major"
    test -f "$QT_PLUGIN_PATH/styles/libthemebridgeqt$major.so" || { echo "Missing Qt $major plugin" >&2; exit 1; }
    "${CXX:-c++}" -std=c++17 -fPIC "${glyphs[@]}" "$here/Widgets.cpp" -o "$tmp/widgets" \
        $(pkg-config --cflags --libs "Qt${major}Widgets" "Qt${major}Test")
    for mode in light dark; do
        gsettings set org.gnome.desktop.interface color-scheme "prefer-$mode"
        "$tmp/widgets" "$mode" "$out/qt$major-$mode.png"
    done
    if [[ ${CHECK_EXTENSIONS:-0} == 1 ]]; then
        gsettings set org.gnome.desktop.a11y.interface high-contrast true
        for step in 33 0 29; do
            # 高对比度预览可独立于桌面，旧布局不含步进宽度。
            if [[ "$step" == 29 ]]; then gsettings set org.gnome.desktop.a11y.interface high-contrast false; fi
            THEMEBRIDGE_NAVIGATION="$navigation" THEMEBRIDGE_SETTINGS_LAYOUT="$layout" "$tmp/widgets" --form "$step"
        done
    fi
done
