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
from tools import build


def copy(source, target):
    if source.resolve() != source:
        raise ValueError(f"暂存文件不可使用符号链接 {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, target)


def bundle_files():
    # 只按引擎和内置主题清单取文件，忽略输出目录中未声明的插件及其他临时文件。
    yield from build.inputs(ROOT)
    yield from (build.IMPORT_MARKER, "samples/qt5", "samples/qt6", *build.QT_PLUGINS.values())
    quick = build.QT / "quick"
    for source in (quick / "qml").rglob("*"):
        if source.name == "qmldir" or source.suffix in (".qml", ".qmltypes"):
            yield Path("qt") / source.relative_to(quick)

    assets = build.GTK / "src/assets"
    files = ["index.theme", "gtk-3.0/gtk.css", "gtk-3.0/gtk-dark.css", "gtk-3.0/thumbnail.png",
             "gtk-4.0/libadwaita-tweaks.css"]
    files.extend(f"gtk-4.0/{p.name}" for p in (build.GTK / "src/theme-light/gtk4").glob("*.css"))
    files.extend(f"gtk-3.0/assets/{p.name}" for p in assets.iterdir() if p.suffix in (".png", ".svg"))
    files.extend(f"gtk-4.0/assets/{p.name}" for p in assets.glob("*.svg"))
    for name in build.load_catalog(ROOT).themes:
        for filename in files:
            yield Path("themes") / name / filename


def populate(usr):
    runtime = usr / "lib/themebridge"
    for name in bundle_files():
        copy(build.TARGET / name, runtime / name)
    for pattern in ("*.py", "samples/*.py", "samples/*.qml"):
        for source in (ROOT / "themebridge").glob(pattern):
            copy(source, runtime / source.relative_to(ROOT))
    copy(ROOT / "bin/themebridge", runtime / "bin/themebridge")
    build.verify(runtime)

    # 两个入口共用同一程序，管理器也从系统图标目录读取同一份图标。
    (usr / "bin").mkdir()
    (usr / "bin/themebridge").symlink_to("../lib/themebridge/bin/themebridge")
    desktop = f"{APP_ID}.desktop"
    copy(ROOT / "assets" / desktop, usr / "share/applications" / desktop)
    icon = f"{APP_ID}.svg"
    shared = usr / "share/icons/hicolor/scalable/apps" / icon
    copy(ROOT / "assets" / icon, shared)
    assets = runtime / "assets"
    assets.mkdir()
    (assets / icon).symlink_to(os.path.relpath(shared, assets))
    for engine in ("themebridge-gtk", "themebridge-qt"):
        copy(ROOT / "engines" / engine / "LICENSE", usr / "share/licenses/themebridge" / engine / "LICENSE")


def stage_package(destdir: Path) -> Path:
    destdir = destdir.absolute()
    if (not destdir.is_relative_to(build.BUILD) or destdir == build.BUILD
            or destdir.is_relative_to(build.TARGET) or destdir.resolve() != destdir):
        raise ValueError("暂存目录须在本项目 build/ 下，不能使用 bundle、上级路径或符号链接")
    if destdir.exists() and (not destdir.is_dir() or any(destdir.iterdir())):
        raise ValueError(f"暂存目录非空或不是目录，已保留 {destdir}")

    destdir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destdir.parent, prefix=".package-") as tmp:
        stage = Path(tmp) / "root"
        populate(stage / "usr")
        stage.rename(destdir)
    return destdir / "usr/lib/themebridge"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destdir", type=Path, required=True, help="build 下尚未使用的暂存目录")
    args = parser.parse_args()
    try:
        runtime = stage_package(args.destdir)
    except (OSError, ValueError) as exc:
        sys.exit(f"暂存失败。{exc}")
    print(f"已暂存到 {runtime.parents[2]}，未安装软件或更改桌面设置。")


if __name__ == "__main__":
    main()
