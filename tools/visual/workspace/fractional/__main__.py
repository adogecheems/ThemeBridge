# SPDX-License-Identifier: GPL-3.0-or-later
"""七框架双布局的独立 Wayland 分数缩放与混合输入验收。"""
import argparse
from pathlib import Path
import subprocess
import sys

import cairo

from ..matrix import identity, prepare
from ..replay.session import ROOT, FRONTENDS, private_desktop, write
from ..spec import validate
from .review import audit, geometry, require, SCALES


def cases(framework=None, layout=None, scale=None):
    return [dict(framework=f, layout=l, scale=s, style="soft", scheme="default", accent="blue",
                 rtl=False, animations=False, high_contrast=False, large_text=False, native=False)
            for f in FRONTENDS if framework in (None, f)
            for l in ("modern", "classic") if layout in (None, l)
            for s in SCALES if scale in (None, s)]


def name(case):
    return f"{case['framework']}-{case['layout']}-{round(case['scale'] * 100)}"


def collect(folder, case):
    folder.mkdir()
    write(folder / "options.json", case)
    with private_desktop(x11=False) as (env, _):
        home = Path(env["HOME"])
        env.update(GI_TYPELIB_PATH="/usr/lib/mutter-51", LD_LIBRARY_PATH="/usr/lib/mutter-51",
                   GDK_BACKEND="wayland", QT_QPA_PLATFORM="wayland", XDG_SESSION_TYPE="wayland",
                   G_DEBUG="fatal-criticals", LIBGL_ALWAYS_SOFTWARE="1", LP_NUM_THREADS="2", PATH="/usr/bin")
        cmd = ["bwrap", "--unshare-net", "--unshare-pid", "--unshare-uts", "--hostname", "tb-scale",
               "--die-with-parent", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
               "--tmpfs", "/run", "--tmpfs", "/home", "--tmpfs", "/tmp", "--bind", home, home,
               "--ro-bind", ROOT, ROOT, "--bind", folder, folder, "--chdir", ROOT, "dbus-run-session",
               "--config-file", home / "session.conf", "--", sys.executable, "-u", "-m",
               "tools.visual.workspace.fractional.worker", folder]
        with (folder / "run.log").open("x") as log:
            run = subprocess.run(cmd, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=120)
        if run.returncode:
            file = folder / "result.json"
            detail = validate.read_json(file).get("error") if file.is_file() else None
            raise ValueError(detail or f"隔离桌面退出 {run.returncode}")
        write(folder / "exit.json", {"returncode": 0})


def inspect(folder, case, build):
    require(not folder.is_symlink() and validate.read_json(folder / "options.json") == case,
            "场景参数与原计划不符")
    require(validate.read_json(folder / "exit.json") == {"returncode": 0}, "进程退出异常")
    report = audit(folder, case, build)
    return dict(key=name(case), status="captured", output=report["screen"]["scale"],
                buffer=report["steps"][0]["state"]["window"]["scale"],
                focus=[s["state"]["focus"] for s in report["steps"]],
                geometry=geometry(report["steps"][1]))


def execute(args):
    root = (args.output or args.audit).resolve()
    if args.audit:
        require(not any((args.layout, args.framework, args.scale)), "离线复核使用原计划，不能另设筛选")
        plan = validate.read_json(root / "plan.json")
        filters = plan["filters"]
        selection = cases(**filters)
        require(selection and plan["cases"] == selection, "原计划缺少场景或包含未知组合")
        stamp = plan["identity"]
    else:
        require(root.is_relative_to((ROOT / "build").resolve()), "请在当前工作树的 build/ 下指定新目录")
        root.mkdir(parents=True)
        filters = dict(layout=args.layout, framework=args.framework, scale=args.scale)
        selection = cases(**filters)
        stamp = prepare(selection)
        write(root / "plan.json", dict(filters=filters, cases=selection, identity=stamp))
    results = []
    for case in selection:
        folder = root / name(case)
        try:
            if not args.audit:
                collect(folder, case)
            result = inspect(folder, case, stamp["builds"][case["framework"]])
        except (ValueError, TypeError, OSError, KeyError, subprocess.SubprocessError, cairo.Error) as exc:
            result = dict(key=name(case), status="failed", error=str(exc))
        results.append(result)
        print(f"{len(results)}/{len(selection)}", result["key"], result["status"], result.get("error", ""), flush=True)
    if not args.audit:
        require(identity(selection) == stamp, "采集期间构建或源代码发生变化")
        write(root / "summary.json", results)
    else:
        require(results == validate.read_json(root / "summary.json"), "原报告与逐帧复核不符")
    success = sum(row["status"] == "captured" for row in results)
    print(f"通过 {success}/{len(selection)} 组，完整计划 {len(cases())} 组")
    return int(success != len(selection))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("--output", type=Path)
    destination.add_argument("--audit", type=Path)
    parser.add_argument("--framework", choices=FRONTENDS)
    parser.add_argument("--layout", choices=sorted(validate.LAYOUTS))
    parser.add_argument("--scale", choices=SCALES, type=float)
    try:
        return execute(parser.parse_args())
    except (KeyError, TypeError, OSError, ValueError, subprocess.SubprocessError, cairo.Error) as exc:
        print(f"无法核验分数缩放，{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
