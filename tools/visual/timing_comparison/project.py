# SPDX-License-Identifier: GPL-3.0-or-later
"""在指定项目根目录重新导入当地的采集器。计时期间不构建。"""
import json
import os
from pathlib import Path
import subprocess
import sys


def invoke(tree, config, job=None):
    # 隔离模块搜索路径。只执行命令行明确指定的本地项目，不从历史证据中选取程序。
    env = {k: os.environ[k] for k in ("PATH", "CXX") if k in os.environ}
    result = subprocess.run([sys.executable, "-I", "-B", Path(__file__).resolve()],
                            cwd=tree, input=json.dumps([config, job]), text=True, env=env,
                            capture_output=True)
    if result.returncode:
        message = result.stderr.strip().splitlines()
        reason = message[-1] if message else f"退出码 {result.returncode}"
        raise RuntimeError(f"{tree} 采集器异常，{reason}")
    return json.loads(result.stdout)


def main():
    sys.path.insert(0, os.getcwd())
    from tools.visual.workspace.benchmark.__main__ import attempt
    from tools.visual.workspace.benchmark.plan import plan
    from tools.visual.workspace.replay.session import ROOT

    if ROOT != Path.cwd():
        raise ValueError("未能从目标项目加载采集器")
    config, job = json.load(sys.stdin)
    actual = plan(config)
    if job:
        directory, expected, slot = job
        if actual != expected:
            raise ValueError("采集前机器、方法、宿主或构建有变化")
        attempt(Path(directory), actual, slot)
    print(json.dumps(actual))


if __name__ == "__main__":
    main()
