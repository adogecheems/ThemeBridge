# SPDX-License-Identifier: GPL-3.0-or-later
"""独立采集工作区性能。默认七端、双布局、两批各五次。"""
import argparse
import fcntl
from hashlib import sha256
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from uuid import uuid4

from ..replay.session import ROOT, FRONTENDS, private_desktop, write
from ..spec.validate import read_json
from .plan import plan, request, slots
from .report import accepted, slot_path, summarize, verify


def attempt(root, manifest, slot):
    directory = slot_path(root, slot)
    number = 1
    while (directory / f"try-{number}").exists():
        number += 1
    output = directory / f"try-{number}"
    output.mkdir(parents=True)
    req = request(manifest, slot, uuid4().hex)
    write(output / "request.json", req)
    start = time.time()
    with private_desktop() as (env, prefix), (output / "session.log").open("wb") as log:
        cmd = [*prefix, sys.executable, "-m", "tools.visual.workspace.benchmark.worker", output]
        with subprocess.Popen(cmd, env=env, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                              start_new_session=True) as process:
            try:
                status = process.wait(timeout=120)
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
    if status:
        raise RuntimeError(f"采集失败，见 {output / 'session.log'}")
    path = output / "run.json"
    verify(read_json(path), req)
    write(directory / "accepted.json", dict(attempt=number, sha256=sha256(path.read_bytes()).hexdigest(),
                                            startedUtcSeconds=start, endedUtcSeconds=time.time()))


def run(root, args):
    if args.report or args.resume:
        manifest = read_json(root / "plan.json")
        if not args.report and manifest != plan(manifest["config"]):
            raise ValueError("机器、工具、宿主或引擎已变化，请新建采集目录")
    else:
        config = dict(frameworks=args.framework or list(FRONTENDS), layouts=args.layout or ["modern", "classic"],
                      count=args.actions, style=args.style, scale=args.scale,
                      runs=1 if args.smoke else args.runs, batches=1 if args.smoke else args.batches,
                      smoke=args.smoke, paint=getattr(args, "paint", False))
        if root.exists():
            raise ValueError("输出目录已存在，请另选新目录或用 --resume 续跑")
        manifest = plan(config, prepare=True)
        root.mkdir(parents=True)
        write(root / "plan.json", manifest)
    if not args.report:
        jobs = list(slots(manifest["config"]))
        for index, slot in enumerate(jobs, 1):
            if accepted(root, manifest, slot):
                continue
            print(f"{index}/{len(jobs)} 采集 {slot_path(root, slot).relative_to(root)}", flush=True)
            try:
                attempt(root, manifest, slot)
            except (RuntimeError, subprocess.TimeoutExpired) as error:
                print(error, file=sys.stderr, flush=True)
        if manifest != plan(manifest["config"]):
            raise ValueError("采集期间环境或构建发生变化，需保留现场并另开一轮")
    report = summarize(root, manifest)
    print(f"有效冷暖配对 {report['validPairs']}，缺少 {len(report['missing'])}，见 {root / 'report.json'}")
    for name, case in report["groups"].items():
        if case["over"]:
            print(f"{name} 两批波动超限，需复查 {', '.join(case['over'])}")
    return 0 if report["complete"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, required=True, help="新采集在计时前按需构建 Qt 样例，请指定 build/ 下的新目录")
    parser.add_argument("--framework", choices=FRONTENDS, action="append")
    parser.add_argument("--layout", choices=["modern", "classic"], action="append")
    parser.add_argument("--actions", type=int, choices=[6, 12, 18, 24], default=12)
    parser.add_argument("--style", choices=["standard", "soft", "enhanced"], default="soft")
    parser.add_argument("--scale", type=int, choices=[1, 2], default=1)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--batches", type=int, choices=[1, 2], default=2)
    parser.add_argument("--paint", action="store_true", help="另测预热进程主窗口的应用绘制区间")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true", help="每种组合只采集一次冷暖配对")
    mode.add_argument("--resume", action="store_true", help="按原计划续跑缺失项，只核对宿主构建，不重建")
    mode.add_argument("--report", action="store_true", help="离线复核并生成报告")
    args = parser.parse_args()
    output = args.output.resolve()
    build = (ROOT / "build").resolve()
    if not output.is_relative_to(build) or output == build:
        parser.error("证据需要独立存放在本项目 build/ 下")
    if args.resume or args.report:
        invalid = ("--framework", "--layout", "--actions", "--style", "--scale", "--runs", "--batches", "--paint")
        if any(option.partition("=")[0] in invalid for option in sys.argv[1:]):
            parser.error("续跑或离线报告只接受 --output 和对应模式，沿用原始参数")
    build.mkdir(exist_ok=True)
    try:
        with (build / ".workspace-benchmark.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return run(output, args)
    except (ValueError, RuntimeError, KeyError, OSError, TypeError, subprocess.CalledProcessError) as error:
        print(f"无法完成采集，{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
