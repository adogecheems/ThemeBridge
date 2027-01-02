# SPDX-License-Identifier: GPL-3.0-or-later
"""交替运行两版工作区。指定同一基线与两棵可信项目树可续跑或独立复测超限组合。"""
import argparse
from contextlib import ExitStack
import fcntl
from hashlib import sha256
from pathlib import Path
import sys

from ..workspace.benchmark.plan import check, digest
from ..workspace.benchmark.report import slot_path
from ..workspace.replay.session import ROOT, fingerprint, write
from ..workspace.spec.validate import read_json
from .project import invoke
from .review import Evidence


def validate(old, new, smoke):
    config = old["config"]
    check(config)
    if not smoke and (config.get("smoke") or config["batches"] != 2 or config["runs"] < 5):
        raise ValueError("正式对照要求旧版两批各至少五次，单次试跑仅可用于 --smoke")
    for key in ("schema", "config", "machine"):
        if old[key] != new[key]:
            raise ValueError(f"两版的 {key} 不一致")
    for key in ("benchmark", "measure", "replay", "x11"):
        if old["protocol"][key] != new["protocol"][key]:
            raise ValueError(f"两版采集方法不同 {key}")
    if {"gtk4", "libadwaita"}.intersection(config["frameworks"]):
        for version in (old, new):
            if version["protocol"].get("gtk4Delivery") not in ("css", "module"):
                raise ValueError("计时计划缺少可核实的 GTK 4 入口声明")
    for key in config["frameworks"]:
        a, b = old["builds"][key], new["builds"][key]
        if any(a.get(k) != b.get(k) for k in ("spec", "frontend", "executable")):
            raise ValueError(f"{key} 两版须使用同一数据、样例源码和宿主")
        if not smoke and a["bundle"] == b["bundle"]:
            raise ValueError(f"{key} 两版使用了相同的引擎构建")


def snapshot(trees, baseline):
    result = {}
    for side, tree in trees.items():
        manifest = invoke(tree, baseline["config"])
        result[side] = dict(manifest=manifest, engines=fingerprint(tree / "engines"),
                            builtins=fingerprint(tree / "builtins"),
                            tokens=sha256((tree / "tokens.json").read_bytes()).hexdigest())
    return result


def schedule(plan, label, targets):
    config = plan["projects"]["old"]["manifest"]["config"]
    for i in range(1, (1 if plan["smoke"] else config["runs"]) + 1):
        for key in config["frameworks"]:
            for layout in config["layouts"]:
                if targets is None or f"{key}-{layout}" in targets:
                    for side in ("old", "new"):
                        yield side, (key, layout, label, i)


def batch(directory, plan, evidence, trees, targets=None):
    label = "C" if targets is None else "D"
    jobs = list(schedule(plan, label, targets))
    report = directory / "report.json"
    if (directory / "changed.json").exists():
        raise ValueError("前后指纹已变化，请保留现场并另建新目录")
    frozen = report.exists()
    markers = [slot_path(directory / side, slot) / "accepted.json" for side, slot in jobs]
    present = set(directory.glob("*/*/*/accepted.json"))
    if present != set(markers[:len(present)]):
        raise ValueError(f"{directory} 的退出记录不连续或多出计划外记录")
    if not frozen and not trees:
        raise ValueError(f"{directory} 尚未完成前后指纹核对，请先续跑")
    for i, (side, slot) in enumerate(jobs, 1):
        manifest = plan["projects"][side]["manifest"]
        root = directory / side
        if not frozen and i > len(present):
            print(f"{i}/{len(jobs)} 采集 {slot_path(root, slot).relative_to(directory)}", flush=True)
            invoke(trees[side], manifest["config"], [str(root), manifest, slot])
        evidence.add(root, manifest, slot, side)
    data = evidence.report(plan)
    if frozen:
        data["postProjects"] = digest(plan["projects"])
        if read_json(report) != data:
            raise ValueError(f"采集记录与封存报告不符 {report}")
    else:
        after = snapshot(trees, plan["projects"]["old"]["manifest"])
        if after != plan["projects"]:
            write(directory / "changed.json", after)
            raise ValueError("采集期间项目、宿主或机器发生变化，保留证据后另建新目录")
        data["postProjects"] = digest(after)
        write(report, data)
    return data


def run(output, baseline, trees, mode):
    plan_file = output / "plan.json"
    previous = mode in ("resume", "repeat", "report")
    if not previous and output.exists():
        raise ValueError("输出目录已存在，请另建新目录或续跑")
    source = read_json(baseline / "plan.json")
    evidence = Evidence()
    seal = evidence.baseline(baseline, source)
    projects = snapshot(trees, source) if trees else None
    if projects and projects["old"]["manifest"] != source:
        raise ValueError("旧项目的机器、样例、引擎或方法与原始基线不符")
    if previous:
        plan = read_json(plan_file)
        if plan["baseline"] != seal or plan["projects"]["old"]["manifest"] != source:
            raise ValueError("旧版基线已变化")
        if projects and projects != plan["projects"]:
            raise ValueError("机器、源码或构建已变化，请另建新目录")
    else:
        plan = dict(schema=1, baseline=seal, projects=projects, smoke=mode == "smoke")
    validate(source, plan["projects"]["new"]["manifest"], plan["smoke"])
    if not previous:
        output.mkdir(parents=True)
        write(plan_file, plan)
    comparison, repeat = output / "comparison", output / "repeat"
    if (mode == "repeat" or repeat.exists()) and not (comparison / "report.json").is_file():
        raise ValueError("须先完成初测再独立复测")
    data = batch(comparison, plan, evidence, trees)
    directory = comparison
    if mode == "repeat" or repeat.exists():
        if not data["needsRepeat"]:
            raise ValueError("没有需独立复测的组合")
        if mode == "repeat":
            repeat.mkdir()
        directory = repeat
        data = batch(repeat, plan, evidence, trees, data["needsRepeat"])
    print(f"本次量法内 {data['scopeStatus']}，全部指标 {data['status']}，"
          f"待独立复测 {len(data['needsRepeat'])} 组，见 {directory / 'report.json'}")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--old", type=Path)
    parser.add_argument("--new", type=Path)
    group = parser.add_mutually_exclusive_group()
    for name in ("smoke", "report", "repeat", "resume"):
        group.add_argument("--" + name, dest="mode", action="store_const", const=name)
    args = parser.parse_args()
    output, baseline = args.output.resolve(), args.baseline.resolve()
    if (ROOT / "build").resolve() not in output.parents or output.is_relative_to(baseline):
        parser.error("请在本项目 build/ 下另选目录，勿写入原始基线")
    trees = {}
    if args.mode != "report":
        if not args.old or not args.new or args.old.resolve() == args.new.resolve():
            parser.error("采集需要明确指定 --old 和 --new 两个不同的可信项目目录")
        trees = dict(old=args.old.resolve(), new=args.new.resolve())
    elif args.old or args.new:
        parser.error("离线复核只接受 --baseline 和 --output")
    try:
        with ExitStack() as stack:
            if trees:
                (ROOT / "build").mkdir(exist_ok=True)
            for tree in sorted(set(trees.values()) | ({ROOT} if trees else set())):
                lock = stack.enter_context((tree / "build/.workspace-benchmark.lock").open("a"))
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            report = run(output, baseline, trees, args.mode)
            return {"fail": 3, "pending": 2}.get(report["status"], 0)
    except (ValueError, KeyError, IndexError, TypeError, OSError, RuntimeError) as error:
        print(f"对照未完成，{error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
