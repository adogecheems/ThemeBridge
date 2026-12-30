# SPDX-License-Identifier: GPL-3.0-or-later
"""在本地一次性虚拟机中复验 GNOME 登录和真实入口。请只使用已核对来源的专用客体。"""
import argparse
from pathlib import Path
import subprocess

from .host import ROOT, execute, verify
from .protocol import MODES

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--fixture", type=Path, help="本地可信的 QEMU 目录和不含项目源码的 initram 模板")
parser.add_argument("--mode", choices=MODES, default="smoke")
group = parser.add_mutually_exclusive_group(required=True)
group.add_argument("--output", type=Path)
group.add_argument("--audit", type=Path)
args = parser.parse_args()
dest = (args.output or args.audit).resolve()
if not dest.is_relative_to((ROOT / "build").resolve()) or dest == (ROOT / "build").resolve():
    parser.error("请使用当前项目 build/ 中的独立目录")
if bool(args.output) != bool(args.fixture):
    parser.error("实测时同时指定 --fixture 和 --output，单独传 --audit 可离线复核")
try:
    if args.output:
        dest.mkdir(parents=True)
        execute(args.fixture.resolve(), dest, args.mode)
    result = verify(dest)
    print(f'{len(result["records"])} 次完整桌面会话，{len(result["images"])} 张菜单与窗口原图，'
          f'{len(result["conflicts"])} 项入口冲突，详见 {dest / "results.json"}')
    if result["conflicts"]:
        raise SystemExit(2)
except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as error:
    parser.exit(1, f"登录复验未通过，{error}\n")
