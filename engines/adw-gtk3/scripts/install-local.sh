#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
accent=${1:-auto}
if [[ $accent == auto ]]; then
    accent=$(gsettings get org.gnome.desktop.interface accent-color)
    accent=${accent//\'/}
fi
if ! command -v sass >/dev/null; then
    if [[ ! -x .build-tools/node_modules/.bin/sass ]]; then
        npm install --prefix .build-tools --ignore-scripts --no-audit --no-fund --save-exact sass@1.97.3
    fi
    export PATH="$PWD/.build-tools/node_modules/.bin:$PATH"
fi
meson setup --reconfigure build --prefix="$HOME/.local" -Daccent="$accent"
meson compile -C build
meson install -C build --no-rebuild --quiet
