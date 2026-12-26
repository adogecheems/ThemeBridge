#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/.build-tools/node_modules/.bin:$PATH"
if [[ ! -f build/build.ninja ]]; then
    meson setup build --prefix="$HOME/.local"
fi
meson compile -C build
cp build/src/theme-light/gtk{,-dark}.css src/
