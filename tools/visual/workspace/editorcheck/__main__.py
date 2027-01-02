# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离桌面验证真实编辑和拼音提交，默认运行七端双布局。"""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys

import cairo

from ..matrix import identity
from ..replay.session import FRONTENDS, ROOT, private_desktop, write
from ..spec.validate import read_json, require
from .audit import audit


def run(folder, options):
    folder.mkdir(parents=True)
    write(folder/"request.json", options)
    with private_desktop() as (env, prefix), (folder/"session.log").open("wb") as log:
        command = [*prefix, sys.executable, "-m", "tools.visual.workspace.editorcheck.worker", folder]
        with subprocess.Popen(command, env=env, cwd=ROOT, start_new_session=True, stdout=log, stderr=subprocess.STDOUT) as proc:
            try:
                status = proc.wait(timeout=240)
            except subprocess.TimeoutExpired:
                status = -1
            finally:
                if proc.poll() is None:
                    os.killpg(proc.pid, signal.SIGTERM)
                    try:
                        proc.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait()
    if status:
        path = folder/"result.json"
        result = read_json(path) if path.exists() else {}
        result.update(complete=False, error=result.get("error") or f"子进程提前退出或超时 {status}")
        write(path, result)


def plan(framework=None, layout=None, check="both", scale=1):
    return [dict(framework=f, layout=l, check=check, scale=scale, style="soft", accent="blue",
                 scheme="default", high_contrast=False, native=False, large_text=False, animations=False,
                 rtl=False, scenario="editorcheck", page="editor")
            for f in FRONTENDS if not framework or framework == f
            for l in ("modern", "classic") if not layout or layout == l]


def check_plan(cases, filters):
    require(filters["framework"] in (None, *FRONTENDS)
            and filters["layout"] in (None, "modern", "classic")
            and filters["check"] in ("edit", "ime", "both", "rename") and filters["scale"] in (1, 2)
            and cases == plan(**filters), "原计划错误或组别不完整")


def summarize(root, cases, stamp):
    results, runs = {}, set()
    for case in cases:
        name = case["framework"]+"/"+case["layout"]
        folder = root/name
        if not folder.exists():
            results[name] = dict(status="not-run")
            continue
        try:
            record = audit(folder, case, stamp["builds"][case["framework"]])
            require(record["run"] not in runs, name, "重复运行")
            runs.add(record["run"])
            results[name] = dict(status="observed", **record)
        except (OSError, RuntimeError, TypeError, KeyError, IndexError, ValueError, cairo.Error) as exc:
            results[name] = dict(status="error", reason=str(exc))
            print(name, str(exc), flush=True)
    failures = sum(result["status"] == "error" for result in results.values())
    summary = dict(cases=results, observed=len(runs), failed=failures, notRun=len(cases)-failures-len(runs))
    write(root/"summary.json", summary)
    print(f"已复核 {len(runs)}/{len(cases)} 组，采集或复核失败 {failures} 组，见 {root/'summary.json'}")
    return 1 if failures else 2 if summary["notRun"] else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--framework", choices=FRONTENDS)
    parser.add_argument("--layout", choices=("modern", "classic"))
    parser.add_argument("--check", choices=("edit", "ime", "both", "rename"), default="both")
    parser.add_argument("--scale", type=int, default=1, choices=(1, 2))
    parser.add_argument("--limit", type=int, help="本次最多新启动几组")
    parser.add_argument("--min-memory-mib", type=int, default=0, help="可用内存不足时暂停")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--audit", action="store_true", help="按原计划重新读取实测记录和原图")
    mode.add_argument("--resume", action="store_true", help="按原计划续跑未启动的组别")
    args = parser.parse_args()
    root = args.output.resolve()
    try:
        require((ROOT/"build").resolve() in root.parents, "仅允许本树 build 下的证据目录")
        require((args.limit is None or args.limit > 0) and args.min_memory_mib >= 0, "运行限制无效")
        if args.audit or args.resume:
            cases = read_json(root/"plan.json")
            stamp = read_json(root/"build.json")
            check_plan(cases, stamp.pop("filters"))
        else:
            filters = dict(framework=args.framework, layout=args.layout, check=args.check, scale=args.scale)
            cases = plan(**filters)
            stamp = identity(cases)
            root.mkdir(parents=True)
            write(root/"build.json", dict(stamp, filters=filters))
            write(root/"plan.json", cases)
        if not args.audit:
            require(stamp == identity(cases), "构建已改变，请另建目录")
            count = 0
            for case in cases:
                name = case["framework"]+"/"+case["layout"]
                if (root/name).exists():
                    continue
                if args.min_memory_mib:
                    available = next(int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()
                                     if line.startswith("MemAvailable:"))
                    if available < args.min_memory_mib*1024:
                        print("可用内存不足，本轮暂停")
                        break
                print("采集", name, flush=True)
                run(root/name, case)
                count += 1
                if count == args.limit:
                    break
            require(stamp == identity(cases), "采集期间源码或构建发生变化")
        return summarize(root, cases, stamp)
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"未完成，{exc}\n")


if __name__ == "__main__":
    sys.exit(main())
