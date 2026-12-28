# SPDX-License-Identifier: GPL-3.0-or-later
"""核对湖畔普通按钮改色、删除覆盖及无关控件。由 tools/check-visual.sh --buttons 启动。"""
import argparse
from collections import Counter
from contextlib import redirect_stderr
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

from themebridge import core
from themebridge.capabilities import FRAMEWORKS
from themebridge.definition import resolve_theme
from themebridge.engines import available_frameworks
from themebridge.rules import MODES
from . import button_cases, check, impact
from .cases import Case
from .compare import frames, read_image
from .report import write_report

NORMAL = Case("lakeside", "user-lakeside-water")
CONTRAST = Case("lakeside-contrast", NORMAL.style, contrast=True)


def button_colors(image, scale):
    # 重置按钮宽 112，左右两侧各取一块纯色，避开文字、焦点线和圆角。
    pixels = image.get_data().cast("I")
    return sorted({f"#{pixels[y * image.get_width() + x] & 0xffffff:06x}"
                   for left in (92, 156) for x in range(left * scale, (left + 8) * scale)
                   for y in range(32 * scale, 40 * scale)})


def check_stage(root, data, mode, stage, scales, expected, before, frameworks=FRAMEWORKS):
    """以相同输入阶段的实际色值和同一框架的历史帧为准。"""
    errors = data["errors"]
    if errors:
        return
    if before and data["commit"] != before["commit"]:
        errors.append("采集期间提交发生变化")
    coverage = Counter((row["case"], row["framework"], row["kind"], row["control"], row["state"])
                       for row in data["comparisons"])
    changed = set()
    for scheme, scale in product(MODES, scales):
        group = f"teal/{scheme}/{scale}x"
        for scene in ((NORMAL, CONTRAST) if scheme == mode else (NORMAL,)):
            if f"{group}/{scene.name}" not in data["deployments"]:
                errors.append(f"{group}/{scene.name} 缺少隔离应用和恢复")
            for prefix in ("", "applied-"):
                case = f"{group}/{prefix}{scene.name}"
                if stage == "after" and scheme == mode and not scene.contrast:
                    changed.add(case)
                for framework in frameworks:
                    key = f"{case}/{framework}"
                    geometry = data["probes"].get(key, {}).get("geometry")
                    if not geometry or (before and geometry != before["probes"][key]["geometry"]):
                        errors.append(f"{key} 缺少控件尺寸或尺寸变化")
                    required = (["preview"] if prefix else []) + (["baseline"] if before else [])
                    for control, state in frames(framework, False):
                        reference = scene.libadwaita_reference(control) if framework == "libadwaita" else "native"
                        for kind in (reference, *required):
                            if coverage[case, framework, kind, control, state] != 1:
                                errors.append(f"{key}/{control}-{state} {kind} 对照缺失或重复")
                    if scene.contrast:
                        continue
                    colors = button_colors(read_image(root / key / "button-normal.png", scale), scale)
                    data["colors"][key] = colors
                    if colors != [expected[scheme].lower()]:
                        errors.append(f"{key} 普通按钮底色预期 {expected[scheme]}，实测 {colors}")

    if changed and not errors:
        try:
            data["changes"], failures = impact.check_impact(data, changed, frameworks)
            errors.extend(failures)
        except ValueError as exc:
            # 仍保留该阶段的报告，并继续核对删除覆盖后的恢复。
            errors.append(str(exc))
    for row in data["comparisons"]:
        if row["kind"] == "baseline" and row["case"] in changed:
            # 湖畔只改可用文字按钮。禁用态仍须与历史帧逐像素相同。
            if row["control"] != "button":
                continue
            if row["state"] == "disabled" and row["changed"]:
                errors.append(f"禁用按钮发生变化 {row['actual']}")
            else:
                row["failed"] = row["state"] == "normal" and not row["changed"]
        elif row["failed"]:
            errors.append(f"意外差异 {row['actual']} 对照 {row['reference']}")


def capture(home, output, mode, stage, scales, before, frameworks):
    root = output / mode / stage
    root.mkdir(parents=True)
    source = output / "inputs" / mode / stage / "lakeside.tbtheme"
    theme = json.loads(source.read_text())
    expected = button_cases.background(resolve_theme(theme, core.TOKENS))
    core.import_theme(source)
    core.check_engine(core.BUNDLE, NORMAL.style)
    args = argparse.Namespace(output=root, accent=["teal"], scale=scales, framework=frameworks,
                              normal_only=False, apply=True, tolerance=0, native_limit=None,
                              require_fields=True, baseline=root.parent / "before" if before else None)
    data = check.new_report(args, before["commit"] if before else None)
    data.update(stage=stage, field=f"variants.water.controls.button.background.{mode}",
                expected=expected, colors={}, changes=[])
    print(f"改色字段 {data['field']}，阶段 {stage}", flush=True)
    # 采集器会把所有历史差异都列为超限。单个字段的预期变化由 check_impact 复核。
    with (root / "capture.log").open("w") as log, redirect_stderr(log):
        for scheme in MODES:
            args.scheme = [scheme]
            check.collect(args, home, data, (NORMAL, CONTRAST) if scheme == mode else (NORMAL,))
    # 只移出本次临时 HOME 中的输入和缓存。下一阶段用同一主题和变体标识重新导入。
    imported = core.theme_folder() / source.name
    if json.loads(imported.read_text()) != theme:
        raise ValueError("恢复后导入文件与原始输入不一致")
    imported.rename(root / source.name)
    (home / "preview").rename(home / f"preview-{mode}-{stage}")

    (root / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    check_stage(root, data, mode, stage, scales, expected, before, frameworks)
    write_report(root, data)
    return data


def run(output, modes, scales):
    home = Path.home()
    if output.resolve() != output:
        raise ValueError("请使用 build/ 下未使用的新目录，不能经过符号链接")
    frameworks = available_frameworks(core.BUNDLE)
    check.prepare(home, output, frameworks)
    button_cases.generate(output / "inputs")
    summary = {}
    for mode in modes:
        before = None
        for stage in ("before", "after", "restored"):
            data = capture(home, output, mode, stage, scales, before, frameworks)
            name = f"{mode}/{stage}"
            summary[name] = {key: data[key] for key in ("commit", "dirty", "field", "expected", "colors",
                                                        "changes", "errors", "deployments")}
            summary[name]["comparisons"] = len(data["comparisons"])
            (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
            print(f"{name} 共 {len(data['comparisons'])} 组对照，目标变化 {len(data['changes'])} 帧，"
                  f"异常 {len(data['errors'])} 项，见 {output / name / 'index.html'}", flush=True)
            for error in data["errors"]:
                print(error, file=sys.stderr)
            if stage == "before":
                if data["errors"]:
                    return 1
                before = data
    return int(any(item["errors"] for item in summary.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="build/ 下未使用的新目录")
    parser.add_argument("--scheme", nargs="+", choices=MODES, default=MODES, help="指定要修改的模式")
    parser.add_argument("--scale", nargs="+", type=int, choices=[1, 2], default=[1, 2])
    args = parser.parse_args()
    try:
        return run(args.output.absolute(), dict.fromkeys(args.scheme), tuple(dict.fromkeys(args.scale)))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
