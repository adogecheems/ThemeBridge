# SPDX-License-Identifier: GPL-3.0-or-later
"""先列计划，再逐批补采实窗状态。覆盖不足和采集失败分别返回不同状态码。"""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import signal
import subprocess
import sys

from ..matrix import identity
from ..replay.session import ROOT, private_desktop, write
from ..spec.validate import load_manifest, read_json, require
from . import plan, report


def run_batch(folder, request):
    folder.mkdir(parents=True)
    write(folder/"request.json", request)
    with private_desktop() as (env, prefix), (folder/"session.log").open("wb") as log:
        command = [*prefix, sys.executable, "-m", "tools.visual.workspace.exercise.worker", folder]
        with subprocess.Popen(command, env=env, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                              start_new_session=True) as process:
            try:
                status = process.wait(timeout=120+30*len(request["batch"]["targets"]))
            except subprocess.TimeoutExpired:
                status = -1
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
    if status or not (folder/"result.json").exists():
        path = folder/"result.json"
        data = read_json(path) if path.exists() else {}
        data.update(complete=False, error=data.get("error") or f"子进程超时或提前退出 {status}")
        write(path, data)
        return False
    return True


def load_plan(root):
    path = root/"plan.json"
    digest = sha256(path.read_bytes()).hexdigest()
    require(digest == (root/"plan.sha256").read_text().strip(), "计划已变更")
    spec = read_json(path)
    plan.check(spec)
    return spec, digest


def retry_plan(source, errors_only=False, size=None):
    """从旧原图和输入重新计算缺项，旧记录和旧汇总全部只读。"""
    spec, digest = load_plan(source)
    stamp = read_json(source/"build.json")
    rows, summary = report.collect(source, spec, stamp)
    targets = []
    for row in rows:
        flags = [name for name in row["missing"] if not errors_only or row["results"][name]["status"] == "error"]
        if flags:
            targets.append(dict(framework=row["framework"], layout=row["layout"], page=row["page"],
                                object=row["object"], states=flags))
    require(targets, "没有符合条件的待重测项")
    size = spec["batchSize"] if size is None else size
    origin = dict(planSha256=digest, buildSha256=sha256((source/"build.json").read_bytes()).hexdigest(),
                  commit=stamp["commit"], audited=summary["audited"], errorsOnly=errors_only)
    return dict(spec, retryOf=origin, batchSize=size, batches=plan.batches(targets, size))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    create = commands.add_parser("plan", help="生成补测计划，不打开窗口")
    run = commands.add_parser("run", help="按计划串行采集尚未执行的批次")
    audit = commands.add_parser("audit", help="离线重算覆盖，核对原图和真实输入")
    retry = commands.add_parser("retry", help="只读复核旧记录，按缺项创建独立重测计划")
    retry.add_argument("source", type=Path, help="旧计划和原始批次所在目录")
    retry.add_argument("--errors-only", action="store_true", help="只重测采集或复核错误")
    retry.add_argument("--batch-size", type=int, dest="size", help="重新分批，默认沿用原批大小")
    for command in (create, retry, run, audit):
        command.add_argument("output", type=Path, help="本工作树 build 下的目录")
    m = load_manifest()
    create.add_argument("--framework", choices=m["frameworks"])
    create.add_argument("--layout", choices=m["layouts"])
    create.add_argument("--page", choices=[*m["pages"], "layout"])
    create.add_argument("--object", dest="objects", action="append", default=[], help="对象名或通配符，可重复")
    create.add_argument("--state", dest="states", action="append", default=[],
                        choices=sorted(set().union(*m["profiles"].values())))
    create.add_argument("--missing", type=Path, help="仅规划覆盖表中列明的缺项")
    create.add_argument("--batch-size", dest="size", type=int, default=8)
    for name, default in (("style", "soft"), ("scheme", "default"), ("accent", "blue"), ("scale", 1)):
        create.add_argument("--"+name, type=type(default), default=default, choices=m["environment"][name+"s"])
    create.add_argument("--animations", action="store_true")
    create.add_argument("--rtl", action="store_true")
    run.add_argument("--limit", type=int, help="本次最多执行多少新批次")
    run.add_argument("--min-memory-mib", type=int, default=0, help="下一批前可用内存低于此值就暂停")
    args = vars(parser.parse_args())
    root, action = args.pop("output").resolve(), args.pop("action")
    try:
        require((ROOT/"build").resolve() in root.parents, "请选择 build 内的独立目录")
        path = root/"plan.json"
        if action in ("plan", "retry"):
            if action == "retry":
                source = args["source"].resolve()
                require(source != root and source not in root.parents, "重测目录须独立于旧采集")
                spec = retry_plan(source, args["errors_only"], args["size"])
            else:
                spec = plan.make(**args)
            plan.check(spec)
            root.mkdir(parents=True)
            write(path, spec)
            (root/"plan.sha256").write_text(sha256(path.read_bytes()).hexdigest()+"\n")
        spec, _ = load_plan(root)
        stamp_path = root/"build.json"
        stamp = read_json(stamp_path) if stamp_path.exists() else None
        if action == "run":
            limit = args["limit"]
            require(limit is None or limit > 0, "批次数须为正数")
            require(args["min_memory_mib"] >= 0, "内存门槛无效")
            current = identity(spec["batches"])
            if stamp is None:
                require(not (root/"batches").exists(), "缺少上次的构建身份，不能续跑")
                write(stamp_path, current)
                stamp = current
            require(stamp == current, "续跑时构建或源码已改变，请使用新计划")
            for i, batch in enumerate(spec["batches"]):
                folder = root/f"batches/{i:04d}"
                if folder.exists():
                    continue
                if args["min_memory_mib"]:
                    free = next(int(line.split()[1]) for line in Path("/proc/meminfo").read_text().splitlines()
                                if line.startswith("MemAvailable:"))
                    if free < args["min_memory_mib"]*1024:
                        print("可用内存不足，下一批暂缓")
                        break
                print(f'第 {i+1}/{len(spec["batches"])} 批', batch["framework"], batch["layout"], batch["page"],
                      flush=True)
                if not run_batch(folder, report.batch_request(batch, spec, stamp)):
                    print("采集失败，已保留现场", folder, flush=True)
                if limit is not None:
                    limit -= 1
                    if not limit:
                        break
            require(identity(spec["batches"]) == stamp, "采集期间源码或构建已变更")
        summary = report.summarize(root, spec, stamp)
        print(f'{summary["audited"]}/{summary["batches"]} 批已复核，{summary["objects"]} 个对象，'
              f'{summary["counts"].get("observed", 0)}/{summary["states"]} 个适用状态已观察，见 {root/"index.html"}')
        if action not in ("plan", "retry"):
            if summary["errors"]:
                return 1
            if summary["counts"].get("observed", 0) < summary["states"]:
                return 2
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"未完成，{error}\n")


if __name__ == "__main__":
    sys.exit(main())
