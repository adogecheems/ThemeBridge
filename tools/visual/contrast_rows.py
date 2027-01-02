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


def row_ink(pixels, stride, scale, ink, fill):
    """按行底和前景的绿色通道复算字形覆盖面积与边界，坐标为物理像素。"""
    foreground, background = (value >> 8 & 255 for value in (ink, fill))
    if foreground == background:
        return None
    points = []
    area = 0.
    # 复用高对比度选中行原图复核的固定阈值。每帧重新算阈值会把底色
    # 的一个通道舍入差放大为字形变化。深色按相反方向读取覆盖。
    light = background > foreground
    # 取控件正文区，避开卡片左端焦点圆角。反例里深色焦点会落入原采样框。
    for y in range(24 * scale, 48 * scale):
        for x in range(28 * scale, 86 * scale):
            green = pixels[y * stride + x] >> 8 & 255
            fraction = (background - green) / (background - foreground)
            area += fraction
            if (green if light else 255 - green) < 126:
                points.append((x, y))
    if not points:
        return None
    xs, ys = zip(*points)
    return dict(bounds=[min(xs), min(ys), max(xs) + 1, max(ys) + 1],
                pixels=len(points), coverage=round(area, 3))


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
        values["label"] = row_ink(pixels, width, scale, ink, fill)
        # 保留静态细边及其内外合成色，逐个物理像素核对。双倍图同一逻辑边
        # 的两个采样点可有不同的投影强度，不能只读取其中一个或取平均。
        mid = image.get_height() // 2 * width
        axes = ((mid, 1, 15), (mid + width - 1, -1, 15),
                (width // 2, width, 22), (len(pixels) - width // 2, -width, 22))
        if state in ("normal", "focus"):
            values["cardSlices"] = [
                [pixels[start + step * pos] & 0xffffff
                 for pos in range((edge - 1) * scale, (edge + 3) * scale)]
                for start, step, edge in axes
            ]
        if state == "normal":
            normal = image
            values["edge"] = [pixels[36 * scale * width + x] & 0xffffff
                              for x in range(10 * scale, 18 * scale)]
        if state == "focus":
            values["focusSpan"] = focus_span(normal, image, scale)
            baseline = normal.get_data().cast("I")
            # 从左右上下沿中心线扫描物理像素。变化点数不能证明线段连续，
            # 例如静态黑边两侧各加一条黑线，视觉上会连成三像素。
            def side(start, step):
                hits = []
                strength = []
                for offset in range(32 * scale):
                    i = start + offset * step
                    if delta(pixels[i], baseline[i]) > 12:
                        hits.append(offset)
                        strength.append(contrast(pixels[i], fill))
                if not hits:
                    return None, 0, False, False, 1
                continuous = hits[-1] - hits[0] + 1 == len(hits)
                # 变化点连续仍可能与相邻的静态同色边线连成一条更粗的线。
                outside = start + hits[0] * step
                inside = start + hits[-1] * step
                distinct = (hits[0] > 0 and delta(pixels[outside], pixels[outside - step]) > 12
                            and delta(pixels[inside], pixels[inside + step]) > 12)
                return hits[0] / scale, len(hits) / scale, continuous, distinct, round(min(strength), 3)

            lines = [side(start, step) for start, step, _ in axes]
            keys = ("focusEdges", "focusWidth", "focusContinuous", "focusDistinct", "focusContrast")
            for key, result in zip(keys, zip(*lines)):
                values[key] = list(result)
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
        if high:
            for name, row in actual.items():
                body, target = row["label"], native[name]["label"]
                if not body or not target:
                    errors.append(f"{key} {name} 缺少可见的选中行文字")
                elif body["bounds"] != target["bounds"]:
                    errors.append(f"{key} {name} 选中行字形边界 {body['bounds']}，原生 {target['bounds']}")
                elif body["pixels"] != target["pixels"]:
                    errors.append(f"{key} {name} 选中行字形覆盖 {body['pixels']}，原生 {target['pixels']}")
                difference = delta(row["ink"], native[name]["ink"])
                if difference > 1:
                    errors.append(f"{key} {name} 选中行文字原图单通道最大偏差 {difference}")
            for state in ("normal", "focus"):
                for side, line, reference_line in zip("左右上下", actual[state]["cardSlices"],
                                                      native[state]["cardSlices"]):
                    difference = max(delta(a, b) for a, b in zip(line, reference_line, strict=True))
                    if difference > 1:
                        errors.append(f"{key} {state} {side}边原图单通道最大偏差 {difference}")
            for source, ring in ((key, outline), (f"{scheme}/{scale}/contrast/adw", native["focus"])):
                if ring["focusEdges"] != [15, 15, 22, 22]:
                    errors.append(f"{source} 焦点外沿位置错误 {ring['focusEdges']}")
                if ring["focusWidth"] != [2] * 4 or not all(ring["focusContinuous"]):
                    errors.append(f"{source} 焦点四边须连续且各宽 2 个逻辑像素")
                if not all(ring["focusDistinct"]):
                    errors.append(f"{source} 焦点与相邻像素合并，实际轮廓过宽")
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
