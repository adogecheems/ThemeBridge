#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
tmp=$(mktemp -d "$PWD/build/.import-qt-XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp" TMPDIR="$tmp" XDG_CONFIG_HOME="$tmp/config" XDG_DATA_HOME="$tmp/data"
export XDG_CACHE_HOME="$tmp/cache" XDG_RUNTIME_DIR="$tmp" GSETTINGS_BACKEND=keyfile
export QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software QT_QPA_PLATFORMTHEME=generic
unset QT_QUICK_CONTROLS_CONF QML2_IMPORT_PATH
for version in 5 6; do
    modules=("Qt${version}Widgets")
    if [[ $version == 6 ]]; then modules+=(Qt6Quick Qt6Qml); fi
    "${CXX:-c++}" -std=c++17 -fPIC tools/check-import-qt.cpp -o "$tmp/qt$version" \
        $(pkg-config --cflags --libs "${modules[@]}")
done
./bin/themebridge import examples/harbor.tbtheme
verify() (
    ./bin/themebridge apply --no-sync --style "$2" --scheme "$1"
    # Use the manager's actual configuration inside this disposable home.
    unset QT_STYLE_OVERRIDE QT_QUICK_CONTROLS_STYLE QT_PLUGIN_PATH QML_IMPORT_PATH
    set -a
    source "$XDG_CONFIG_HOME/environment.d/99-themebridge.conf"
    set +a
    shift
    for version in 5 6; do
        for scale in 1 2; do
            QT_SCALE_FACTOR=$scale "$tmp/qt$version" "$@" || {
                echo "Qt $version 在 ${scale}× 下加载 $1 失败（$?）。" >&2
                exit 1
            }
        done
    done
)
verify prefer-light user-harbor-daybreak '#e4f1ef' '#006d70' 32 5
verify prefer-dark user-harbor-swell '#10272e' '#087f81' 42 16

# A renamed copy takes the runtime path while the original is compiled into Qt.
python3 - "$tmp/copy.tbtheme" <<'PY'
import json
from pathlib import Path
import sys
data = json.loads(Path("builtins/adwaita.tbtheme").read_text())
data.update(id="copy", name="Adwaita 副本")
Path(sys.argv[1]).write_text(json.dumps(data))
PY
./bin/themebridge import "$tmp/copy.tbtheme"
gsettings set org.gnome.desktop.interface accent-color teal
for prefix in '' user-copy-; do
    for mode in prefer-light prefer-dark; do
        if [[ $mode == prefer-light ]]; then window='#fafafb'; else window='#222226'; fi
        verify "$mode" "${prefix}standard" "$window" '#2190a4' 34 5
        verify "$mode" "${prefix}enhanced" "$window" '#2190a4' 34 9
        verify "$mode" "${prefix}soft" "$window" '#2190a4' 44 20
    done
done
./bin/themebridge restore
echo 'Qt 5/6 Widgets 和 Qt 6 Quick 已验证海港、Adwaita 三种变体及其副本的明暗配色和两种缩放。'
