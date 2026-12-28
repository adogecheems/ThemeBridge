#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Run after ./build.sh. Optionally pass another directory containing qt5/, qt6/ and qml/.
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)
build=$(cd -- "${1:-$here/../build}" && pwd)
for file in qt5/styles/libthemebridgeqt5.so qt6/styles/libthemebridgeqt6.so qml/ThemeBridgeQt/Theme/libthemebridgeqttheme.so; do
    [[ -f "$build/$file" ]] || { echo "Missing $build/$file" >&2; exit 1; }
done

tmp=$(mktemp -d "$(cd -- "${TMPDIR:-/tmp}" && pwd)/themebridgeqt-test.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp" XDG_CONFIG_HOME="$tmp/config" XDG_CACHE_HOME="$tmp/cache"
export XDG_DATA_HOME="$tmp/share" XDG_RUNTIME_DIR="$tmp/run"
mkdir -m 700 "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME" "$XDG_RUNTIME_DIR"
export GSETTINGS_BACKEND=keyfile QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
export QT_PLUGIN_PATH="$build/qt6:$build/qt5" QML_IMPORT_PATH="$build/qml"
export QT_STYLE_OVERRIDE=ThemeBridgeQt QT_QUICK_CONTROLS_STYLE=ThemeBridgeQt
export QT_SCALE_FACTOR="${QT_SCALE_FACTOR:-1}" QT_FORCE_STDERR_LOGGING=1 QT_LOGGING_TO_CONSOLE=1
unset XDG_SESSION_TYPE QT_QPA_PLATFORMTHEME QT_SCREEN_SCALE_FACTORS QML2_IMPORT_PATH QT_QUICK_CONTROLS_CONF

# 同一份目录为插件提供已解析选择，为验证程序提供独立的编译期预期。
PYTHONPATH="$here/../../.." python3 - "$here/../../.." <<'PYTHON'
import json
from pathlib import Path
import sys
from themebridge.catalog import load_catalog
catalog = load_catalog(Path(sys.argv[1]))
for key in catalog.styles:
    Path.home().joinpath(key + ".json").write_text(json.dumps(dict(version=1, selection=catalog.selection(key))))
updated = catalog.selection(sorted(set(catalog.styles) - {catalog.default})[0])
updated["profile"]["metrics"]["radius"] = 11
Path.home().joinpath("updated.json").write_text(json.dumps(dict(version=1, selection=updated)))
updated["profile"]["palette"]["light"].update(base="#f7faf6", view="#f7f9ff")
updated["profile"]["palette"]["dark"].update(base="#243229", view="#1d1e29")
Path.home().joinpath("custom.json").write_text(json.dumps(dict(version=1, selection=updated)))
PYTHON
cd "$tmp"
for version in 5 6; do
    modules=("Qt${version}Widgets")
    if [[ "$version" == 6 ]]; then
        modules+=(Qt6Quick Qt6Qml Qt6QuickControls2)
    fi
    "${CXX:-c++}" -std=c++17 -fPIC "$here/Live.cpp" -o "$tmp/live$version" \
        $(pkg-config --cflags --libs "${modules[@]}")
    # Both applications must also pick up a non-default accent at startup.
    gsettings set org.gnome.desktop.interface accent-color pink
    gsettings set org.gnome.desktop.interface color-scheme prefer-light
    gsettings set org.gnome.desktop.interface enable-animations true
    gsettings set org.gnome.desktop.a11y.interface high-contrast false
    "$tmp/live$version"
    if [[ "$version" == 6 ]]; then
        gsettings set org.gnome.desktop.interface accent-color pink
        "$tmp/live6" quick
    fi
done
