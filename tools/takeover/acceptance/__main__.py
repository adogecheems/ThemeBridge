# SPDX-License-Identifier: GPL-3.0-or-later
"""列出同版入口计划，分批采集或从原始证据重新复核。"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from . import GROUPS, MEDIAWRITER, plan
from .review import session_archive
from .run import destination, run
from .summary import ERRORS, audit
from ..contract import write


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true", help="输出全部组及预期，不采集")
    mode.add_argument("--run", type=Path, help="在本树 build 下分批采集")
    mode.add_argument("--session", type=Path, help="只读复核一组已完成的登录记录，结果不计入联合验收")
    mode.add_argument("--audit", type=Path, help="复核全部组，不启动应用或客体")
    parser.add_argument("--groups", nargs="+", choices=(*GROUPS, *MEDIAWRITER), help="按给出顺序逐组采集")
    parser.add_argument("--qtadwaita", type=Path, help="仅反例使用的现有 QtAdwaita 根目录")
    parser.add_argument("--fixture", type=Path, help="仅限本地可信 KVM 夹具")
    parser.add_argument("--mediawriter-root", type=Path, help="加入普通 Quick 第三方实窗，指定含 usr 的只读程序目录")
    args = parser.parse_args()
    if args.mediawriter_root and not (args.plan or args.run):
        parser.error("复核沿用原计划，无需指定 Media Writer 目录")
    if bool(args.groups) != bool(args.run) or not args.run and (args.fixture or args.qtadwaita):
        parser.error("采集时同时提供 --run 和 --groups，复核及列计划不可携带采集参数")
    if args.plan:
        print(json.dumps(plan(mediawriter=bool(args.mediawriter_root)), ensure_ascii=False, indent=2))
        return 0
    if args.session:
        report = session_archive(args.session.resolve())
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report["status"] != "captured" or report["conflicts"]:
            return 1
        return 0 if report["activationReview"] and report["harnessMatch"] else 2
    root = destination(args.run or args.audit)
    if args.run:
        legacy = args.qtadwaita or Path.home() / ".local/share/QtAdwaita"
        fixture = args.fixture.resolve() if args.fixture else None
        writer = args.mediawriter_root.resolve() if args.mediawriter_root else None
        ok = run(root, args.groups, legacy.resolve(), fixture, writer)
        print("本次仅采集指定组。请用 --audit 复核全部组和实际冲突。")
        return 0 if ok else 1
    report = audit(root)
    write(root / "review.json", report)
    for group, result in report["results"].items():
        print(group, result["state"], result.get("reason", ""))
    print("缺少普通应用实窗的框架", "、".join(report["missingFrameworkWindows"]) or "无")
    print(f'接管{report["product"]}，冲突 {len(report["conflicts"])} 项，见 {root / "review.json"}')
    return 1 if report["incomplete"] else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (*ERRORS, subprocess.SubprocessError) as exc:
        sys.exit(f"联合验收未完成，{exc}")
