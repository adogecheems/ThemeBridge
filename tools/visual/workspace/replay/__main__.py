# SPDX-License-Identifier: GPL-3.0-or-later
"""在私有桌面运行一个场景，或独立复核一轮采集。"""
import argparse
from pathlib import Path
import subprocess
import sys

from ..spec import validate
from .audit import audit
from .session import run_case


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", type=Path, help="复查已有目录，不启动窗口")
    parser.add_argument("--output", type=Path, help="当前工作树 build/ 下的新目录")
    parser.add_argument("--framework", choices=sorted(validate.FRAMEWORKS))
    parser.add_argument("--layout", choices=sorted(validate.LAYOUTS), default="modern")
    plan = validate.load_manifest()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--scenario", choices=list(plan["scenarios"]))
    group.add_argument("--page", choices=sorted(validate.PAGES), help="只验证起始页并取首帧")
    for key, default in (("style", "soft"), ("scheme", "default"), ("accent", "blue"), ("scale", 1)):
        parser.add_argument("--" + key, choices=plan["environment"][key + "s"], type=type(default), default=default)
    for option in ("high-contrast", "large-text", "rtl", "animations", "native"):
        parser.add_argument("--" + option, action="store_true")
    parser.add_argument("--navigation-theme", type=Path, help="只为隔离样例加载导航定义")
    parser.add_argument("--navigation-variant", help="该定义中的导航变体，默认 standard")
    args = vars(parser.parse_args())
    theme = args.pop("navigation_theme")
    variant = args.pop("navigation_variant")
    if variant and not theme:
        parser.error("--navigation-variant 需要 --navigation-theme")
    output, existing = args.pop("output"), args.pop("audit")
    try:
        if theme:
            if existing or args["native"]:
                parser.error("原生参照和离线复查不能指定导航主题")
            from ...navigation_profile import read_theme
            args["navigation"] = dict(theme=read_theme(theme), variant=variant or "standard")
        if existing:
            result = audit(existing)
        else:
            if not output or not args["framework"]:
                parser.error("请指定 --framework 和 --output")
            if args["native"] and args["framework"] != "libadwaita":
                parser.error("--native 仅限官方 libadwaita 参照")
            args["scenario"] = "page" if args["page"] else args["scenario"] or "handoff"
            result = run_case(args, output)
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"回放未通过，{error}\n")
    print(f'起始画面及 {len(result["steps"])-1} 步实窗核查通过，见 {existing or output}')


if __name__ == "__main__":
    sys.exit(main())
