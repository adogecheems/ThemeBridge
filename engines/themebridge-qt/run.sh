#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Run from the build tree without changing any session settings.
set -eu
root=$(cd -- "$(dirname -- "$0")" && pwd)
tree="$root/build"
if [[ ! -f "$tree/qml/ThemeBridgeQt/Theme/libthemebridgeqttheme.so" ]]; then
    echo "请先运行 $root/build.sh 构建 ThemeBridge Qt。" >&2
    exit 1
fi
export QT_PLUGIN_PATH="$tree/qt6:$tree/qt5${QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}"
export QML_IMPORT_PATH="$tree/qml${QML_IMPORT_PATH:+:$QML_IMPORT_PATH}"
export QT_STYLE_OVERRIDE=ThemeBridgeQt QT_QUICK_CONTROLS_STYLE=ThemeBridgeQt
set -a
source "$root/hidpi.conf"
set +a
if [[ $# == 0 ]]; then
    set -- qml6 "$root/quick/Preview.qml"
fi
exec "$@"
