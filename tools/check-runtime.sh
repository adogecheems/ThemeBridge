#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Run under xvfb-run -a on headless machines.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
python3 tools/build.py --check
tmp=$(mktemp -d "$PWD/build/.runtime-XXXXXXXX")
trap 'rm -r -- "$tmp"' EXIT
export HOME="$tmp" TMPDIR="$tmp" XDG_CONFIG_HOME="$tmp/config" XDG_CACHE_HOME="$tmp/cache"
export XDG_DATA_HOME="$tmp/share" GSETTINGS_BACKEND=memory
mkdir -p "$XDG_DATA_HOME" "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME"
ln -s "$PWD/build/bundle/themes" "$XDG_DATA_HOME/themes"
unset GTK_THEME GTK_MODULES
for api in 3.0 4.0; do
    python3 - "$api" <<'PY'
from itertools import product
from pathlib import Path
import gi
import sys
from themebridge.catalog import load_catalog

api = sys.argv[1]
gi.require_version("Gtk", api)
from gi.repository import Gtk

root = Path("build/bundle").resolve()
catalog = load_catalog(root)
errors = []
for theme, sheet in product(catalog.themes, ("gtk.css", "gtk-dark.css")):
    source = root / "themes" / theme / f"gtk-{api}" / sheet
    parser = Gtk.CssProvider()
    parser.connect("parsing-error", lambda _, section, err: errors.append(f"{source}: {err}"))
    parser.load_from_path(str(source))
if errors:
    sys.exit("\n".join(errors))
print(f"GTK {api} 已解析 {2 * len(catalog.themes)} 个样式入口。")
PY
done
for scale in 1 2; do
    for api in 3 4; do
        GDK_SCALE="$scale" python3 engines/themebridge-gtk/scripts/check-variants.py "$api"
    done
done
python3 - <<'PY'
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import os
import subprocess
import sys
from themebridge.catalog import load_catalog

catalog = load_catalog("build/bundle")
def check(pair):
    theme, scale = pair
    env = dict(os.environ, GTK_THEME=theme, GDK_SCALE=scale)
    subprocess.run([sys.executable, "engines/themebridge-gtk/scripts/check-tree-rows.py", "--check"],
                   check=True, env=env)

with ThreadPoolExecutor(max_workers=max(1, int(os.environ.get("JOBS") or "4"))) as pool:
    list(pool.map(check, product(catalog.themes, ("1", "2"))))
print(f"GTK 3 的 {len(catalog.themes)} 个主题均已通过 1× 与 2× 选区测试。")
PY
bash engines/themebridge-qt/tests/test-live.sh build/bundle/qt
# 即使独立控件通过，也要检查五个真实预览窗口使用的布局。
if command -v xvfb-run >/dev/null; then
    tools/check-visual.sh --reading --scheme light --scale 1 --normal-only --output "$tmp/reading"
    tools/check-visual.sh --layers --scheme light --scale 1 --width 760 --output "$tmp/layers"
else
    echo "找不到 xvfb-run，跳过阅读清单和分栏整窗检查。可在具备 Xvfb 的环境运行 tools/check-visual.sh --reading --output build/reading。" >&2
fi
