#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -eu
cd "$(dirname "$0")"
root=$PWD
compile() (
    mkdir -p "build/$1"
    cd "build/$1"
    "$2" "$root/$3"
    make -s -j"${JOBS:-2}"
)
for major in 6 5; do
    if [[ "$major" == 6 ]]; then tool=qmake6; else tool=qmake-qt5; fi
    compile "widgets$major" "$tool" widgets/widgets.pro
    mkdir -p "build/qt$major/styles"
    install -m755 "build/widgets$major/libthemebridgeqt$major.so" "build/qt$major/styles/"
done
compile quick qmake6 quick/plugin/settings.pro
stage=$(mktemp -d build/qml-stage.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
cp -R quick/qml "$stage/new"
install -m755 build/quick/libthemebridgeqttheme.so "$stage/new/ThemeBridgeQt/Theme/"
if [[ -d build/qml ]]; then mv build/qml "$stage/old"; fi
mv "$stage/new" build/qml

# 单独生成平台插件，常规 Widgets 和 Quick 不链接 Kirigami。
kirigami=${1:-auto}
platform=build/qt6/kf6/kirigami/platform
if [[ "$kirigami" == auto ]]; then
    kirigami=off
    headers="$(qmake6 -query QT_INSTALL_PREFIX)/include/KF6/Kirigami/Platform"
    if [[ -f "$headers/PlatformPluginFactory" && -f "$(qmake6 -query QT_INSTALL_LIBS)/libKirigamiPlatform.so" ]] &&
            awk '/^#define KIRIGAMIPLATFORM_VERSION_MINOR / { ok = $3 >= 7 } END { exit !ok }' "$headers/kirigamiplatform_version.h"; then
        kirigami=on
    fi
fi
if [[ "$kirigami" == on ]]; then
    compile kirigami qmake6 kirigami/kirigami.pro
    install -Dm755 build/kirigami/ThemeBridgeQt.so "$platform/ThemeBridgeQt.so"
else
    rm -f -- "$platform/ThemeBridgeQt.so"
fi
