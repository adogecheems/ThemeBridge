# SPDX-License-Identifier: GPL-3.0-or-later
"""操作传输与设备管理中心，按预先登记的清单回放七框架双布局。"""
import argparse
from pathlib import Path
import subprocess

from . import matrix
from .replay.session import ROOT, write
from .spec import validate


def parse():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--interactive", action="store_true", help="在当前显示打开一页，以临时用户设置手动操作")
    mode.add_argument("--audit", type=Path, help="复核已有目录中的原图、输入与状态")
    mode.add_argument("--resume", type=Path, help="按原计划续跑缺失或失败的场景，保留原记录")
    mode.add_argument("--plan", action="store_true", help="只列计划，不构建或启动应用")
    parser.add_argument("--output", type=Path, help="工作树 build/ 下的新目录")
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=2, help="并行回放数量")
    filters = parser.add_argument_group("场景和环境")
    manifest = validate.load_manifest()
    filters.add_argument("--framework", choices=matrix.FRONTENDS)
    filters.add_argument("--layout", choices=manifest["layouts"])
    entry = filters.add_mutually_exclusive_group()
    entry.add_argument("--page", choices=manifest["pages"], help="只取指定页面首帧")
    entry.add_argument("--scenario", choices=manifest["scenarios"] | matrix.JOURNEYS)
    filters.add_argument("--settings-variant", choices=("standard", "wide"),
                         help="仅用于设置页，固定导航定义和完整布局的构建摘要")
    filters.add_argument("--import-theme", type=Path, help="在每次隔离启动中导入同一份个人主题")
    filters.add_argument("--import-variant", help="个人主题变体，默认 standard")
    filters.add_argument("--matrix", nargs="?", const="all", choices=matrix.SCOPES,
                         help="全量矩阵或指定子集，筛选后只验收所选范围")
    for key in ("style", "scheme", "accent", "scale"):
        filters.add_argument("--" + key, choices=manifest["environment"][key + "s"],
                             type=int if key == "scale" else str)
    for key in matrix.CONDITIONS:
        filters.add_argument("--" + key.replace("_", "-"), action="store_true", default=None)
    args = parser.parse_args()
    selection = {key: getattr(args, key) for key in ("framework", "layout", "page", "scenario", "matrix",
                 "style", "scheme", "accent", "scale", "settings_variant", *matrix.CONDITIONS) if getattr(args, key) is not None}
    if args.interactive and (not args.framework or not args.layout or args.scenario or
                             args.matrix or args.output or args.sizes):
        parser.error("手动操作需指定一个框架和布局，可选初始页和主题环境")
    if args.matrix and args.page:
        parser.error("矩阵按场景执行，请用 --scenario 筛选")
    if args.import_variant is not None and not args.import_theme:
        parser.error("--import-variant 需要 --import-theme")
    if (args.audit or args.resume) and (selection or args.output or args.import_theme):
        parser.error("离线复核和续跑使用原目录的计划，请勿另传筛选或输出参数")
    if not (args.plan or args.interactive or args.output or args.resume or args.audit):
        parser.error("回放需要新的 --output 目录")
    if args.native and args.style and args.style != "standard":
        parser.error("独立原生参照不接受受管变体")
    return parser, args, selection


def main(args, selection):
    root = args.audit or args.resume or args.output
    if root:
        root = root.resolve()
        if (not root.is_relative_to((ROOT / "build").resolve())
                or root == (ROOT / "build").resolve()):
            raise ValueError("请选择当前工作树 build/ 下的专用子目录")
    if args.audit or args.resume:
        plan = matrix.read_plan(root)
        stamp = validate.read_json(root / "build.json")
        if args.resume and matrix.identity(plan["cases"].values()) != stamp:
            raise ValueError("当前源码或构建已变化，请另开目录复测")
    else:
        if args.import_theme:
            from .replay.catalog import read_source
            selection["catalogSource"] = read_source(args.import_theme, args.import_variant)
        plan = matrix.get_plan(selection)
        if args.plan:
            print(f'计划共 {len(plan["cases"])} 组')
            for key in plan["cases"]:
                print(key)
            if root:
                root.mkdir(parents=True)
                write(root / "plan.json", plan)
            return 0
        stamp = matrix.prepare(plan["cases"].values())
        if args.interactive:
            matrix.interactive(next(iter(plan["cases"].values())))
            return 0
        root.mkdir(parents=True)
        write(root / "plan.json", plan)
        write(root / "build.json", stamp)
    if not args.audit:
        matrix.run_batch(root, plan, stamp, args.jobs)
    from .report import publish
    result = publish(root, plan, stamp)
    print(f'采集通过 {result["passed"]}/{result["total"]} 组，见 {root / "index.html"}')
    return 0 if result["complete"] else 1


if __name__ == "__main__":
    parser, args, selection = parse()
    try:
        raise SystemExit(main(args, selection))
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"工作区未通过，{exc}\n")
