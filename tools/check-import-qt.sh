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
./bin/themebridge import examples/paper.tbtheme
./bin/themebridge import tests/fixtures/lakeside.tbtheme
probe() (
    requested=$(gsettings get org.gnome.desktop.interface gtk-theme | tr -d "'")
    # Use the manager's actual configuration inside this disposable home.
    unset QT_STYLE_OVERRIDE QT_QUICK_CONTROLS_STYLE QT_PLUGIN_PATH QML_IMPORT_PATH
    set -a
    source "$XDG_CONFIG_HOME/environment.d/99-themebridge.conf"
    set +a
    for version in 5 6; do
        for scale in 1 2; do
            QT_SCALE_FACTOR=$scale "$tmp/qt$version" "${@:1:6}" "$requested" "${7:-}" "${8:-}" "${9:-}" \
                "${10:-}" "${11:-}" || {
                echo "Qt $version 在 ${scale}× 下检查 $requested 失败（$?），预期 $1，${7:-正常加载}${8:+，字段 $8}，模板 $6。" >&2
                exit 1
            }
        done
    done
)
verify() {
    ./bin/themebridge apply --no-sync --style "$2" --scheme "$1"
    shift
    probe "$@"
}
gsettings set org.gnome.desktop.interface accent-color blue
harbor=(user-harbor-daybreak '#e4f1ef' '#006d70' 32 5 standard)
fallback=(standard '#fafafb' '#3584e4' 34 9 native)
verify prefer-light "${harbor[@]}"

# 仅修改临时目录中的部署副本。保留原文件，恢复后再测试下一轮应用。
profile="$XDG_DATA_HOME/themes/ThemeBridge-user-harbor-daybreak-blue/themebridge.json"
mv "$profile" "$tmp/saved.json"
probe "${fallback[@]}" missing
ln -s "$tmp/saved.json" "$profile"
probe "${fallback[@]}" unreadable
unlink "$profile"
printf '{' > "$profile"
probe "${fallback[@]}" invalid
gsettings set org.gnome.desktop.a11y.interface high-contrast true
probe "${fallback[@]}" high-contrast
gsettings set org.gnome.desktop.a11y.interface high-contrast false
probe "${fallback[@]}" invalid
python3 - "$tmp" <<'PYTHON'
import json
from pathlib import Path
import sys
root = Path(sys.argv[1])
data = json.loads((root / "saved.json").read_text())
for key, changes in (("unsupported-version", {"version": 3}), ("mismatch", {"style": "user-harbor-swell"}),
                     ("future", {"drawingStyle": "future"}), ("v1", {"version": 1})):
    (root / key).write_text(json.dumps(data | changes))
(root / "unversioned").write_text(json.dumps({k: v for k, v in data.items() if k != "version"}))
bad_color = {"button": {"background": {"dark": "red"}}}
(root / "bad-color").write_text(json.dumps(data | {"controls": bad_color}))
data["palette"]["dark"]["ink"] = "red"
(root / "invalid").write_text(json.dumps(data))
PYTHON
cp "$tmp/unsupported-version" "$profile"
probe "${fallback[@]}" unsupported-version version
cp "$tmp/mismatch" "$profile"
probe "${fallback[@]}" mismatch style
cp "$tmp/invalid" "$profile"
probe "${fallback[@]}" invalid palette.dark.ink
cp "$tmp/future" "$profile"
probe "${harbor[@]:0:5}" enhanced "" "" unknown-drawing-style
for input in v1 unversioned; do
    cp "$tmp/$input" "$profile"
    probe "${fallback[@]}" unsupported-version version
done
cp "$tmp/bad-color" "$profile"
probe "${fallback[@]}" invalid controls.button.background.dark
mv "$tmp/saved.json" "$profile"
probe "${harbor[@]}"
verify prefer-dark user-harbor-swell '#10272e' '#087f81' 42 16 standard
verify prefer-light user-paper-reading '#f6efdf' '#3584e4' 38 12 standard
verify prefer-dark user-paper-reading '#282420' '#3584e4' 38 12 standard

# 湖畔的薄雾只继承深色覆盖，湖水再单独指定浅色普通按钮。
verify prefer-light user-lakeside-mist '#f6f8fa' '#3584e4' 34 10 standard '' '' '' '#e6ebef'
verify prefer-light user-lakeside-water '#f6f8fa' '#3584e4' 34 10 standard '' '' '' '#e6ebef' '#b9def5'
gsettings set org.gnome.desktop.a11y.interface high-contrast true
probe "${fallback[@]}" high-contrast '' '' '#e6e6e7'
gsettings set org.gnome.desktop.a11y.interface high-contrast false
probe user-lakeside-water '#f6f8fa' '#3584e4' 34 10 standard '' '' '' '#e6ebef' '#b9def5'
verify prefer-dark user-lakeside-water '#1e262e' '#3584e4' 34 10 standard '' '' '' '#34404b' '#314b60'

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
        verify "$mode" "${prefix}standard" "$window" '#2190a4' 34 9 native
        verify "$mode" "${prefix}enhanced" "$window" '#2190a4' 34 9 tinted
        verify "$mode" "${prefix}soft" "$window" '#2190a4' 40 12 relaxed
    done
done
./bin/themebridge restore
echo 'Qt 5/6 Widgets 和 Qt 6 Quick 已验证湖畔普通按钮独立改色、海港、纸墨、Adwaita 三种变体及其副本的明暗配色和两种缩放，含回退原因、错误字段、高对比度和配置恢复。'
