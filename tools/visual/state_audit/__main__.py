# SPDX-License-Identifier: GPL-3.0-or-later
"""离线复核同一构建的常规矩阵、连续操作、文件、编辑及按序提交的状态补测。"""
import argparse
from collections import Counter
import os
from pathlib import Path
import sys

from .. import state_followup
from ..workspace import joint, matrix
from ..workspace.exercise import plan
from ..workspace.replay.session import ROOT, fingerprint, write
from ..workspace.spec.validate import require
from . import report, sources
from .coverage import Coverage


def inactive(roots, output, stamp, runs, jobs):
    """按原计划分母单列每个目标的末次结果，保留各计划的失败记录。"""
    records, plans = {}, []
    for source, rows, info in sources.exercises(roots, stamp, runs, jobs=jobs, managed=True):
        plans.append(dict(info, root=os.path.relpath(source, output)))
        for row in rows:
            result = row["results"]["inactive"]
            item = dict(result, batch=os.path.relpath(source/row["batch"], output))
            for field in ("framework", "layout", "page", "object"):
                item[field] = row[field]
            if "inactive" in row["evidence"]:
                item["image"] = os.path.relpath(source/row["evidence"]["inactive"], output)
            records[plan.key(row)] = item
    counts = Counter(row["status"] for row in records.values())
    return dict(plans=plans, counts=counts, targets=len(records), records=list(records.values()),
                checkerSha256=sources.digest(Path(state_followup.__file__)))


def audit(root, output, exercises, artifacts, *, jobs=1, wm_exercises=()):
    inputs = [*exercises, *wm_exercises]
    require(len(set(inputs)) == len(inputs), "重复的补测目录")
    require((ROOT/"build").resolve() in output.parents and not output.exists(), "请在本树 build 下指定新目录")
    for source in (root, *inputs, artifacts/"bundle", artifacts/"workspace"):
        require(source != output and source not in output.parents, "输出目录须独立于输入")
    expected = joint.plan()
    stamp = joint.check(root, expected, resume=False)
    sources.verify_build(stamp, artifacts)
    coverage, runs = Coverage(output), set()
    summary = dict(build=stamp, auditCommit=matrix.revision(), auditSource=fingerprint(Path(__file__).parent),
                   joint=os.path.relpath(root, output), artifacts=os.path.relpath(artifacts, output),
                   replays={}, exercises=[])
    cases = {}
    for key in (*joint.MATRICES, *sources.SPECIAL):
        print("复核" + joint.SECTIONS[key], flush=True)
        rows = sources.replay(root/key, expected["sections"][key], stamp, runs,
                              lambda *args: coverage.replay(key, *args), section=key, jobs=jobs)
        cases[key] = rows
        counts = Counter(audited=0, error=0, review=0, **{"not-run": 0})
        counts.update(row["status"] for row in rows.values())
        counts["frames"] = sum(row.get("frames", 0) for row in rows.values())
        counts["eligible"] = sum(row.get("eligible", False) for row in rows.values())
        summary["replays"][key] = counts
    for source, rows, info in sources.exercises(exercises, stamp, runs, jobs=jobs):
        coverage.exercise(source, rows)
        summary["exercises"].append(dict(info, root=os.path.relpath(source, output)))
        print("已复核补测", source, info["audited"], "/", info["batches"], flush=True)
    if wm_exercises:
        summary["windowManager"] = inactive(wm_exercises, output, stamp, runs, jobs)
    rows, groups, summary["coverage"] = coverage.finish()
    summary["visual"] = report.measurements(coverage.reviews)
    output.mkdir(parents=True)
    write(output/"cases.json", cases)
    report.render(output, summary, rows, groups, coverage.reviews)
    stats = summary["coverage"]
    print(f'已观察 {stats["counts"]["observed"]}/{stats["states"]} 个适用状态，见 {output/"index.html"}')
    extra = summary.get("windowManager", {})
    wm_counts = extra.get("counts", Counter())
    if wm_counts["error"] or stats["counts"]["error"] or any(
            section["error"] for section in summary["replays"].values()):
        return 1
    if wm_counts["observed"] < extra.get("targets", 0):
        return 2
    if stats["counts"]["observed"] < stats["states"] or any(
            section["not-run"] or section["review"] for section in summary["replays"].values()):
        return 2
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("joint", type=Path, help="联合计划目录")
    parser.add_argument("output", type=Path, help="本工作树 build 下的新报告目录")
    parser.add_argument("--exercise", action="append", type=Path, default=[], help="补测目录，可按时间顺序重复")
    parser.add_argument("--wm-exercise", action="append", type=Path, default=[],
                        help="另列有窗口管理器的 GTK 失活计划，按原始和重试顺序重复")
    parser.add_argument("--artifacts", type=Path, help="原构建的 build 目录，默认取联合计划上级的 build")
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=1, help="并行只读复核，仍按原计划顺序汇总")
    args = parser.parse_args()
    root = args.joint.resolve()
    artifacts = args.artifacts or next((p for p in root.parents if p.name == "build"), None)
    if not artifacts:
        parser.error("请用 --artifacts 指定原构建目录")
    try:
        return audit(root, args.output.resolve(), [p.resolve() for p in args.exercise], artifacts.resolve(),
                     jobs=args.jobs, wm_exercises=[p.resolve() for p in args.wm_exercise])
    except joint.FAILURES as exc:
        parser.exit(1, f"核验未完成，{exc}\n")


if __name__ == "__main__":
    sys.exit(main())
