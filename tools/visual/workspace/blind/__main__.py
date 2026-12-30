# SPDX-License-Identifier: GPL-3.0-or-later
"""在离线目录准备匿名样本，核实来源，或在两轮评审后对照线索。"""
import argparse
from pathlib import Path
import sys

import cairo

from ..replay.session import write
from ..spec.validate import read_json
from .judge import compare
from .samples import DEFAULT, LATEST, PLANS, prepare, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser("prepare", help="从真实回放生成一轮匿名材料")
    create.add_argument("cases", type=Path, help="矩阵的 cases 目录")
    create.add_argument("output", type=Path, help="新目录，只让评审者查看其中的 public")
    create.add_argument("--scenario", choices=PLANS, default="handoff")
    create.add_argument("--condition", default=DEFAULT)
    selection = create.add_mutually_exclusive_group()
    selection.add_argument("--run", type=int, default=1, help="各组使用同一指定运行编号，默认 1")
    selection.add_argument("--latest", action="store_const", const=LATEST, dest="run",
                           help="逐组只取最后一次，任一组失败都中止")
    create.add_argument("--previous", type=Path, help="复测时指定初测目录")
    check = commands.add_parser("verify", help="复核样本、原图与匿名目录")
    check.add_argument("output", type=Path)
    check.add_argument("--cases", type=Path, help="使用对应版本规范重新检查原始回放")
    judge = commands.add_parser("compare", help="核对双人两轮，结果写入新的私有目录")
    judge.add_argument("first", type=Path)
    judge.add_argument("second", type=Path)
    judge.add_argument("output", type=Path)
    judge.add_argument("records", type=Path, nargs=4)
    args = parser.parse_args()
    try:
        if args.action == "compare":
            report = compare(verify(args.first), verify(args.second), [read_json(p) for p in args.records])
            args.output.mkdir(mode=0o700, parents=True)
            write(args.output/"report.json", report)
            print(report["status"], args.output/"report.json")
            return 2 if report["repeated"] else 0
        if args.action == "prepare":
            batch = prepare(args.cases, args.output, args.scenario, args.condition, args.run, args.previous)
        else:
            batch = verify(args.output, args.cases)
    except (OSError, ValueError, KeyError, IndexError, RuntimeError, TypeError, AttributeError, cairo.Error) as error:
        parser.exit(1, f"待验证，{error}\n")
    total = sum(len(s["frames"]) for s in batch["samples"])
    print(f"两布局共 14 份，{total} 张匿名图。人工判断待验证。只分发 {args.output/'public'}")
    if batch["findings"]["sizeDifferences"]:
        print("实窗尺寸不一致，详见私有答案表。本轮不能判为通过。")


if __name__ == "__main__":
    sys.exit(main())
