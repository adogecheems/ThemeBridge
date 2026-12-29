# SPDX-License-Identifier: GPL-3.0-or-later
"""按框架与布局在临时显示逐一验证文件树、重命名和拖放。"""
import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys

from ..replay.session import FRONTENDS, ROOT, private_desktop, write
from ..spec import validate
from .audit import audit
from .plan import scenario


def options(framework, layout):
    return dict(framework=framework, layout=layout, style="soft", scheme="default",
                accent="blue", scale=1, animations=False, native=False, rtl=False, large_text=False, high_contrast=False,
                scenario="file-interactions", page=None)


def run(output, request):
    output.mkdir()
    write(output / "request.json", request)
    with private_desktop() as (env, prefix), (output / "session.log").open("wb") as log:
        command = [*prefix, sys.executable, "-m", "tools.visual.workspace.filecheck.worker", output]
        with subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
                              start_new_session=True) as process:
            try:
                status = process.wait(timeout=150)
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
    report = validate.read_json(output / "result.json")
    if status or not report["complete"]:
        raise RuntimeError(report.get("error", "实窗采集未完成"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--audit", action="store_true", help="只复查原始证据，须选择和采集时一致的布局和框架")
    parser.add_argument("--framework", choices=FRONTENDS, action="append")
    parser.add_argument("--layout", choices=("modern", "classic"), action="append")
    args = parser.parse_args()
    root = args.output.resolve()
    cases = [[f, layout] for layout in args.layout or ["modern", "classic"] for f in args.framework or FRONTENDS]
    plan = dict(version=1, cases=cases, scenario=scenario())
    if len(cases) != len({tuple(pair) for pair in cases}):
        parser.error("框架和布局不能重复")
    if args.audit:
        if validate.read_json(root / "plan.json") != plan:
            parser.error("证据目录中的框架、布局或动作计划不符")
    else:
        if not root.is_relative_to((ROOT / "build").resolve()) or root.exists():
            parser.error("请在本工作树的 build 下指定新目录")
        root.mkdir(parents=True)
        write(root / "plan.json", plan)
    failures, builds, common = {}, {}, {}
    for framework, layout in cases:
        key = f"{framework}-{layout}"
        try:
            request = options(framework, layout)
            if not args.audit:
                run(root / key, request)
            build = audit(root / key, request)
            if builds.setdefault(framework, build) != build:
                raise ValueError("同一框架两布局使用的构建不一致")
            for field in ("bundle", "spec", "filemodel", "replay", "filecheck"):
                if not build[field] or common.setdefault(field, build[field]) != build[field]:
                    raise ValueError(f"缺少统一构建记录 {field}")
        except (KeyError, TypeError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            failures[key] = str(error)
        print(key, failures.get(key, "通过"), flush=True)
    if not args.audit:
        write(root / "summary.json", dict(total=len(cases), failed=failures))
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
