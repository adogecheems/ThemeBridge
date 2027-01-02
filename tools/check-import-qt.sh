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
    gsettings set org.gnome.desktop.interface color-scheme "$1"
    ./bin/themebridge apply --style "$2"
    requested=$2
    shift
    probe "$@"
}
gsettings set org.gnome.desktop.interface accent-color blue
harbor=(user-harbor-daybreak '#e4f1ef' '#006d70' 32 5 standard)
fallback=(standard '#fafafb' '#3584e4' 34 9 native)
verify prefer-light "${harbor[@]}"

# 仅修改临时目录中的部署副本。保留原文件，恢复后再测试下一轮应用。
profile="$XDG_DATA_HOME/themebridge/.themebridge-integration.json"
# 隐藏全部 GTK 入口，改用外部主题。Qt 仍读取已发布选择。
gtk_theme=$(gsettings get org.gnome.desktop.interface gtk-theme)
mv "$XDG_DATA_HOME/themes" "$tmp/gtk-hidden"
gsettings set org.gnome.desktop.interface gtk-theme Adwaita
probe "${harbor[@]}"
mv "$tmp/gtk-hidden" "$XDG_DATA_HOME/themes"
# 只复原本测试临时改动的键，否则下一轮切换会触发外部改选保护。
gsettings set org.gnome.desktop.interface gtk-theme "$gtk_theme"
test "$(gsettings get org.gnome.desktop.interface gtk-theme)" = "$gtk_theme"
requested=""
mv "$profile" "$tmp/saved.json"
probe "${fallback[@]}" not-applied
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
record = json.loads((root / "saved.json").read_text())
data = record["selection"]["profile"]
def save(name, profile):
    selection = record["selection"] | {"profile": profile}
    (root / name).write_text(json.dumps(record | {"selection": selection}))
for key, changes in (("unsupported-version", {"version": 3}), ("mismatch", {"style": "user-harbor-swell"}),
                     ("future", {"drawingStyle": "future"}), ("v1", {"version": 1})):
    save(key, data | changes)
save("unversioned", {k: v for k, v in data.items() if k != "version"})
bad_color = {"button": {"background": {"dark": "red"}}}
save("bad-color", data | {"controls": bad_color})
data["palette"]["dark"]["ink"] = "red"
save("invalid", data)
PYTHON
requested=user-harbor-daybreak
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

# 用不同的变体标识验证按模板绘制，明暗两套色板分别覆盖窗口与控件。
data.update(id="custom", name="个人配色", variants={
    "chosen": {"name": "自选", "drawingStyle": "relaxed", "mix": {"surface": 4},
               "palette": {"light": {"window": "#f6efdf"}, "dark": {"button": "#34404b"}}},
    "fixed": {"name": "固定", "drawingStyle": "tinted", "mix": {"surface": 9},
              "palette": {"light": {"accent": "#d56199", "ink": "#a2326c"},
                          "dark": {"accent": "#d56199", "ink": "#ffa0d8"}},
              "controls": {"button": {"background": {"light": "#b9def5"}}}},
    "neutral": {"name": "中性", "drawingStyle": "native", "mix": {"surface": 15}},
})
Path(sys.argv[1]).with_name("custom.tbtheme").write_text(json.dumps(data))
PY
./bin/themebridge import "$tmp/copy.tbtheme"
./bin/themebridge import "$tmp/custom.tbtheme"
gsettings set org.gnome.desktop.interface accent-color teal
for prefix in '' user-copy-; do
    verify prefer-light "${prefix}standard" '#fafafb' '#2190a4' 34 9 native '' '' '' '#e6e6e7'
    verify prefer-light "${prefix}enhanced" '#edf4f6' '#2190a4' 34 9 tinted '' '' '' '#dae1e3'
    verify prefer-light "${prefix}soft" '#f6f8fa' '#2190a4' 40 12 relaxed '' '' '' '#e3e5e6'
    verify prefer-dark "${prefix}standard" '#222226' '#2190a4' 34 9 native '' '' '' '#38383b'
    verify prefer-dark "${prefix}enhanced" '#22282d' '#2190a4' 34 9 tinted '' '' '' '#383d42'
    verify prefer-dark "${prefix}soft" '#222428' '#2190a4' 40 12 relaxed '' '' '' '#38393d'
done
verify prefer-light user-custom-chosen '#f6efdf' '#2190a4' 34 9 relaxed '' '' '' '#e6e6e7'
verify prefer-dark user-custom-chosen '#222428' '#2190a4' 34 9 relaxed '' '' '' '#34404b'
verify prefer-light user-custom-fixed '#f9f4f8' '#d56199' 34 9 tinted '' '' '' '#e5e1e5' '#b9def5'
verify prefer-dark user-custom-fixed '#29242a' '#d56199' 34 9 tinted '' '' '' '#3e393f'
gsettings set org.gnome.desktop.a11y.interface high-contrast true
probe standard '#222226' '#2190a4' 34 9 native high-contrast '' '' '#38383b'
gsettings set org.gnome.desktop.a11y.interface high-contrast false
probe user-custom-fixed '#29242a' '#d56199' 34 9 tinted '' '' '' '#3e393f'
verify prefer-light user-custom-neutral '#fafafb' '#2190a4' 34 9 native '' '' '' '#e6e6e7'
./bin/themebridge restore
echo 'Qt 5/6 Widgets 和 Qt 6 Quick 已验证湖畔、海港、纸墨、Adwaita 三种变体及其副本的明暗配色和两种缩放，含窗口染色、个人覆盖、回退原因、错误字段、高对比度和配置恢复。'
