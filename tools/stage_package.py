#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""把 ThemeBridge 暂存到 build 下的空目录，供发行包使用。"""
import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from themebridge import APP_ID
from themebridge.engines import KIRIGAMI_PLUGIN, PROVIDERS, REGISTRY
from themebridge.gtk_resources import link_shared
from tools import build


def copy(source, target):
    if source.resolve() != source:
        raise ValueError(f"暂存文件不可使用符号链接 {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


# 模块、样例、入口各有唯一归属。卸载适配器后核心仍能读取并撤回它的部署。
MODULES = {
    "core": ("__init__", "capabilities", "catalog", "cli", "core", "definition", "diagnostics",
             "engines", "feedback", "gtk_imports", "gtk_login", "gtk_resources", "gtk_state", "integration", "legacy",
             "navigation", "navigation_layout", "navigation_report", "navigation_runtime", "navigation_states", "packages",
             "preview", "processes", "qt_login", "rules", "session", "sync", "theme_cache", "visual"),
    "manager": ("appearance", "gui", "library", "resident", "thumbnails"),
    "gtk": ("custom_gtk", "gtk_adapter", "gtk_navigation_css", "gtk_settings_css"),
    "qt": ("qt_adapter",),
    "kirigami": (),
}
SAMPLES = {"manager": ("thumbnail.py",), "gtk": ("gtk_diagnose.py", "reading.py"),
           "qt": ("Diagnose.qml", "DiagnoseKirigami.qml", *REGISTRY["quick"].qml_samples),
           "kirigami": (REGISTRY["kirigami"].qml_samples[0],)}


def default_components():
    return tuple(key for key in MODULES if key != "kirigami" or not REGISTRY[key].uninstalled(build.TARGET))


def populate(usr, components):
    runtime = usr / "lib/themebridge"
    providers = tuple(key for key in PROVIDERS if key in components)
    for name in build.bundle_files(providers=providers, core="core" in components):
        copy(build.TARGET / name, runtime / name)
    if "kirigami" in components:
        plugin = build.TARGET / KIRIGAMI_PLUGIN
        if not plugin.is_file() or not plugin.stat().st_size:
            raise ValueError("请先运行 python3 tools/build.py --kirigami on 构建 Kirigami 插件")
        copy(plugin, runtime / KIRIGAMI_PLUGIN)
    if "gtk" in components:
        for theme in build.load_catalog(build.ROOT).themes:
            link_shared(runtime / "themes" / theme)
    for component in components:
        for key in MODULES[component]:
            filename = Path("themebridge") / (key + ".py")
            copy(ROOT / filename, runtime / filename)
        for name in SAMPLES.get(component, ()):
            filename = Path("themebridge/samples") / name
            copy(ROOT / filename, runtime / filename)
    for provider in providers:
        engine = "themebridge-" + provider
        copy(ROOT / "engines" / engine / "LICENSE", usr / "share/licenses/themebridge" / engine / "LICENSE")
    if "core" in components:
        copy(ROOT / "engines/themebridge-qt/hidpi.conf", runtime / "hidpi.conf")
        copy(ROOT / "bin/themebridge", runtime / "bin/themebridge")
        (usr / "bin").mkdir()
        (usr / "bin/themebridge").symlink_to("../lib/themebridge/bin/themebridge")
        build.verify(runtime, providers=providers)
    elif providers:
        build.verify(build.TARGET, providers=providers, kirigami="off")
    if "manager" in components:
        desktop = f"{APP_ID}.desktop"
        copy(ROOT / "assets" / desktop, usr / "share/applications" / desktop)
        icon = f"{APP_ID}.svg"
        shared = usr / "share/icons/hicolor/scalable/apps" / icon
        copy(ROOT / "assets" / icon, shared)
        assets = runtime / "assets"
        assets.mkdir()
        (assets / icon).symlink_to(os.path.relpath(shared, assets))


def stage_package(destdir: Path, components=None) -> Path:
    components = default_components() if components is None else tuple(components)
    if not components or len(set(components)) != len(components) or not set(components) <= MODULES.keys():
        raise ValueError("请指定非空且不重复的组件列表")
    destdir = destdir.absolute()
    if (not destdir.is_relative_to(build.BUILD) or destdir == build.BUILD
            or destdir.is_relative_to(build.TARGET) or destdir.resolve() != destdir):
        raise ValueError("暂存目录须在本项目 build/ 下，不能使用 bundle、上级路径或符号链接")
    if destdir.exists() and (not destdir.is_dir() or any(destdir.iterdir())):
        raise ValueError(f"暂存目录非空或不是目录，已保留 {destdir}")

    destdir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destdir.parent, prefix=".package-") as tmp:
        stage = Path(tmp) / "root"
        populate(stage / "usr", components)
        stage.rename(destdir)
    return destdir / "usr/lib/themebridge"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destdir", type=Path, required=True, help="build 下尚未使用的暂存目录")
    parser.add_argument("--component", choices=MODULES, action="append",
                        help="只暂存指定组件，可重复指定。默认包含全部组件")
    args = parser.parse_args()
    try:
        runtime = stage_package(args.destdir, args.component)
    except (OSError, ValueError) as exc:
        sys.exit(f"暂存失败。{exc}")
    print(f"已暂存到 {runtime.parents[2]}，未安装软件或更改桌面设置。")


if __name__ == "__main__":
    main()
