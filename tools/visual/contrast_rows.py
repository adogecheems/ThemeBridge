# SPDX-License-Identifier: GPL-3.0-or-later
"""隔离高对比度选中行，对照同次启动的原生窗口。"""
import argparse
import json
import os
from pathlib import Path

from themebridge import core
from themebridge.preview import write_preview_selection
from .cases import scenarios, check_kirigami
from .check import prepare, settings, run_probe
from .compare import read_image
from .consistency import delta, focus_span

FRAMEWORKS = ("qt5", "qt6", "quick", "kirigami")


def luminance(rgb):
    def channel(byte):
        value = byte / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    return sum(weight * channel((rgb >> shift) & 255)
               for shift, weight in ((16, .2126), (8, .7152), (0, .0722)))


def contrast(a, b):
    dark, light = sorted((luminance(a), luminance(b)))
    return (light + .05) / (dark + .05)


def inspect(folder, scale, dark):
    states = {}
    for state in ("normal", "hover", "pressed", "focus"):
        image = read_image(folder / f"selected-{state}.png", scale)
        pixels = image.get_data().cast("I")
        width = image.get_width()
        # 两字标签和纯色区与原生、两套 Qt 控件共用同一取样框。
        ink = (max if dark else min)(pixels[y * width + x] & 0xffffff
                                    for y in range(27 * scale, 45 * scale)
                                    for x in range(24 * scale, 84 * scale))
        fill = pixels[36 * scale * width + 191 * scale] & 0xffffff
        values = dict(fill=fill, ink=ink, textContrast=round(contrast(ink, fill), 3))
        if state == "normal":
            normal = image
            values["edge"] = [pixels[36 * scale * width + x] & 0xffffff
                              for x in range(10 * scale, 18 * scale)]
        if state == "focus":
            values["focusSpan"] = focus_span(normal, image, scale)
            baseline = normal.get_data().cast("I")
            # 横纵两条中心线与焦点描边的四个交点，独立于外层卡片的静态边框。
            def side(x0, x1, y0, y1):
                return [i for y in range(y0 * scale, y1 * scale) for x in range(x0 * scale, x1 * scale)
                        if delta(pixels[i := y * width + x], baseline[i]) > 12]

            strokes = (side(12, 23, 36, 37), side(233, 244, 36, 37),
                       side(128, 129, 19, 30), side(128, 129, 42, 53))
            values["focusWidth"] = [len(line) / scale ** 2 for line in strokes]
            # 从较近的画布边沿量到第一处变化，双倍截图按逻辑像素复算。
            def edge(line, horizontal):
                size = width if horizontal else image.get_height()
                positions = (i % width if horizontal else i // width for i in line)
                return min((min(x, size - 1 - x) / scale for x in positions), default=None)

            values["focusEdges"] = [edge(line, axis < 2) for axis, line in enumerate(strokes)]
            values["focusContrast"] = [round(max((contrast(pixels[i], fill) for i in line), default=1), 3)
                                       for line in strokes]
        states[state] = values
    return states


def review(readings):
    errors, summary = [], []
    for key, actual in readings.items():
        scheme, scale, case, framework = key.split("/")
        if framework == "adw":
            continue
        high = case.startswith("contrast-")
        reference = "contrast" if high else "native"
        native = readings[f"{scheme}/{scale}/{reference}/adw"]
        if high:
            baseline = f"{scheme}/{scale}/contrast-standard/{framework}"
            if baseline in readings and actual != readings[baseline]:
                errors.append(f"{key} 的高对比度结果受变体影响")
        fills = [row["fill"] for row in actual.values()]
        if len(set(fills[:3])) != 3:
            errors.append(f"{key} 缺少选中行的悬停或按下反馈")
        if high or case == "standard":
            offset = max(delta(state["fill"], native[name]["fill"]) for name, state in actual.items())
            if offset > 1:
                errors.append(f"{key} 选中底色单通道最大偏差 {offset}")
        else:
            offset = None
        text = min(row["textContrast"] for row in actual.values())
        outline = actual["focus"]
        strength = min(outline["focusContrast"])
        if min(outline["focusWidth"]) < 1:
            errors.append(f"{key} 选中行焦点缺边")
        if high and any(a is None or b is None or abs(a - b) > 1 for a, b in
                        zip(outline["focusEdges"], native["focus"]["focusEdges"])):
            errors.append(f"{key} 焦点四边偏离原生轮廓超过 1 个逻辑像素")
        if high and (text < 7 or strength < 3):
            errors.append(f"{key} 文字对比度 {text}，焦点对比度 {strength}")
        edge = None
        if framework == "kirigami":
            quick = readings[f"{scheme}/{scale}/{case}/quick"]
            edge = max(delta(a, b) for a, b in zip(actual["normal"]["edge"], quick["normal"]["edge"]))
            if edge > 1:
                errors.append(f"{key} 与 Quick 的卡片边线和阴影最大偏差 {edge}")
        summary.append(dict(case=key, maxDelta=offset, textContrast=text, focusContrast=strength,
                            cardEdgeDelta=edge))
    return dict(results=summary, errors=errors)


def collect(args):
    home = Path.home()
    root = args.output.resolve()
    prepare(home, root, args.framework)
    os.environ["TB_VISUAL_ROWS"] = "1"
    probes, readings = {}, {}
    frameworks = list(args.framework)
    if "kirigami" in frameworks and "quick" not in frameworks:
        frameworks.insert(0, "quick")
    for scheme in args.scheme:
        dark = scheme == "dark"
        for scale in args.scale:
            group = root / scheme / f"{scale}x"
            for scene in scenarios(args.case):
                print(f"采集 {scheme} {scale}x {scene.name}", flush=True)
                folder = core.prepare_theme(core.BUNDLE, home / "preview", "teal", dark, scene.style)
                write_preview_selection(home / "preview", scene.style)
                settings(home, "teal", dark, folder.name, scene.contrast)
                for framework in ("adw", *frameworks):
                    dest = group / scene.name / framework
                    if framework == "adw":
                        dest = group / ("contrast" if scene.contrast else "native") / framework
                        if dest.exists():
                            continue
                    info = run_probe(home, framework, dest, scene, "teal", dark, scale, folder, False, False)
                    expected = scene.expected(framework, folder.name, dark)
                    for name, value in expected.items():
                        if info.get(name) != value:
                            raise ValueError(f"{dest} 的 {name} 实测 {info.get(name)}，预期 {value}")
                    if framework == "kirigami":
                        check_kirigami(info)
                    key = str(dest.relative_to(root))
                    probes[key] = info
                    readings[key] = inspect(dest, scale, dark)
                    (root / "readings.json").write_text(json.dumps(readings, ensure_ascii=False, indent=2))
                    (root / "probes.json").write_text(json.dumps(probes, ensure_ascii=False, indent=2))

    report = review(readings)
    (root / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"采集 {len(probes)} 窗，复核 {len(report['results'])} 组，差异 {len(report['errors'])} 条")
    if report["errors"]:
        raise SystemExit("\n".join(report["errors"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--framework", choices=FRAMEWORKS, nargs="+", default=FRAMEWORKS)
    parser.add_argument("--scale", choices=(1, 2), type=int, nargs="+", default=(1, 2))
    parser.add_argument("--scheme", choices=("light", "dark"), nargs="+", default=("light", "dark"))
    parser.add_argument("--case", choices=("contrast", "standard", "soft", "enhanced"), nargs="+",
                        default=("contrast", "standard"))
    collect(parser.parse_args())
