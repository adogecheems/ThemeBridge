# SPDX-License-Identifier: GPL-3.0-or-later
"""隔离复测五款普通应用的桌面文件、终端与文件关联。"""
import argparse
from pathlib import Path
import subprocess

import cairo

from .plan import plan, sources
from .routes import DEFAULT_APPS, ROUTES
from .sandbox import execute
from ..contract import ROOT, build_id, write


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path)
    group.add_argument("--audit", type=Path)
    parser.add_argument("--profile", choices=("clean", "existing"))
    parser.add_argument("--require-activation", action="store_true", help="联合验收强制检查会话管理器状态")
    parser.add_argument("--apps", choices=ROUTES, nargs="+")
    parser.add_argument("--mediawriter-root", type=Path, help="可信 Fedora Media Writer 解包目录，含 usr")
    parser.add_argument("--entries", choices=("menu", "terminal", "file"), nargs="+")
    args = parser.parse_args()
    if args.audit and (args.profile or args.apps or args.entries or args.mediawriter_root):
        parser.error("离线复核沿用原计划")
    dest = (args.output or args.audit).resolve()
    try:
        if args.output:
            bundle = ROOT / "build/bundle"
            if not dest.is_relative_to(ROOT / "build") or dest.is_relative_to(bundle):
                raise ValueError("证据应保存在当前工作树 build 下的新目录")
            profile = args.profile or "clean"
            apps = args.apps or (["mediawriter"] if args.mediawriter_root else list(DEFAULT_APPS))
            if ("mediawriter" in apps) != bool(args.mediawriter_root):
                raise ValueError("第三方 Quick 采集须单独提供 --mediawriter-root")
            rows = plan(profile, apps, args.entries)
            request = dict(version=1, profile=profile, apps=apps, entries=args.entries,
                           plan=rows, build=build_id(bundle), root=str(ROOT), sources=sources(apps, mediawriter_root=args.mediawriter_root))
            dest.mkdir(parents=True)
            write(dest / "request.json", request)
            execute(dest, len(rows), mediawriter_root=args.mediawriter_root)
        from . import audit
        records = audit(dest, require_activation=args.require_activation)
        write(dest / "review.json", records)
        for row in records:
            print(row["phase"], row["application"], row["entry"], row["verdict"])
        if any(row["verdict"] not in ("baseline", "effective", "restored") for row in records):
            parser.exit(1, "存在冲突或未证实的窗口\n")
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, subprocess.SubprocessError, cairo.Error) as exc:
        parser.exit(1, f"入口复核未通过，{exc}，见 {dest}\n")


if __name__ == "__main__":
    main()
