#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""离屏验证同一窗口中切换变体、保留自定颜色及恢复平台默认值。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from themebridge.catalog import load_catalog
from themebridge.engines import KIRIGAMI_PLUGIN, REGISTRY
from themebridge.qt_adapter import environment


def run(bundle, home, app, dark, contrast, formcard):
    catalog = load_catalog(bundle)
    data = home / "data"
    config = home / "config"
    settings = config / "glib-2.0/settings/keyfile"
    settings.parent.mkdir(parents=True)
    scheme = "prefer-dark" if dark else "prefer-light"
    settings.write_text(f"""[org/gnome/desktop/interface]
accent-color='pink'
color-scheme='{scheme}'
enable-animations=false
[org/gnome/desktop/a11y/interface]
high-contrast={str(contrast).lower()}
""")
    env = environment(bundle, REGISTRY["kirigami"], dict(
        PATH=os.environ["PATH"], LANG="C.UTF-8", HOME=str(home), XDG_RUNTIME_DIR=str(home),
        XDG_CONFIG_HOME=str(config), XDG_DATA_HOME=str(data), XDG_CURRENT_DESKTOP="GNOME",
        GSETTINGS_BACKEND="keyfile", DBUS_SESSION_BUS_ADDRESS="disabled:",
        QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
        QT_FORCE_STDERR_LOGGING="1", QT_MESSAGE_PATTERN="%{message}"))
    path = data / "themebridge/.themebridge-integration.json"
    path.parent.mkdir(parents=True)

    def apply(style):
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(dict(version=1, selection=catalog.selection(style))))
        temp.replace(path)

    styles = ["enhanced"] if contrast else ["standard", "soft", "enhanced", "standard"]
    apply(styles[0])
    command = ["qml6", "-a", app, "--quit-after", "10000", HERE / "Check.qml", "--",
               ",".join(styles), scheme]
    if contrast:
        command.append("--contrast")
    if formcard:
        command.append("--formcard")
    print(app, scheme, "高对比度" if contrast else "普通", flush=True)
    with subprocess.Popen(command, env=env, stderr=subprocess.PIPE, text=True) as process:
        for line in process.stderr:
            print(line.rstrip())
            if styles and line.startswith(f"通过 {styles[0]} "):
                styles.pop(0)
                if styles:
                    apply(styles[0])
        if process.wait() or styles:
            raise SystemExit("Kirigami 控件检查未通过")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=ROOT / "build/bundle", help="构建产物目录")
    parser.add_argument("--formcard", action="store_true", help="加测 Kirigami Addons 表单卡片")
    args = parser.parse_args()
    if not (args.bundle / KIRIGAMI_PLUGIN).is_file():
        parser.error("构建产物中缺少 Kirigami 平台插件")
    for app in ("gui", "widget"):
        for dark in (False, True):
            for contrast in (False, True):
                with TemporaryDirectory(prefix="themebridge-kirigami-") as home:
                    run(args.bundle.resolve(), Path(home), app, dark, contrast, args.formcard)
