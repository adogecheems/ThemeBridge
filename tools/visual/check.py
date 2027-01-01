# SPDX-License-Identifier: GPL-3.0-or-later
"""由 tools/check-visual.sh 在临时用户目录和独立 Xvfb 中启动。"""
import argparse
from contextlib import contextmanager
from itertools import product
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

import cairo

from themebridge import core, gtk_adapter
from themebridge.custom_gtk import render_tokens
from themebridge.engines import QT_STYLE, REGISTRY, available_frameworks
from themebridge.preview import SAMPLES, write_preview_selection
from themebridge.integration import DesktopIntegration
from .cases import DEFAULT, GROUPS, QT_FRAMEWORKS, VARIANTS, check_kirigami, drawing_theme, inject, scenarios
from .compare import frames, difference, read_image, search_inset
from .consistency import deviations, held_like_hover
from .report import write_report
from .layer_layout import check_frame

HERE = Path(__file__).resolve().parent
BUILD = core.ROOT / "build"
FONT = "Adwaita Sans 11"


def compile_probes(home, frameworks):
    versions = {"5" if key == "qt5" else "6" for key in frameworks if key in QT_FRAMEWORKS}
    for version in sorted(versions):
        modules = [f"Qt{version}Widgets", f"Qt{version}Test"]
        if version == "6":
            modules += ["Qt6Quick", "Qt6Qml", "Qt6QuickControls2"]
        flags = subprocess.check_output(["pkg-config", "--cflags", "--libs", *modules], text=True)
        subprocess.run([*shlex.split(os.environ["CXX"]), "-std=c++17", "-fPIC", HERE / "qt.cpp",
                        "-o", home / f"qt{version}", *shlex.split(flags)], check=True)


def prepare_output(home, root):
    if not (home.parent == BUILD and home.name.startswith(".visual-")
            and os.environ.get("GSETTINGS_BACKEND") == "keyfile"
            and Path(os.environ["XDG_DATA_HOME"]) == home / "data"
            and Path(os.environ["XDG_CONFIG_HOME"]) == home / "config"):
        raise RuntimeError("请通过 tools/check-visual.sh 启动隔离环境")
    core.validate(core.BUNDLE)
    if not root.is_relative_to(BUILD) or root.is_relative_to(core.BUNDLE):
        raise ValueError("请在 build/ 下选择独立于主题包的新输出目录")
    root.mkdir(parents=True)


def prepare(home, root, frameworks):
    for key in frameworks:
        target = REGISTRY[key]
        if target.optional and target.probe(core.BUNDLE, "")["status"] != "ready":
            raise RuntimeError(f"{target.name} 插件缺失或损坏，请检查构建产物")
    prepare_output(home, root)
    source = core.ROOT / "builtins/adwaita.tbtheme"
    copy = root / "copy.tbtheme"
    copy.write_text(json.dumps(json.loads(source.read_text()) | {"id": "copy", "name": "Adwaita 副本"},
                               ensure_ascii=False, indent=2))
    for path in (source, core.ROOT / "examples/harbor.tbtheme"):
        shutil.copyfile(path, root / path.name)
    core.import_theme(copy)
    core.import_theme(root / "harbor.tbtheme")
    compile_probes(home, frameworks)


def settings(home, accent, dark, theme, contrast, *, animations=False):
    # 沿用 preview.launch 的键文件和主题路径。各窗口启动后只读取本次快照。
    path = home / "config/glib-2.0/settings/keyfile"
    path.parent.mkdir(parents=True, exist_ok=True)
    scheme = "prefer-dark" if dark else "prefer-light"
    path.write_text(f"""[org/gnome/desktop/interface]
accent-color='{accent}'
color-scheme='{scheme}'
gtk-theme='{theme}'
font-name='{FONT}'
enable-animations={str(animations).lower()}
[org/gnome/desktop/a11y/interface]
high-contrast={str(contrast).lower()}
""")


@contextmanager
def deployment(home, scene, accent, dark):
    # 由独立进程读取最新键文件。复用同一进程会缓存上一场景的 GSettings。
    app = DesktopIntegration(None)
    cli = app.executable
    files = app.files()
    folder = home / "data/themes" / core.theme_name(accent, dark, scene.style)

    def theme():
        return subprocess.check_output(["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"],
                                       text=True).strip()

    settings(home, accent, dark, "Default", False)
    subprocess.run([cli, "apply", "--style", scene.style], check=True)
    try:
        if (not folder.is_symlink() or theme() != repr(folder.name)
                or app.state()["themes"] != [folder.name]
                or app.css.read_text() != app.css_block(scene.style)
                or any(path.read_text() != expected for path, expected in files.items())):
            raise ValueError(f"{folder.name} 的主题路径、样式导入或环境配置错误")
        if scene.contrast:
            settings(home, accent, dark, folder.name, True)
        yield folder
    finally:
        subprocess.run([cli, "restore"], check=True)
        if (theme() != "'Default'" or folder.is_symlink() or app.css.exists()
                or any(path.exists() for path in files) or app.integrated):
            raise ValueError(f"{folder.name} 未完整恢复")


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
        report = query(core.CATALOG.profiles[scene.style], effects=("search.inset", "button.gradient", "button.innerShadow"))
        if not scene.drawing_info().items() <= report.items():
            raise ValueError(f"{scene.name} 应用前查询与预期不符，{report}")
        for key in REGISTRY:
            missing = {"button.innerShadow": "unsupported-effect"}
            if key in QT_FRAMEWORKS:
                missing["search.inset"] = "unsupported-effect"
            if report["frameworks"][key]["unsupportedEffects"] != missing:
                raise ValueError(f"{scene.name}/{key} 效果回退与预期不符")
        forecasts[scene.name] = report
    return forecasts


def run_probe(home, framework, dest, case, accent, dark, scale, folder, applied, normal_only, *, window_tint=0):
    dest.mkdir(parents=True)
    env = os.environ.copy()
    if case.layer_width:
        env["TB_VISUAL_LAYERS"] = str(case.layer_width)
    if window_tint:
        env["TB_VISUAL_WINDOW_TINT"] = str(window_tint)
    if not applied:
        env.update(XDG_DATA_DIRS=f"{core.BUNDLE}:/usr/local/share:/usr/share", XDG_DATA_HOME=str(home / "preview"))
    if normal_only:
        env["TB_VISUAL_NORMAL_ONLY"] = "1"
    if case.drawing:
        env["TB_VISUAL_SEARCH"] = "1"
    if framework == "libadwaita":
        if applied:
            # 实际应用从用户 gtk.css 导入统一入口。禁止探针再添加自己的 provider。
            env["TB_VISUAL_DEPLOYED"] = "1"
            overlay = gtk_adapter.overlay_path(core.BUNDLE, home / "data/themebridge", core.CATALOG, case.style)
            folder = overlay.parent.parent
        if (folder / "gtk-4.0/tokens.css").read_text() != render_tokens(core.CATALOG.profiles[case.style]):
            raise ValueError(f"{folder.name} 的叠加参数与请求的变体不符")
        env["TB_VISUAL_OVERLAY"] = str(folder / "gtk-4.0/accent-widgets.css")
    info = {}
    with (dest / "probe.log").open("w") as log:
        def run(cmd):
            return subprocess.check_output(cmd, text=True, env=env, stderr=log, timeout=90).strip()

        if framework in ("gtk3", "gtk4", "adw", "libadwaita"):
            env["GDK_SCALE"] = str(scale)
            if framework in ("adw", "libadwaita"):
                env["ADW_DEBUG_ACCENT_COLOR"] = accent
            else:
                if not case.contrast:
                    version = framework[-1]
                    sheet = folder / f"gtk-{version}.0/gtk.css"
                    info["css"] = run([sys.executable, SAMPLES / "gtk_diagnose.py", version, folder.name, sheet])
                # Xvfb 没有用户登录环境，根据已核对的构建和部署路径启动实际模块。
                env.update(gtk_adapter.preview_environment(core.BUNDLE, REGISTRY[framework],
                                                           folder.name, dark, case.contrast))
            cmd = [sys.executable, HERE / "gtk.py", framework, dest, core.ACCENTS[accent]["fill"]]
        else:
            version = "qt5" if framework == "qt5" else "qt6"
            # Qt 引擎只在 GNOME 会话读取键文件中的桌面字体。
            env.update(XDG_CURRENT_DESKTOP="GNOME", QT_SCALE_FACTOR=str(scale),
                       QT_FONT_DPI="96", QT_STYLE_OVERRIDE=QT_STYLE,
                       THEMEBRIDGE_PREVIEW_FONT="1", QT_QUICK_CONTROLS_STYLE=QT_STYLE,
                       QT_PLUGIN_PATH=str(core.BUNDLE / "qt" / version),
                       QML_IMPORT_PATH=str(core.BUNDLE / "qt/qml"))
            cmd = [home / version, framework, dest]
        return info | json.loads(run(cmd))


def compare_frame(args, data, path, case_id, framework, control, state, scale, references, *,
                  scene=None, native=None, accent=None):
    root = args.output
    canvas = (scene.layer_width, 320) if control == "layers" else (256, 72)
    actual = read_image(root / path, scale, canvas)
    if args.baseline:
        references["baseline"] = Path("baseline") / path
    for kind, target in references.items():
        diff = path.with_name(f"{path.stem}-{kind}.png")
        try:
            if kind == "baseline":
                (root / target).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(args.baseline / path, root / target)
            tolerance = 0 if kind in ("official", "canvas", "preview", "contrast") else args.tolerance
            reference = read_image(root / target, scale, canvas)
            metrics = difference(actual, reference, root / diff, tolerance)
            problems = []
            if control == "layers" and kind not in ("preview", "baseline"):
                official = reference if target == native else read_image(root / native, scale, canvas)
                original = read_image(root / path.with_name("layers.png"), scale, canvas) if state == "changed" else None
                problems, measurements = check_frame(
                    actual, reference if kind == "variant" else None, official, scale, scene, state,
                    int(core.ACCENTS[accent]["fill"][1:], 16), original=original)
                metrics.update(measurements)
            elif kind == "variant":
                problems = deviations(root, data["probes"], target, path, reference, actual,
                                      framework, control, state, scale)
                if held_like_hover(root, path, target, actual, reference, scale):
                    problems.append("GTK 3 的按下帧与悬停帧相同，缺少独立的按下反馈")
        except (OSError, ValueError, KeyError, cairo.Error) as exc:
            data["errors"].append(f"{path} 与 {target} 对照失败，{exc}")
            continue
        limit = {"native": args.native_limit, "variant": None}.get(kind, 0)
        failed = bool(problems) or (metrics["changed"] == 0 if kind == "distinct" else
                                    limit is not None and metrics["changed"] > limit)
        data["comparisons"].append(dict(case=str(case_id), framework=framework,
                                        control=control, state=state, kind=kind, actual=str(path),
                                        reference=str(target), diff=str(diff), tolerance=tolerance, failed=failed,
                                        problems=problems, **metrics))
        if failed:
            reason = "，".join(problems) or f"差异 {metrics['changed']} 像素"
            print(f"超限 {path} 对照 {target}，{reason}", file=sys.stderr)


def measure(args, data, home, scene, group, framework, folder, accent, dark, scale, *, applied=False):
    case_id = group / ("applied-" + scene.name if applied else scene.name)
    reference = group / ("contrast" if scene.contrast else "native") / "adw"
    if scene.layer_width:
        reference = group / f"layers-{scene.layer_width}" / reference.relative_to(group)
    dest = reference if framework == "adw" else case_id / framework
    if framework == "adw" and str(dest) in data["probes"]:
        return
    try:
        info = run_probe(home, framework, args.output / dest, scene, accent, dark, scale, folder, applied,
                         args.normal_only)
        data["probes"][str(dest)] = info
        if framework == "kirigami":
            check_kirigami(info, with_card=not (scene.drawing or scene.layer_width))
        expected = scene.expected(framework, folder.name, dark,
                                  fields=args.require_fields or "validationField" in info)
        if framework == "libadwaita":
            expected["overlay"] = core.theme_name("blue", False, scene.style) if applied else folder.name
            native = data["probes"].get(str(reference))
            if native and not scene.drawing and (scene.contrast or scene.style in ("standard", "enhanced")):
                expected["geometry"] = native["geometry"]
            # 保留未改动的原生帧。另采同底色对照，防止只改底色就让所有控件都算作有差异。
            if tint := scene.window_tint():
                reference = group / f"canvas-{tint}" / "adw"
                if str(reference) not in data["probes"]:
                    canvas = run_probe(home, "adw", args.output / reference, scene, accent, dark, scale,
                                       folder, False, args.normal_only, window_tint=tint)
                    if canvas.get("windowTint") != tint or canvas["profileLoaded"] or canvas["highContrast"]:
                        raise ValueError("同底色原生对照加载异常")
                    data["probes"][str(reference)] = canvas
        if scene.drawing and framework in ("libadwaita", "gtk3", "gtk4"):
            image = read_image(args.output / dest / "search-normal.png", scale)
            info["searchInset"] = search_inset(image, scale)
            if scene.drawing != "standard":
                expected["searchInset"] = 13 if scene.drawing == "soft" else 9
        if not expected.items() <= info.items():
            data["errors"].append(f"{dest} 请求与实测不符，预期 {expected}，实测 {info}")
    except (OSError, ValueError, cairo.Error, subprocess.SubprocessError) as exc:
        data["errors"].append(f"{dest} 采集失败，详见 {dest}/probe.log，{exc}")
        return

    if scene.layer_width:
        states = ["normal"]
        if not args.normal_only:
            states.append("changed")
            if framework in ("adw", "libadwaita"):
                states.extend(("reverse", "isolated", "rtl"))
        for state in states:
            filename = ("layers" if state == "normal" else state) + ".png"
            references = {}
            if applied:
                references["preview"] = group / scene.name / framework / filename
            elif framework == "libadwaita":
                kind = "official" if scene.style == "standard" or scene.contrast else "native"
                references[kind] = reference / filename
            elif framework != "adw":
                if scene.contrast and scene.style != "standard":
                    standard = scene.name.removesuffix(scene.style) + "standard"
                    references["contrast"] = group / standard / framework / filename
                else:
                    references["variant"] = case_id / "libadwaita" / filename
            try:
                compare_frame(args, data, dest / filename, dest.parent, framework, "layers", state, scale,
                              references, scene=scene, native=reference / filename, accent=accent)
            except (ValueError, OSError, cairo.Error) as exc:
                data["errors"].append(f"{dest}/{filename} 对照失败，{exc}")
        return

    for control, state in frames(framework, scene.drawing, normal_only=args.normal_only):
        filename = f"{control}-{state}.png"
        references = {}
        if scene.drawing:
            if pair := scene.drawing_reference("adw" if framework == "libadwaita" else framework):
                kind, target = pair
                references[kind] = group / target / framework / filename
        elif framework != "adw":
            kind = scene.libadwaita_reference(control) if framework == "libadwaita" else "native"
            references[kind] = reference / filename
            if framework != "libadwaita" and scene.style in VARIANTS and not scene.contrast:
                references["variant"] = case_id / "libadwaita" / filename
            if applied:
                references["preview"] = group / scene.name / framework / filename
            equivalent = scene.reference(framework)
            if equivalent:
                references["equivalent"] = group / equivalent / framework / filename
        try:
            compare_frame(args, data, dest / filename, dest.parent, framework, control, state, scale, references)
        except (OSError, ValueError, cairo.Error) as exc:
            data["errors"].append(f"{dest}/{filename} 对照失败，{exc}")


def baseline_commit(root):
    report = json.loads((root / "results.json").read_text())
    rows = report.get("comparisons") if isinstance(report, dict) else None
    if not isinstance(rows, list) or not rows or report.get("errors") != [] or any(
            not isinstance(row, dict) or row.get("failed") is not False for row in rows):
        raise ValueError("基线缺少完整对照，或有采集错误、超限记录")
    return report.get("commit")


def new_report(args, previous):
    return dict(commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                dirty=bool(subprocess.check_output(["git", "status", "--porcelain"])), font=FONT,
                uninstalledFrameworks=[key for key, target in REGISTRY.items() if target.uninstalled(core.BUNDLE)],
                tolerance=args.tolerance, nativeLimit=args.native_limit, probes={}, errors=[],
                comparisons=[], deployments=[], normalOnly=args.normal_only, baselineCommit=previous)


def collect(args, home, data, scenes):
    for accent, mode, scale in dict.fromkeys(product(args.accent, args.scheme, args.scale)):
        group = Path(accent) / mode / f"{scale}x"
        dark = mode == "dark"
        for scene in scenes:
            print(f"采集 {group / scene.name}", flush=True)
            folder = core.prepare_theme(core.BUNDLE, home / "preview", accent, dark, scene.style)
            write_preview_selection(home / "preview", scene.style)
            settings(home, accent, dark, folder.name, scene.contrast)
            with inject(scene, folder, home / "preview"):
                frameworks = list(dict.fromkeys(("libadwaita", *args.framework)))
                if not scene.drawing:
                    frameworks.insert(0, "adw")
                for framework in frameworks:
                    measure(args, data, home, scene, group, framework, folder, accent, dark, scale)
            if args.apply and not (scene.fault or scene.drawing):
                with deployment(home, scene, accent, dark) as deployed:
                    for framework in frameworks:
                        if framework != "adw":
                            measure(args, data, home, scene, group, framework, deployed, accent, dark, scale,
                                    applied=True)
                data["deployments"].append(str(group / scene.name))


def check(args):
    home = Path.home()
    previous = baseline_commit(args.baseline) if args.baseline else None
    prepare(home, args.output, args.framework)
    data = new_report(args, previous)
    if {"examples", "examples-contrast"}.intersection(args.case):
        paper = args.output / "paper.tbtheme"
        shutil.copyfile(core.ROOT / "examples/paper.tbtheme", paper)
        core.import_theme(paper)
    if "drawings" in args.case:
        data["drawings"] = prepare_drawings(args.output)
    collect(args, home, data, tuple(scenarios(args.case)))
    (args.output / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    write_report(args.output, data)
    failed = sum(row["failed"] for row in data["comparisons"])
    for error in data["errors"]:
        print(error, file=sys.stderr)
    limited = sum("limitation" in row for row in data["comparisons"])
    if limited:
        print(f"另有 {limited} 组按下反馈受框架限制，见报告中的差异图。")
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
    parser.add_argument("--framework", nargs="+", choices=REGISTRY, default=available_frameworks(core.BUNDLE),
                        help="默认跳过未安装的可选框架，始终采集 libadwaita 参考")
    parser.add_argument("--normal-only", action="store_true", help="只采集常态，用于多种强调色的快速检查")
    parser.add_argument("--apply", action="store_true", help="另用隔离配置应用、采集并恢复正常主题")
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
