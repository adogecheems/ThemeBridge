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
from themebridge.capabilities import NATIVE_DRAWINGS, drawing_style
from themebridge.catalog import IMPORT_MARKER, builtin_files, load_catalog
from themebridge.custom_gtk import gtk3_overrides, render_gtk3, render_tokens
from themebridge.engines import (GTK3_MODULE, GTK4_LOADER, GTK4_MODULE, KIRIGAMI_PLUGIN, OVERLAY_TEMPLATES,
                                 PROVIDERS, artifacts, plan)
from themebridge.gtk_settings_css import settings_resource, write_settings
from themebridge.gtk_resources import NATIVE, REFERENCE, SHARED, link_shared, resources, shared_import
from tools import tokens

GTK = ROOT / tokens.GTK.parent
QT = ROOT / tokens.QT.parent
BUILD = ROOT / "build"
TARGET = BUILD / "bundle"
MARKER = ".themebridge-bundle"


def inputs(root):
    return [Path("tokens.json"), *(path.relative_to(root) for path in builtin_files(root))]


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


def build_gtk_modules(source, out):
    compiler = shlex.split(os.environ.get("CC") or "cc")
    for unit, target, dependencies in (
            ("pressed.c", GTK3_MODULE, ("gtk+-3.0",)),
            ("gtk4_runtime.c", GTK4_MODULE, ("gtk4",)),
            ("gtk4_loader.c", GTK4_LOADER, ("gio-2.0", "gmodule-2.0"))):
        (out / target).parent.mkdir(parents=True, exist_ok=True)
        flags = subprocess.check_output(["pkg-config", "--cflags", "--libs", *dependencies], text=True)
        run(*compiler, "-std=c11", "-shared", "-fPIC", "-Wno-deprecated-declarations",
            source / "src" / unit, "-o", out / target, *shlex.split(flags), "-ldl")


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

    # 原生系列共用 Sass，独立控件尺寸和交互色在 GTK 3 的配置段中生效。
    # 菜单、连体按钮、表格等始终保留基础尺寸。旧模板仍按各自参数编译。
    templates = {}
    for key in catalog.styles:
        native = drawing_style(catalog.profiles[key]) in NATIVE_DRAWINGS
        data = catalog.tokens if native else catalog.resolve(key)
        templates.setdefault(tokens.render_sass(data), []).append(key)
    sass = source / "src/sass"

    shared = out / SHARED
    shared.mkdir()
    build_gtk_modules(source, out)
    base = stage / "usr/share/themes" / GTK.name
    shutil.copytree(base / "gtk-3.0/assets", shared / "assets")
    # 相同的 SVG 同时供两个 GTK 版本使用。
    for asset in (base / "gtk-4.0/assets").iterdir():
        if (shared / "assets" / asset.name).read_bytes() != asset.read_bytes():
            raise ValueError(f"GTK 图片不一致 {asset.name}")

    def compile_pair(pair):
        template, accent = pair
        keys = templates[template]
        print(f"GTK 3/4 {', '.join(keys)} {accent}", flush=True)
        dest = work / catalog.theme_name(accent, False, keys[0])
        dest.mkdir()
        (dest / "_accent.scss").write_text(template.replace("@ACCENT@", accent))
        # One Dart Sass process compiles all unique entry points for a pair.
        run("sass", "--no-source-map", "--load-path", dest,
            f"{sass}/gtk.scss:{dest}/gtk.css",
            f"{sass}/gtk-dark.scss:{dest}/gtk-dark.css",
            f"{sass}/gtk4/libadwaita-tweaks.scss:{dest}/libadwaita-tweaks.css")
        return dest, keys, accent

    def install_pair(dest, key, accent):
        for dark in (False, True):
            template = GTK.name + ("-dark" if dark else "")
            name = catalog.theme_name(accent, dark, key)
            theme = shutil.copytree(stage / "usr/share/themes" / template, themes / name,
                                    ignore=shutil.ignore_patterns("assets"))
            link_shared(theme)
            index = theme / "index.theme"
            index.write_text(index.read_text().replace(template, name))
            profile = catalog.profiles[key]
            for sheet in ("gtk.css", "gtk-dark.css"):
                is_dark = dark or sheet == "gtk-dark.css"
                template_css = (dest / ("gtk-dark.css" if is_dark else "gtk.css")).read_text()
                base_css, marker, native = template_css.partition(NATIVE)
                css = shared_import(shared, base_css)
                if marker:
                    css += marker + "\n" + shared_import(shared, native)
                (theme / "gtk-3.0" / sheet).write_text(render_gtk3(css, profile, is_dark))
            for sheet in ("libadwaita.css", "libadwaita-tweaks.css", *OVERLAY_TEMPLATES):
                target = theme / "gtk-4.0" / sheet
                source = dest / sheet if sheet == "libadwaita-tweaks.css" else target
                target.write_text(shared_import(shared, source.read_text()))
            (theme / "gtk-4.0/tokens.css").write_text(render_tokens(profile))
            write_settings(theme, profile, catalog.tokens["accents"][accent])

    pairs = [(template, accent) for template in templates for accent in catalog.tokens["accents"]]
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for dest, keys, accent in pool.map(compile_pair, pairs):
            for key in keys:
                install_pair(dest, key, accent)


def build_qt(work, out, kirigami):
    # The upstream build script writes next to its sources. Run in a private
    # copy to leave standalone builds and previously generated plugins intact.
    src = shutil.copytree(QT, work / QT.name,
                          ignore=shutil.ignore_patterns("build", "__pycache__"))
    run("bash", src / "build.sh", kirigami)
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


def bundle_files(out=None, *, providers=PROVIDERS, core=True):
    if core:
        yield from inputs(ROOT)
        yield IMPORT_MARKER
    themes = load_catalog(ROOT).themes
    yield from artifacts(themes, gtk=GTK, qt=QT, providers=providers)
    if "gtk" in providers and (out is not None or TARGET.is_dir()):
        yield from resources(out or TARGET, themes)


def verify(out, *, providers=PROVIDERS, kirigami="auto"):
    files = inputs(ROOT)
    if inputs(out) != files:
        raise SystemExit("内置主题文件有增减，请重新运行 python3 tools/build.py。")
    for filename in files:
        if (out / filename).read_bytes() != (ROOT / filename).read_bytes():
            raise SystemExit(f"{filename} 已修改，请重新运行 python3 tools/build.py。")
    catalog = load_catalog(out)
    for style in catalog.styles if "gtk" in providers else ():
        profile = catalog.profiles[style]
        css = render_tokens(profile)
        for accent, colors in catalog.tokens["accents"].items():
            expected = f'@define-color accent_bg_color {colors["fill"]};'.lower()
            for dark in (False, True):
                theme = out / "themes" / catalog.theme_name(accent, dark, style)
                if not theme.is_dir():
                    raise FileNotFoundError(f"缺少 GTK 主题目录 {theme}")
                for gtk4, version in ((False, "gtk-3.0"), (True, "gtk-4.0")):
                    resource = theme / version / "navigation.ini"
                    if not resource.is_file() or resource.read_text() != settings_resource(profile, colors, gtk4):
                        raise SystemExit(f"GTK 设置页参数不符 {resource}")
                index = (theme / "index.theme").read_text().splitlines()
                if f"GtkTheme={theme.name}" not in index:
                    raise SystemExit(f"GTK 主题索引异常 {theme}")
                if (theme / "gtk-4.0/tokens.css").read_text() != css:
                    raise SystemExit(f"GTK 4 风格参数不符 {theme}")
                for name in ("gtk-3.0/gtk.css", "gtk-3.0/gtk-dark.css", "gtk-4.0/libadwaita-tweaks.css"):
                    content = (theme / name).read_text()
                    base = REFERENCE.match(content)
                    if not base or expected not in (out / SHARED / base[1]).read_text().lower():
                        raise SystemExit(f"强调色不符 {theme / name}")
                    if name.startswith("gtk-3.0/") and not content.endswith(
                            gtk3_overrides(profile, dark or name.endswith("gtk-dark.css"))):
                        raise SystemExit(f"GTK 3 风格参数不符 {theme / name}")
    for name in bundle_files(out, providers=providers):
        path = out / name
        if not path.is_file() or not path.stat().st_size:
            raise SystemExit(f"缺失或为空的文件 {path}")
    parts = ["核心"]
    if "gtk" in providers:
        parts.append(f"{len(catalog.themes)} 个 GTK 主题")
    if "qt" in providers:
        parts.append("Qt 5/6 Widgets 和 Qt 6 Quick")
    plugin = out / KIRIGAMI_PLUGIN
    if kirigami == "on" or (kirigami == "auto" and os.path.lexists(plugin)):
        if not plugin.is_file() or not plugin.stat().st_size or plugin.is_symlink():
            raise SystemExit(f"缺少或损坏的 Kirigami 插件 {plugin}")
        parts.append("Kirigami")
    print("已检查" + "、".join(parts) + "。")


def build(work, kirigami="auto"):
    marker = TARGET / MARKER
    if TARGET.is_symlink() or (TARGET.exists() and
            (marker.is_symlink() or not marker.is_file() or marker.read_bytes() != b"ThemeBridge\n")):
        raise SystemExit(f"现有目录不属于 ThemeBridge，已保留 {TARGET}")
    prepare()
    out = work / "new"
    out.mkdir()
    (out / "builtins").mkdir()
    for filename in inputs(ROOT):
        shutil.copyfile(ROOT / filename, out / filename, follow_symlinks=False)
    builders = {"gtk": lambda: build_gtk(work, out, load_catalog(out)), "qt": lambda: build_qt(work, out, kirigami)}
    for provider in plan("deploy"):
        builders[provider]()
    (out / IMPORT_MARKER).write_text("ThemeBridge\n")
    verify(out, kirigami=kirigami)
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
    parser.add_argument("--kirigami", choices=("auto", "on", "off"), default="auto",
                        help="构建或检查 Kirigami 插件，默认自动检测，可用 on 强制要求或 off 跳过")
    args = parser.parse_args()
    if args.check:
        verify(TARGET, kirigami=args.kirigami)
        return
    if BUILD.is_symlink():
        raise SystemExit(f"构建目录不可使用符号链接 {BUILD}")
    BUILD.mkdir(exist_ok=True)
    with (BUILD / ".build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(dir=BUILD, prefix=".staging-") as tmp:
            build(Path(tmp), args.kirigami)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"ThemeBridge 构建失败，请检查以下信息。{error}")
