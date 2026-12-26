#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""构建 GTK、Qt 主题和原生预览程序，保存在项目的 build/bundle 目录中。"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import fcntl
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from themebridge.catalog import IMPORT_MARKER, load_catalog
from tools import tokens

GTK = ROOT / "engines/adw-gtk3"
QT = ROOT / "engines/QtAdwaita"
BUILD = ROOT / "build"
TARGET = BUILD / "bundle"
MARKER = ".themebridge-bundle"
INPUTS = ("tokens.json", "styles.json")
ACCENT = tokens.GTK / "sass/_accent.scss.in"
CSS = tokens.GTK / "theme-light/gtk4/tokens.css"


def run(*cmd):
    subprocess.run(cmd, check=True, cwd=ROOT)


def prepare():
    if not shutil.which("sass"):
        for project in (ROOT, GTK):
            tools = project / ".build-tools/node_modules/.bin"
            if shutil.which("sass", path=str(tools)):
                os.environ["PATH"] = f'{tools}:{os.environ.get("PATH", "")}'
                break
    needed = ("sass", "meson", "ninja", "qmake6", "qmake-qt5", "make", "pkg-config")
    missing = [name for name in needed if not shutil.which(name)]
    if missing:
        raise SystemExit("缺少构建工具 " + ", ".join(missing) + "。参阅 tools/BUILD.md")
    run(sys.executable, ROOT / "tools/tokens.py")


def build_gtk(work, out, catalog):
    jobs = max(1, int(os.environ.get("JOBS") or "4"))
    themes = out / "themes"
    themes.mkdir()
    # Meson owns the layout and assets. Stage one pair of templates from an
    # isolated snapshot instead of reconfiguring Meson for each combination.
    source = shutil.copytree(GTK, work / "gtk",
                             ignore=shutil.ignore_patterns("build", ".build-tools", "__pycache__"))
    obj, stage = work / "meson", work / "stage"
    run("meson", "setup", obj, source, "--prefix=/usr", "--datadir=share")
    run("meson", "compile", "-C", obj, "-j", str(jobs))
    run("meson", "install", "-C", obj, "--quiet", "--no-rebuild", "--destdir", stage)

    inputs = {key: tokens.render(catalog.resolve(key)) for key in catalog.styles}
    sass = source / "src/sass"

    def compile_pair(pair):
        key, accent = pair
        print(f"GTK 3/4 {key} {accent}", flush=True)
        dest = work / catalog.theme_name(accent, False, key)
        dest.mkdir()
        (dest / "_accent.scss").write_text(inputs[key][ACCENT].replace("@ACCENT@", accent))
        # One Dart Sass process compiles all unique entry points for a pair.
        run("sass", "--no-source-map", "--load-path", dest,
            f"{sass}/gtk.scss:{dest}/gtk.css",
            f"{sass}/gtk-dark.scss:{dest}/gtk-dark.css",
            f"{sass}/gtk4/libadwaita-tweaks.scss:{dest}/libadwaita-tweaks.css")
        for dark in (False, True):
            old = "adw-gtk3-dark" if dark else "adw-gtk3"
            name = catalog.theme_name(accent, dark, key)
            theme = shutil.copytree(stage / "usr/share/themes" / old, themes / name)
            index = theme / "index.theme"
            index.write_text(index.read_text().replace(old, name))
            shutil.copyfile(dest / ("gtk-dark.css" if dark else "gtk.css"), theme / "gtk-3.0/gtk.css")
            shutil.copyfile(dest / "gtk-dark.css", theme / "gtk-3.0/gtk-dark.css")
            shutil.copyfile(dest / "libadwaita-tweaks.css", theme / "gtk-4.0/libadwaita-tweaks.css")
            (theme / "gtk-4.0/tokens.css").write_text(inputs[key][CSS])

    pairs = [(style, accent) for style in catalog.styles for accent in catalog.tokens["accents"]]
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        list(pool.map(compile_pair, pairs))


def build_qt(work, out):
    # The upstream build script writes next to its sources. Run in a private
    # copy to leave standalone builds and previously generated plugins intact.
    src = shutil.copytree(QT, work / "QtAdwaita",
                          ignore=shutil.ignore_patterns("build", "__pycache__"))
    run("bash", src / "build.sh")
    (out / "qt").mkdir()
    (out / "samples").mkdir()
    for part in ("qt5", "qt6", "qml"):
        (src / "build" / part).rename(out / "qt" / part)
    compiler = shlex.split(os.environ.get("CXX") or "c++")
    for version in (5, 6):
        flags = subprocess.check_output(
            ["pkg-config", "--cflags", "--libs", f"Qt{version}Widgets"], text=True)
        run(*compiler, "-std=c++17", "-fPIC", ROOT / "themebridge/samples/widgets.cpp",
            "-o", out / "samples" / f"qt{version}", *shlex.split(flags))


def verify(out):
    for filename in INPUTS:
        if (out / filename).read_bytes() != (ROOT / filename).read_bytes():
            raise SystemExit(f"{filename} 已修改，请重新运行 python3 tools/build.py。")
    catalog = load_catalog(out)
    required = [IMPORT_MARKER, "qt/qt5/styles/libqtadwaita5.so", "qt/qt6/styles/libqtadwaita6.so",
                "qt/qml/QtAdwaita/Theme/libqtadwaitatheme.so", "samples/qt5", "samples/qt6"]
    required.extend("qt/" + str(p.relative_to(QT / "quick"))
                    for p in (QT / "quick/qml").rglob("*") if p.is_file())
    for name in required:
        path = out / name
        if not path.is_file() or not path.stat().st_size:
            raise SystemExit(f"缺失或为空的文件 {path}")
    for style in catalog.styles:
        effective = catalog.resolve(style)
        css = tokens.render(effective)[CSS]
        for accent, colors in effective["accents"].items():
            expected = f'@define-color accent_bg_color {colors["fill"]};'.lower()
            for dark in (False, True):
                theme = out / "themes" / catalog.theme_name(accent, dark, style)
                index = (theme / "index.theme").read_text().splitlines()
                if f"GtkTheme={theme.name}" not in index:
                    raise SystemExit(f"GTK 主题索引异常 {theme}")
                if (theme / "gtk-4.0/tokens.css").read_text() != css:
                    raise SystemExit(f"GTK 4 风格参数不符 {theme}")
                for name in ("gtk-3.0/gtk.css", "gtk-3.0/gtk-dark.css", "gtk-4.0/libadwaita-tweaks.css"):
                    if expected not in (theme / name).read_text().lower():
                        raise SystemExit(f"强调色不符 {theme / name}")
                for name in ("gtk.css", "gtk-dark.css", "libadwaita.css", "accent-widgets.css"):
                    if not (theme / "gtk-4.0" / name).stat().st_size:
                        raise SystemExit(f"GTK 4 样式表为空 {theme / 'gtk-4.0' / name}")
    print(f"已检查 {len(catalog.themes)} 个 GTK 主题、Qt 5/6 Widgets 和 Qt 6 Quick。")


def build(work):
    marker = TARGET / MARKER
    if TARGET.is_symlink() or (TARGET.exists() and
            (marker.is_symlink() or not marker.is_file() or marker.read_bytes() != b"ThemeBridge\n")):
        raise SystemExit(f"现有目录不属于 ThemeBridge，已保留 {TARGET}")
    prepare()
    out = work / "new"
    out.mkdir()
    for filename in INPUTS:
        shutil.copyfile(ROOT / filename, out / filename)
    build_gtk(work, out, load_catalog(out))
    build_qt(work, out)
    # Old, built-in-only engines can share the same tokens.json and styles.json.
    (out / IMPORT_MARKER).write_text("ThemeBridge\n")
    verify(out)
    (out / MARKER).write_text("ThemeBridge\n")
    previous = work / "previous"
    if TARGET.exists():
        TARGET.rename(previous)
    try:
        out.rename(TARGET)
    except BaseException:
        if previous.exists():
            previous.rename(TARGET)
        raise
    print(f"已生成 {TARGET}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="仅检查当前产物")
    args = parser.parse_args()
    if args.check:
        verify(TARGET)
        return
    if BUILD.is_symlink():
        raise SystemExit(f"构建目录不可使用符号链接 {BUILD}")
    BUILD.mkdir(exist_ok=True)
    with (BUILD / ".build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(dir=BUILD, prefix=".staging-") as tmp:
            build(Path(tmp))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"ThemeBridge 构建失败，请检查以下信息。{error}")
