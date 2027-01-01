# SPDX-License-Identifier: GPL-3.0-or-later
"""冻结同一套七端产物，分组实测常规矩阵、业务连续操作及独立的三项交互检查。"""
import argparse
from hashlib import sha256
from html import escape
from pathlib import Path
import subprocess
import sys

import cairo

from . import matrix, report
from .editorcheck import __main__ as editor
from .filecheck import __main__ as files
from .fractional import __main__ as wayland
from .replay.session import FRONTENDS, ROOT, WORKSPACE, fingerprint, write
from .spec.validate import read_json, require


SECTIONS = {"matrix": "常规矩阵", "journeys": "连续操作", "files": "文件与拖放",
            "editor": "编辑与输入法", "wayland": "分数缩放与触摸"}
MATRICES = {"matrix": "all", "journeys": "journeys"}
FAILURES = (OSError, RuntimeError, KeyError, ValueError, TypeError, IndexError, AttributeError,
            subprocess.SubprocessError, cairo.Error)


def plan():
    sections = {key: matrix.get_plan({"matrix": scope})["cases"] for key, scope in MATRICES.items()}
    sections["files"] = {f"{f}-{layout}": files.options(f, layout) for f in FRONTENDS
                         for layout in ("modern", "classic")}
    sections["editor"] = {f'{c["framework"]}-{c["layout"]}': c for c in editor.plan()}
    sections["wayland"] = {wayland.name(c): c for c in wayland.cases()}
    return dict(version=1, sections=sections)


def inputs():
    return {"filemodel": sha256((WORKSPACE/"filemodel.py").read_bytes()).hexdigest(),
            "filecheck": fingerprint(WORKSPACE/"filecheck"), "replay": fingerprint(WORKSPACE/"replay")}


def initialize(root, expected):
    if root.exists():
        raise ValueError("联合采集需要新目录，请沿用原目录的 --part 续跑")
    stamp = matrix.prepare(expected["sections"]["matrix"].values())
    require(stamp["commit"] and set(stamp["builds"]) == set(FRONTENDS), "提交或七个构建记录不全")
    root.mkdir(parents=True)
    write(root/"plan.json", expected)
    write(root/"build.json", dict(stamp, fileInputs=inputs()))
    for key, scope in MATRICES.items():
        part = root/key
        part.mkdir()
        write(part/"plan.json", matrix.get_plan({"matrix": scope}))
        write(part/"build.json", stamp)


def check(root, expected, *, resume):
    require(read_json(root/"plan.json") == expected, "联合计划被改动或不是当前版本")
    stamp = read_json(root/"build.json")
    require(stamp.pop("fileInputs") == inputs(), "文件动作、初值生成器或回放程序已改变")
    require(stamp["commit"] and set(stamp["builds"]) == set(FRONTENDS), "构建资料不完整")
    for key, scope in MATRICES.items():
        require(matrix.read_plan(root/key) == matrix.get_plan({"matrix": scope}), key, "缺少完整矩阵")
        require(read_json(root/key/"build.json") == stamp, key, "样例、主题资源或提交不一致")
    if resume:
        require(matrix.identity(expected["sections"]["matrix"].values()) == stamp,
                "构建、提交或源码变更，需重新建立联合计划")
    return stamp


def inspect(key, dest, case, stamp):
    build = stamp["builds"][case["framework"]]
    require(read_json(dest/"joint-exit.json") == {"ok": True}, "未正常结束")
    if key == "files":
        require(files.audit(dest, case) == dict(build, **inputs()), "文件操作未使用同版构建")
    elif key == "editor":
        editor.audit(dest, case, build)
    else:
        wayland.inspect(dest, case, build)
    data = read_json(dest/"result.json")
    return dict(frames=len(data["steps"]), passed=True)


def supplemental(root, key, cases, stamp, *, run):
    """逐项复核，续跑只重试缺失或失败项。原图与错误都保留在旧目录。"""
    runner = {"editor": editor.run, "files": files.run, "wayland": wayland.collect}[key]
    results = {}
    root.mkdir(exist_ok=True)
    for number, (name, case) in enumerate(cases.items(), 1):
        attempts = matrix.attempt_paths(root, name)
        row = results[name] = dict(passed=False, attempts=[p.relative_to(root).as_posix() for p in attempts])
        if attempts:
            try:
                row.update(inspect(key, attempts[-1], case, stamp))
            except FAILURES as exc:
                err = attempts[-1]/"joint-exit.json"
                row["error"] = str(exc)
                if err.is_file() and str(exc).startswith("未正常结束"):
                    row["error"] = read_json(err).get("error", str(exc))
        if run and not row["passed"]:
            n = int(attempts[-1].name[4:])+1 if attempts else 1
            dest = root/"cases"/name/f"run-{n}"
            dest.parent.mkdir(parents=True, exist_ok=True)
            row["attempts"].append(dest.relative_to(root).as_posix())
            try:
                runner(dest, case)
                write(dest/"joint-exit.json", dict(ok=True))
                row.update(inspect(key, dest, case, stamp))
                row.pop("error", None)
            except FAILURES as exc:
                dest.mkdir(exist_ok=True)
                row["error"] = str(exc)
                if not (dest/"joint-exit.json").exists():
                    write(dest/"joint-exit.json", dict(ok=False, error=str(exc)))
        print(f"{number}/{len(cases)} {name}", "通过" if row["passed"] else row.get("error", "未执行"), flush=True)
    passed = sum(row["passed"] for row in results.values())
    result = dict(total=len(cases), passed=passed, cases=results, complete=passed == len(cases))
    write(root/"results.json", result)
    sections = []
    for name, row in results.items():
        label = f'通过 {row["frames"]} 帧' if row["passed"] else escape(row.get("error", "未执行"))
        links = []
        for i, attempt in enumerate(row["attempts"], 1):
            filename = "result.json" if (root/attempt/"result.json").is_file() else "joint-exit.json"
            if (root/attempt/filename).is_file():
                links.append(f'<a href="{attempt}/{filename}">第 {i} 次</a>')
        sections.append(f'<tr><td>{escape(name)}</td><td>{label}</td><td>{"　".join(links)}</td></tr>')
    report.page(root/"index.html", SECTIONS[key], f'<h1>{SECTIONS[key]} {passed}/{len(cases)}</h1>'
                '<article><table><thead><tr><th>框架、布局与倍率</th><th>采集</th><th>记录</th></tr></thead>'
                '<tbody>' + "".join(sections) + '</tbody></table></article>')
    return result


def section(root, key, cases, stamp, *, run=False, jobs=1):
    if key in MATRICES:
        spec = matrix.read_plan(root)
        if run:
            matrix.run_batch(root, spec, stamp, jobs)
        return report.publish(root, spec, stamp)
    return supplemental(root, key, cases, stamp, run=run)


def counts(result):
    rows = result["cases"].values()
    return dict(total=len(rows), passed=sum(r["passed"] for r in rows),
                notRun=sum(not r["attempts"] for r in rows),
                failed=sum(bool(r["attempts"]) and not r["passed"] for r in rows),
                retried=sum(len(r["attempts"]) > 1 for r in rows),
                frames=sum(r.get("frames", 0) for r in rows if r["passed"]))


def audit(root, expected, stamp):
    sections = {}
    for key, cases in expected["sections"].items():
        print(f"复核{SECTIONS[key]}", flush=True)
        result = section(root/key, key, cases, stamp)
        require(result["cases"].keys() == cases.keys(), key, "报告和原计划不符")
        info = sections[key] = counts(result)
        if key in MATRICES:
            info.update(measurements=result["measurements"], unseenStates=result["unseenStates"])
        if key == "matrix":
            pages = len(result["pages"])
            require(len(result["plannedPages"]) == 84, "缺少框架、布局或页面")
    success = pages == 84 and all(s["passed"] == s["total"] for s in sections.values())
    summary = dict(captureComplete=success, commit=stamp["commit"], pages=pages, sections=sections)
    write(root/"results.json", summary)
    body = [f'<h1>七框架联合采集</h1><p>起始页 {pages}/84，提交 <code>{escape(stamp["commit"])}</code></p>'
            '<nav><a href="plan.json">固定计划</a><a href="build.json">构建身份</a>'
            '<a href="results.json">联合复核</a><a href="matrix/coverage.html">逐控件清单</a></nav>'
            '<article><table><thead><tr><th>检查</th><th>通过</th><th>失败</th><th>未执行</th>'
            '<th>重试过</th><th>已复核帧</th></tr></thead><tbody>']
    for key, data in sections.items():
        body.append(f'<tr><td><a href="{key}/index.html">{SECTIONS[key]}</a></td>'
                    f'<td>{data["passed"]}/{data["total"]}</td><td>{data["failed"]}</td>'
                    f'<td>{data["notRun"]}</td><td>{data["retried"]}</td><td>{data["frames"]}</td></tr>')
    body.append('</tbody></table></article><p>通过仅计入完整采集。视觉偏差、控件状态缺项、性能、'
                '应用入口与盲测均须单独评审。每组以最后一次复核为准，旧尝试保留。</p>')
    report.page(root/"index.html", "七框架联合采集", "".join(body))
    return success


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--init", action="store_true", help="核实构建并写入计划")
    mode.add_argument("--part", choices=SECTIONS, help="执行或续跑一组，保留旧记录")
    mode.add_argument("--audit", action="store_true", help="逐份复查原图和输入，生成联合报告")
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    args = parser.parse_args()
    root = args.output.resolve()
    if (ROOT/"build").resolve() not in root.parents:
        parser.error("请选择当前工作树 build 下的独立目录")
    if args.jobs > 1 and args.part not in MATRICES:
        parser.error("仅常规矩阵和连续操作接受组内并发")
    expected = plan()
    try:
        if args.init:
            initialize(root, expected)
            print("计划", {SECTIONS[k]: len(cases) for k, cases in expected["sections"].items()})
            return 0
        stamp = check(root, expected, resume=bool(args.part))
        if args.audit:
            ok = audit(root, expected, stamp)
            print("采集完整" if ok else "尚有未通过的采集", root/"index.html")
        else:
            key = args.part
            result = section(root/key, key, expected["sections"][key], stamp, run=True, jobs=args.jobs)
            check(root, expected, resume=True)
            ok = result["complete"]
            print(f'{SECTIONS[key]} {result["passed"]}/{result["total"]}', root/key/"index.html")
        return 0 if ok else 1
    except FAILURES as exc:
        parser.exit(1, f"联合复核失败，{exc}\n")


if __name__ == "__main__":
    sys.exit(main())
