#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
module=tools.visual.check
if [[ "${1:-}" == --layers ]]; then
    module=tools.visual.layers
    shift
elif [[ "${1:-}" == --buttons ]]; then
    module=tools.visual.buttons
    shift
elif [[ "${1:-}" == --reading ]]; then
    module=tools.visual.reading
    shift
fi
mkdir -p build
home=$(mktemp -d "$PWD/build/.visual-XXXXXXXX")
trap 'rm -rf -- "$home"' EXIT
# 只传测试所需的环境，避免继承宿主的显示、会话总线、样式和插件路径。
touch "$home/Xauthority"
# 支持时让 Xvfb 原子分配空闲显示，避免多组采集同时选中同一个编号。
display=-a
if xvfb-run --help 2>&1 | grep -q -- '--auto-display'; then
    display=-d
fi
env -i PATH="$PATH" LANG=C.UTF-8 CXX="${CXX:-c++}" HOME="$home" TMPDIR="$home" \
    XDG_CONFIG_HOME="$home/config" XDG_DATA_HOME="$home/data" XDG_CACHE_HOME="$home/cache" \
    XDG_RUNTIME_DIR="$home" XDG_STATE_HOME="$home/state" GSETTINGS_BACKEND=keyfile \
    DBUS_SESSION_BUS_ADDRESS=disabled: GTK_A11Y=none GDK_BACKEND=x11 GSK_RENDERER=cairo \
    GDK_DISABLE=gl,vulkan QT_QPA_PLATFORM=offscreen QT_QPA_PLATFORMTHEME=generic \
    QT_QUICK_BACKEND=software xvfb-run "$display" -f "$home/Xauthority" -s '-screen 0 1600x2048x24 -noreset' \
    python3 -m "$module" "$@"
