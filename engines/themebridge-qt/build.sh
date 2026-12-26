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
