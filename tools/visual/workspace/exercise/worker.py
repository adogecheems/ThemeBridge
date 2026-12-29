# SPDX-License-Identifier: GPL-3.0-or-later
"""单批只启动一个真实样例，启动参数与常规回放相同。"""
from pathlib import Path
import shutil
import subprocess
import sys
import traceback
from uuid import uuid4

from ..matrix import identity
from ..replay.display import prepare_display
from ..replay.launch import configure
from ..replay.session import FRONTENDS, WORKSPACE, write
from ..replay.worker import timestamp
from ..spec import validate
from .actions import Exercise
from .capture import Screen


def execute(folder, report):
    opts = report["options"]
    env, build, environment = configure(opts)
    stamp = identity([opts])
    if (build != report["request"]["build"]
            or report["request"]["identity"] != {k: stamp[k] for k in ("workspace", "core", "commit")}):
        raise ValueError("启动时构建与计划不符")
    environment["screenPx"] = prepare_display()
    report.update(environment=environment, build=build)
    data = folder/"data.json"
    shutil.copyfile(WORKSPACE/"spec/data.json", data)
    sizes = validate.read_json(data)["window"]
    command = [WORKSPACE/FRONTENDS[opts["framework"]]/"run", "--framework", opts["framework"],
               "--layout", opts["layout"], "--page", opts["page"], "--data", data, "--state", folder/"state.json"]
    with subprocess.Popen(command, env=env) as process:
        screen = None
        try:
            screen = Screen(process, opts["scale"])
            report.update(pid=process.pid, topLevelMoves=screen.moves)
            driver = Exercise(process, screen, folder, report, validate.load_manifest(), sizes)
            try:
                driver.run_batch(report["request"]["batch"]["targets"])
            except Exception:
                driver.failure()
                raise
        finally:
            try:
                if screen:
                    screen.close()
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


def main(folder):
    request = validate.read_json(folder/"request.json")
    report = dict(version=1, run=uuid4().hex, request=request, options=request["options"],
                  start=timestamp(), frames=[], issues={}, complete=False)
    try:
        execute(folder, report)
        report["complete"] = True
    except Exception as error:
        report["error"] = str(error) or type(error).__name__
        traceback.print_exc()
    report["end"] = timestamp()
    write(folder/"result.json", report)
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
