#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Run from the build tree without changing any session settings.
set -eu
root=$(cd -- "$(dirname -- "$0")" && pwd)
tree="$root/build"
if [[ ! -f "$tree/qml/QtAdwaita/Theme/libqtadwaitatheme.so" ]]; then
    echo "Run $root/build.sh first." >&2
    exit 1
fi
export QT_PLUGIN_PATH="$tree/qt6:$tree/qt5${QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}"
export QML_IMPORT_PATH="$tree/qml${QML_IMPORT_PATH:+:$QML_IMPORT_PATH}"
export QT_STYLE_OVERRIDE=QtAdwaita QT_QUICK_CONTROLS_STYLE=QtAdwaita
if [[ $# == 0 ]]; then
    set -- qml6 "$root/quick/Preview.qml"
fi
exec "$@"
