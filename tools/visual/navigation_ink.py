# SPDX-License-Identifier: GPL-3.0-or-later
"""在实窗中分别只改选中导航的图标和文字，逐块复查前景色、原始像素和几何。"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

import cairo

from .navigation_check import LAYOUTS, ink, plan
from .navigation_host import digest
from .navigation_profile import runtime
from .workspace.replay.audit import audit
from .workspace.replay.session import ROOT, FRONTENDS, run_case, write

PARTS = ("icon", "text")
ROWS = (("horizontal", "nav.general", "horizontal", "selected+focus"),
        ("vertical", "stacked.general", "vertical", "selected+focus"),
        ("network", "stacked.network", "vertical", "selected+hover"))


def cases(scale=1, dark=False, high_contrast=False, rtl=False, large_text=False,
          framework=None, layout=None):
    planned = {}
    for key, common in plan(scale, dark, high_contrast, rtl, large_text).items():
        variant, name, group = key.split("/")
        if variant != "standard" or (framework and name != framework) or (layout and layout != group):
            continue
        common.pop("navigationProbe")
        for change in ("original", *PARTS):
            opts = deepcopy(common)
            if change != "original":
                nav = opts["navigation"]["theme"]["defaults"]["controls"]["navigation"]
                nav["states"] = {"selected": {change: "#ffd282" if dark else "#8a1543"}}
            planned[f"{name}/{group}/{change}"] = opts
    return planned


def read(folder, options, identity):
    report = audit(folder)
    if report["options"] != options:
        raise ValueError("实测参数与计划不一致")
    for key, value in report["build"].items():
        if key != "navigation" and identity.setdefault(key, value) != value:
            raise ValueError(f"实测构建发生变化 {key}")
    if set(report["build"]) != set(identity) | {"navigation"}:
        raise ValueError("构建身份不完整")
    steps = {item["step"]: item for item in report["steps"]}
    paint = json.loads(runtime(options)[0])
    result = {}
    for name, key, orientation, state in ROWS:
        step = steps[name]
        row = step["state"]["objects"][key]
        if ("selected" not in row["states"] or not step["state"]["active"]
                or (name == "network" and "hover" not in row["states"])
                or (name != "network" and step["state"]["focus"] != key)):
            raise ValueError(f"{name} 焦点、选区或悬停未命中")
        colors = paint[orientation]["states"][state]
        scale = options["scale"]
        image = cairo.ImageSurface.create_from_png(str(folder / step["screenshot"]))
        if "baseline" not in row or row.get("clip", row["rect"]) != row["rect"]:
            raise ValueError(f"{name} 基线缺失或导航部分被裁切")
        data = result[name] = dict(geometry={k: row[k] for k in ("rect", "icon", "text", "baseline")})
        for part in PARTS:
            pixels = ink(image, row[part], scale, colors, part)
            if not pixels["foregroundPixels"]:
                raise ValueError(f"{name} {part} 没有指定的前景色")
            rect = [value*scale for value in row[part]]
            data[part] = dict(pixels, sha256=digest(image, rect), color=colors.get(part, colors["text"]))
    return result


def compare(baseline, current, change, contrast):
    errors = []
    for name, before in baseline.items():
        after = current[name]
        if before["geometry"] != after["geometry"]:
            errors.append(f"{name} 几何或基线改变")
        for part in PARTS:
            expected = part == change and not contrast
            x, y = before[part], after[part]
            if expected:
                if x["color"] == y["color"] or x["sha256"] == y["sha256"]:
                    errors.append(f"{name} {part} 覆盖未生效")
            elif x != y:
                errors.append(f"{name} {part} 受到无关覆盖影响")
    return errors


def review(root, planned):
    rows, failures, builds = {}, {}, {}
    for key, options in planned.items():
        group, change = key.rsplit("/", 1)
        try:
            data = read(root / key, options, builds.setdefault(options["framework"], {}))
            rows[key] = data
            if change != "original":
                errors = compare(rows[group + "/original"], data, change, options["high_contrast"])
                if errors:
                    failures[key] = errors
        except (KeyError, ValueError, OSError, TypeError, RuntimeError, cairo.Error) as error:
            failures[key] = [str(error)]
    return dict(planned=len(planned), measured=len(rows), passed=len(planned)-len(failures),
                failures=failures, measurements=rows, builds=builds)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scale", type=int, choices=(1, 2), default=1)
    parser.add_argument("--framework", choices=FRONTENDS)
    parser.add_argument("--layout", choices=LAYOUTS)
    for flag in ("audit", "dark", "rtl", "large-text", "high-contrast"):
        parser.add_argument("--" + flag, action="store_true")
    args = vars(parser.parse_args())
    root = args.pop("output").resolve()
    if (ROOT / "build").resolve() not in root.parents:
        parser.error("请在工作树 build/ 下指定新目录")
    if args.pop("audit"):
        record = json.loads((root / "plan.json").read_text())
        planned = cases(**record["conditions"])
        if planned != record["cases"]:
            parser.error("计划不完整或候选主题已改变")
    else:
        planned = cases(**args)
        root.mkdir(parents=True)
        write(root / "plan.json", dict(conditions=args, cases=planned))
        for key, options in planned.items():
            try:
                run_case(options, root / key)
                print(key, "已执行", flush=True)
            except (ValueError, OSError, RuntimeError) as error:
                print(key, str(error), file=sys.stderr, flush=True)
    result = review(root, planned)
    write(root / "ink.json", result)
    print(f"图文颜色对照 {result['passed']}/{result['planned']}")
    return int(bool(result["failures"]))


if __name__ == "__main__":
    sys.exit(main())
