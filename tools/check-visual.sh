#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
if [[ "${1:-}" == --workspace ]]; then
    shift
    exec python3 -m tools.visual.workspace "$@"
fi
module=tools.visual.check
if [[ "${1:-}" == --apps ]]; then
    module=tools.visual.applications
    shift
elif [[ "${1:-}" == --files ]]; then
    module=tools.visual.files
    shift
elif [[ "${1:-}" == --transitions ]]; then
    module=tools.visual.transitions
    shift
elif [[ "${1:-}" == --lighting ]]; then
    module=tools.visual.lighting
    shift
elif [[ "${1:-}" == --buttons ]]; then
    module=tools.visual.buttons
    shift
elif [[ "${1:-}" == --contrast-rows ]]; then
    module=tools.visual.contrast_rows
    shift
elif [[ "${1:-}" == --focus ]]; then
    module=tools.visual.reading_focus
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
screen=1920x2048
session=()
if [[ "$module" == tools.visual.files ]]; then
    # 只允许测试进程彼此通信，禁止激活宿主的守护进程与已有文件管理器。
    screen=2400x1800
    cat > "$home/session.conf" <<'EOF'
<busconfig>
  <type>session</type>
  <listen>unix:tmpdir=/tmp</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*"/>
    <allow receive_sender="*"/>
    <allow own="*"/>
  </policy>
</busconfig>
EOF
    session=(dbus-run-session --config-file="$home/session.conf" --)
fi
runner=(xvfb-run "$display" -f "$home/Xauthority" -s "-screen 0 ${screen}x24 -noreset" "${session[@]}")
if [[ "$module" == tools.visual.applications ]]; then
    # 每次应用使用新的用户、断网命名空间、Xvfb 和私有 D-Bus。
    runner=()
fi
env -i PATH="$PATH" LANG=C.UTF-8 CXX="${CXX:-c++}" HOME="$home" TMPDIR="$home" \
    XDG_CONFIG_HOME="$home/config" XDG_DATA_HOME="$home/data" XDG_CACHE_HOME="$home/cache" \
    XDG_RUNTIME_DIR="$home" XDG_STATE_HOME="$home/state" GSETTINGS_BACKEND=keyfile \
    DBUS_SESSION_BUS_ADDRESS=disabled: GTK_A11Y=none GDK_BACKEND=x11 GSK_RENDERER=cairo \
    GDK_DISABLE=gl,vulkan QT_QPA_PLATFORM=offscreen QT_QPA_PLATFORMTHEME=generic \
    QT_QUICK_BACKEND=software "${runner[@]}" python3 -m "$module" "$@"
