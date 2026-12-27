# SPDX-License-Identifier: GPL-3.0-or-later
"""用三栏阅读清单检查平坦栏、嵌套面板、分隔线和导航选择。"""
import argparse
from functools import lru_cache
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

import cairo

from themebridge import core
from . import check
from .cases import Case, VARIANTS
from .compare import difference
from .layer_layout import measure, verify
from .layer_report import write_report

FRAMEWORKS = ("libadwaita", *core.FRAMEWORKS)
SHARED = ("layers", "changed")
ADW = (*SHARED, "reverse", "isolated", "rtl")


@lru_cache(maxsize=12)
def read(path, width, scale):
    image = cairo.ImageSurface.create_from_png(str(path))
    if (image.get_width(), image.get_height()) != (width * scale, 320 * scale):
        raise ValueError(f"{path.name} 尺寸不符")
    if image.get_format() != cairo.FORMAT_RGB24:
        offset = 3 if sys.byteorder == "little" else 0
        alpha = image.get_data()[offset::4].tobytes()
        if image.get_format() != cairo.FORMAT_ARGB32 or alpha.count(255) != len(alpha):
            raise ValueError(f"{path.name} 含透明像素")
    return image


@lru_cache(maxsize=32)
def measurements(path, width, scale, state, contrast, accent):
    return measure(read(path, width, scale), width, scale, state, contrast=contrast, accent=accent)


def compare(root, data, group, scene, fw, state, params):
    width, scale, applied = params["width"], params["scale"], params["applied"]
    style, contrast = scene.style, scene.contrast
    filename = state + ".png"
    preview = group / style / fw / filename
    path = group / ("applied-" + style) / fw / filename if applied else preview
    native = group / "adw" / filename
    if applied:
        kind, target = "preview", preview
    elif fw == "libadwaita":
        kind, target = ("official" if style == "standard" or contrast else "native"), native
    elif contrast and style != "standard":
        kind, target = "contrast", group / "standard" / fw / filename
    else:
        kind, target = "variant", group / style / "libadwaita" / filename

    actual, ref = (read(root / p, width, scale) for p in (path, target))
    diff = path.with_name(state + "-diff.png")
    exact = kind in ("official", "preview", "contrast")
    stats = difference(actual, ref, root / diff, 0 if exact else 1)
    accent = int(core.ACCENTS[params["accent"]]["fill"][1:], 16)

    def layout(file):
        return measurements(root / file, width, scale, state, contrast, accent)

    fills, boxes, issues = layout(path)
    errors = list(issues)
    if exact and stats["changed"]:
        errors.append(f"应逐像素一致，实测差异 {stats['changed']} 像素")
    if not contrast:
        official = layout(native)[0]
        reference = layout(target)[:2] if kind == "variant" else None
        errors.extend(verify(fills, boxes, official, reference, style, state, accent))
    if state == "changed":
        original = read(root / path.with_name("layers.png"), width, scale)
        # 正文与标签也必须切换，不能仅移动导航选区。
        def region(frame, top, bottom):
            line = frame.get_stride()
            return [frame.get_data()[y * line + 320 * scale * 4:(y + 1) * line].tobytes()
                    for y in range(top * scale, bottom * scale)]

        for name, top, bottom in (("标签", 46, 84), ("正文", 130, 210)):
            if region(actual, top, bottom) == region(original, top, bottom):
                errors.append(f"{name}没有响应切换")
    if errors:
        print(f"{path}  " + "，".join(errors), file=sys.stderr, flush=True)
    data["comparisons"].append(dict(**params, style=style, contrast=contrast, framework=fw,
                                    state=state, kind=kind, actual=str(path), reference=str(target),
                                    diff=str(diff), failed=bool(errors), problems=errors, geometry=boxes,
                                    colors={k: f"#{v:06x}" for k, v in fills.items()}, **stats))


def run(args, data):
    home = Path.home()
    frameworks = tuple(dict.fromkeys(("libadwaita", *args.framework)))
    check.prepare_output(home, args.output)
    if any(fw in frameworks for fw in ("qt5", "qt6", "quick")):
        check.compile_probes(home)

    def capture(folder, fw, applied):
        key = ("applied-" if applied else "") + style
        dest = group / "adw" if fw == "adw" else group / key / fw
        try:
            info = check.run_probe(home, fw, args.output / dest, scene, accent, dark, scale,
                                   folder, applied, True, layer_width=width)
            data["probes"][str(dest)] = info
            expected = scene.expected(fw, folder.name, dark)
            if not expected.items() <= info.items():
                raise ValueError(f"加载结果不符，预期 {expected}，实测 {info}")
            if fw != "adw":
                params = dict(accent=accent, mode=mode, scale=scale, width=width, applied=applied)
                for state in ADW if fw == "libadwaita" else SHARED:
                    compare(args.output, data, group, scene, fw, state, params)
        except (OSError, ValueError, cairo.Error, subprocess.SubprocessError) as exc:
            message = f"{dest} 检查失败，详见 {dest}/probe.log，{exc}"
            data["errors"].append(message)
            print(message, file=sys.stderr, flush=True)

    for accent, mode, scale, contrast, width in product(
            args.accent, args.scheme, args.scale, [False, True] if args.contrast else [False], args.width):
        dark = mode == "dark"
        group = Path(accent) / mode / f"{scale}x" / ("contrast" if contrast else "normal") / str(width)
        for style in VARIANTS:
            scene = Case(style, style, contrast)
            print(f"分栏对照 {group / style}", flush=True)
            folder = core.prepare_theme(core.BUNDLE, home / "preview", accent, dark, style)
            check.settings(home, accent, dark, folder.name, contrast)
            if style == "standard":
                capture(folder, "adw", False)
            for fw in frameworks:
                capture(folder, fw, False)
            if args.apply:
                with check.deployment(home, scene, accent, dark) as deployed:
                    for fw in frameworks:
                        capture(deployed, fw, True)
                data["deployments"].append(str(group / style))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--accent", nargs="+", choices=core.ACCENTS, default=["pink"])
    parser.add_argument("--scheme", nargs="+", choices=("light", "dark"), default=["light", "dark"])
    parser.add_argument("--scale", nargs="+", type=int, choices=(1, 2), default=[1, 2])
    parser.add_argument("--width", nargs="+", type=int, choices=(760, 620), default=[760, 620])
    parser.add_argument("--framework", nargs="+", choices=FRAMEWORKS, default=FRAMEWORKS)
    parser.add_argument("--contrast", action="store_true", help="追加系统高对比度")
    parser.add_argument("--apply", action="store_true", help="追加隔离应用、逐像素核对与恢复")
    args = parser.parse_args()
    args.output = args.output.resolve()
    data = dict(commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                dirty=bool(subprocess.check_output(["git", "status", "--porcelain"])),
                probes={}, comparisons=[], errors=[], deployments=[])
    run(args, data)
    (args.output / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    write_report(args.output, data)
    failed = sum(row["failed"] for row in data["comparisons"])
    print(f"{len(data['comparisons'])} 组对照，{failed} 组超限，{len(data['errors'])} 条错误。"
          f"报告见 {args.output / 'index.html'}")
    return int(bool(failed or data["errors"]))


if __name__ == "__main__":
    sys.exit(main())
