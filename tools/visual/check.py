# SPDX-License-Identifier: GPL-3.0-or-later
"""由 tools/check-visual.sh 在临时用户目录和独立 Xvfb 中启动。"""
import argparse
from itertools import product
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

import cairo

from themebridge import core
from themebridge.engines import QT_STYLE
from themebridge.preview import SAMPLES
from .cases import DEFAULT, GROUPS, drawing_theme, inject, scenarios
from .compare import FRAMES, difference, read_image, search_inset
from .report import write_report

HERE = Path(__file__).resolve().parent
BUILD = core.ROOT / "build"
FONT = "Adwaita Sans 11"


def compile_probes(home):
    for version in ("5", "6"):
        modules = [f"Qt{version}Widgets", f"Qt{version}Test"]
        if version == "6":
            modules += ["Qt6Quick", "Qt6Qml", "Qt6QuickControls2"]
        flags = subprocess.check_output(["pkg-config", "--cflags", "--libs", *modules], text=True)
        subprocess.run([*shlex.split(os.environ["CXX"]), "-std=c++17", "-fPIC", HERE / "qt.cpp",
                        "-o", home / f"qt{version}", *shlex.split(flags)], check=True)


def prepare(home, root):
    if not (home.parent == BUILD and home.name.startswith(".visual-")
            and os.environ.get("GSETTINGS_BACKEND") == "keyfile"
            and Path(os.environ["XDG_DATA_HOME"]) == home / "data"
            and Path(os.environ["XDG_CONFIG_HOME"]) == home / "config"):
        raise RuntimeError("请通过 tools/check-visual.sh 启动隔离环境")
    core.validate(core.BUNDLE)
    if not root.is_relative_to(BUILD) or root.is_relative_to(core.BUNDLE):
        raise ValueError("请在 build/ 下选择独立于主题包的新输出目录")
    root.mkdir(parents=True)
    source = core.ROOT / "builtins/adwaita.tbtheme"
    copy = root / "copy.tbtheme"
    copy.write_text(json.dumps(json.loads(source.read_text()) | {"id": "copy", "name": "Adwaita 副本"},
                               ensure_ascii=False, indent=2))
    for path in (source, core.ROOT / "examples/harbor.tbtheme"):
        shutil.copyfile(path, root / path.name)
    core.import_theme(copy)
    core.import_theme(root / "harbor.tbtheme")
    compile_probes(home)


def settings(home, accent, dark, theme, contrast):
    # 沿用 preview.launch 的键文件和主题路径。各窗口启动后只读取本次快照。
    path = home / "config/glib-2.0/settings/keyfile"
    path.parent.mkdir(parents=True, exist_ok=True)
    scheme = "prefer-dark" if dark else "prefer-light"
    path.write_text(f"""[org/gnome/desktop/interface]
accent-color='{accent}'
color-scheme='{scheme}'
gtk-theme='{theme}'
font-name='{FONT}'
enable-animations=false
[org/gnome/desktop/a11y/interface]
high-contrast={str(contrast).lower()}
""")


def prepare_drawings(root):
    try:
        from themebridge.capabilities import query
    except ModuleNotFoundError as exc:
        raise RuntimeError("drawings 需使用包含 TB-41 接口的源码并重建引擎") from exc

    path = root / "drawings.tbtheme"
    theme = drawing_theme(json.loads((root / "adwaita.tbtheme").read_text()))
    path.write_text(json.dumps(theme, ensure_ascii=False, indent=2))
    core.import_theme(path)
    forecasts = {}
    for scene in scenarios(["drawings"]):
        report = query(core.CATALOG.profiles[scene.style], effects=("search.inset", "button.gradient"))
        if not scene.drawing_info().items() <= report.items():
            raise ValueError(f"{scene.name} 应用前查询与预期不符，{report}")
        for key in ("libadwaita", *core.FRAMEWORKS):
            missing = {"button.gradient": "unsupported-effect"}
            if key in ("qt5", "qt6", "quick"):
                missing["search.inset"] = "unsupported-effect"
            if report["frameworks"][key]["unsupportedEffects"] != missing:
                raise ValueError(f"{scene.name}/{key} 效果回退与预期不符")
        forecasts[scene.name] = report
    return forecasts


def run_probe(home, framework, dest, case, accent, dark, scale, folder):
    dest.mkdir(parents=True)
    env = dict(os.environ, XDG_DATA_DIRS=f"{core.BUNDLE}:/usr/local/share:/usr/share")
    if case.drawing:
        env["TB_VISUAL_SEARCH"] = str(folder / "gtk-4.0/accent-widgets.css")
    info = {}
    with (dest / "probe.log").open("w") as log:
        def run(cmd):
            return subprocess.check_output(cmd, text=True, env=env, stderr=log, timeout=45).strip()

        if framework in ("gtk3", "gtk4", "adw"):
            env["GDK_SCALE"] = str(scale)
            if framework == "adw":
                env["ADW_DEBUG_ACCENT_COLOR"] = accent
            elif case.contrast:
                system = "HighContrastInverse" if dark else "HighContrast"
                env["GTK_THEME"] = system if framework == "gtk3" else "Default"
            else:
                version = framework[-1]
                sheet = folder / f"gtk-{version}.0/gtk.css"
                info["css"] = run([sys.executable, SAMPLES / "gtk_diagnose.py", version, folder.name, sheet])
                env["GTK_THEME"] = folder.name
            cmd = [sys.executable, HERE / "gtk.py", framework, dest, core.ACCENTS[accent]["fill"]]
        else:
            version = "qt5" if framework == "qt5" else "qt6"
            env.update(QT_SCALE_FACTOR=str(scale), QT_STYLE_OVERRIDE=QT_STYLE,
                       THEMEBRIDGE_PREVIEW_FONT="1", QT_QUICK_CONTROLS_STYLE=QT_STYLE,
                       QT_PLUGIN_PATH=str(core.BUNDLE / "qt" / version),
                       QML_IMPORT_PATH=str(core.BUNDLE / "qt/qml"))
            cmd = [home / version, framework, dest]
        return info | json.loads(run(cmd))


def compare_frame(args, data, path, case_id, framework, control, state, scale, references):
    root = args.output
    actual = read_image(root / path, scale)
    if args.baseline:
        references["baseline"] = Path("baseline") / path
    for kind, target in references.items():
        diff = path.with_name(f"{path.stem}-{kind}.png")
        try:
            if kind == "baseline":
                (root / target).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(args.baseline / path, root / target)
            metrics = difference(actual, read_image(root / target, scale), root / diff, args.tolerance)
        except (OSError, ValueError, cairo.Error) as exc:
            data["errors"].append(f"{path} 与 {target} 对照失败，{exc}")
            continue
        limit = args.native_limit if kind == "native" else 0
        failed = (metrics["changed"] == 0 if kind == "distinct" else
                  limit is not None and metrics["changed"] > limit)
        data["comparisons"].append(dict(case=str(case_id), framework=framework,
                                        control=control, state=state, kind=kind, actual=str(path),
                                        reference=str(target), diff=str(diff), failed=failed, **metrics))
        if failed:
            print(f"超限 {path} 对照 {target}，差异 {metrics['changed']} 像素", file=sys.stderr)


def measure(args, data, home, scene, group, framework, folder, accent, dark, scale):
    case_id = group / scene.name
    reference = group / ("contrast" if scene.contrast else "enhanced") / "adw"
    label = "libadwaita" if scene.drawing and framework == "adw" else framework
    dest = reference if label == "adw" else case_id / label
    if framework == "adw" and str(dest) in data["probes"]:
        return
    try:
        info = run_probe(home, framework, args.output / dest, scene, accent, dark, scale, folder)
        data["probes"][str(dest)] = info
        expected = scene.expected(framework, folder.name, dark,
                                  fields=args.require_fields or "validationField" in info)
        if scene.drawing and framework in ("adw", "gtk3", "gtk4"):
            image = read_image(args.output / dest / "search-normal.png", scale)
            info["searchInset"] = search_inset(image, scale)
            if scene.drawing != "standard":
                expected["searchInset"] = 13 if scene.drawing == "soft" else 9
        if not expected.items() <= info.items():
            data["errors"].append(f"{dest} 请求与实测不符，预期 {expected}，实测 {info}")
    except (OSError, ValueError, cairo.Error, subprocess.SubprocessError) as exc:
        data["errors"].append(f"{dest} 采集失败，详见 {dest}/probe.log，{exc}")
        return

    for control, state in ([("search", "normal")] if scene.drawing else FRAMES):
        filename = f"{control}-{state}.png"
        references = {}
        if scene.drawing:
            if pair := scene.drawing_reference(framework):
                kind, target = pair
                references[kind] = group / target / label / filename
        elif framework != "adw":
            references["native"] = reference / filename
            equivalent = scene.reference(framework)
            if equivalent:
                references["equivalent"] = group / equivalent / framework / filename
        try:
            compare_frame(args, data, dest / filename, dest.parent, label, control, state, scale, references)
        except (OSError, ValueError, cairo.Error) as exc:
            data["errors"].append(f"{dest}/{filename} 对照失败，{exc}")


def baseline_commit(root):
    report = json.loads((root / "results.json").read_text())
    rows = report.get("comparisons") if isinstance(report, dict) else None
    if not isinstance(rows, list) or not rows or report.get("errors") != [] or any(
            not isinstance(row, dict) or row.get("failed") is not False for row in rows):
        raise ValueError("基线缺少完整对照，或有采集错误、超限记录")
    return report.get("commit")


def check(args):
    home = Path.home()
    previous = baseline_commit(args.baseline) if args.baseline else None
    prepare(home, args.output)
    data = dict(commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                dirty=bool(subprocess.check_output(["git", "status", "--porcelain"])), font=FONT,
                tolerance=args.tolerance, nativeLimit=args.native_limit, probes={}, errors=[],
                comparisons=[], baselineCommit=previous)
    if "drawings" in args.case:
        data["drawings"] = prepare_drawings(args.output)
    for accent, mode, scale in dict.fromkeys(product(args.accent, args.scheme, args.scale)):
        group = Path(accent) / mode / f"{scale}x"
        dark = mode == "dark"
        for scene in scenarios(args.case):
            print(f"采集 {group / scene.name}", flush=True)
            folder = core.prepare_theme(core.BUNDLE, home / "data", accent, dark, scene.style)
            settings(home, accent, dark, folder.name, scene.contrast)
            with inject(scene, folder, home / "data"):
                for framework in ("adw", *core.FRAMEWORKS):
                    measure(args, data, home, scene, group, framework, folder, accent, dark, scale)
    (args.output / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    write_report(args.output, data)
    failed = sum(row["failed"] for row in data["comparisons"])
    for error in data["errors"]:
        print(error, file=sys.stderr)
    print(f"{len(data['probes'])} 次采集，{len(data['comparisons'])} 组对照，"
          f"超限 {failed} 组，错误 {len(data['errors'])} 条。报告见 {args.output / 'index.html'}")
    return int(bool(failed or data["errors"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="build/ 下未使用的新目录")
    parser.add_argument("--case", nargs="+", choices=GROUPS, default=DEFAULT, help="场景组，可多选")
    parser.add_argument("--accent", nargs="+", choices=core.ACCENTS, default=["teal"], help="强调色")
    parser.add_argument("--scheme", nargs="+", choices=["light", "dark"], default=["light", "dark"])
    parser.add_argument("--scale", nargs="+", type=int, choices=[1, 2], default=[1, 2])
    parser.add_argument("--baseline", type=Path, help="同环境上次通过的输出目录")
    parser.add_argument("--require-fields", action="store_true", help="强制要求 TB-40 的 Qt 校验字段")
    parser.add_argument("--native-limit", type=int, help="每图允许偏离原生的物理像素数，默认只记录")
    parser.add_argument("--tolerance", type=int, default=1, help="RGB 单通道容差，默认 1")
    args = parser.parse_args()
    if not 0 <= args.tolerance < 255 or (args.native_limit is not None and args.native_limit < 0):
        parser.error("通道容差需在 0 到 254 之间，像素上限不能为负数")
    args.output = args.output.resolve()
    try:
        return check(args)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
