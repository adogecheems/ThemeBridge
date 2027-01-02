# SPDX-License-Identifier: GPL-3.0-or-later
"""在独立桌面执行编辑操作。复用常规回放的装载、状态稳定、窗口和截图校验。"""
from contextlib import nullcontext
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback
from uuid import uuid4

from ..replay.display import Display, hit_point, prepare_display
from ..replay.launch import configure, mapped_files
from ..replay.session import FRONTENDS, WORKSPACE, write
from ..replay.worker import Driver, timestamp
from ..spec import validate
from .ime import private_ime
from .steps import complete_preedit, scenario


class Editor(Driver):
    method = None

    def send(self, step, state):
        action, target = step["action"], step.get("target")
        if action == "navigate":
            bounds = state["values"]["pageLinks"][target]
            sidebar = state["objects"]["sidebar"]
            obj = dict(rect=bounds, clip=sidebar.get("clip", sidebar["rect"]))
            frame = dict(state, objects={target: obj})
            return dict(pointPx=self.display.pointer(dict(action="click", target=target), frame),
                        linkRect=bounds)
        if action not in ("chord", "compose", "commit"):
            return super().send(step, state)
        if state["focus"] != target:
            raise ValueError(f"键盘焦点不在 {target}")
        hit_point(state["objects"][target], state["window"])
        if action == "chord":
            modifier, key = step["keys"]
            self.display.key_event(modifier, True)
            try:
                self.display.key(key)
            finally:
                self.display.key_event(modifier, False)
            return dict(keys=step["keys"])
        if action == "compose":
            self.method.switch("libpinyin")
            text = step["text"]
            for char in text:
                self.display.key(char)
                time.sleep(.07)
        else:
            raw = state["values"]["preedit"]
            validate.require(complete_preedit(raw) and raw == self.report["ime"]["preedit"], "提交前预编辑已改变")
            text = step["key"]
            self.display.key(text)
        plugin = sorted(p.name for p in mapped_files(self.process.pid) if "ibus" in p.name)
        return dict(keys=text, engine=self.method.check("libpinyin"), modules=plugin)

    def record(self, step, event, state, started, target):
        if step["id"] == "compose":
            raw = state["values"].get("preedit")
            observed = self.report["ime"].setdefault("observed", [])
            if not observed or observed[-1]["preedit"] != raw:
                observed.append(dict(seq=state["seq"], preedit=raw, selection=state["values"]["selection"]))
            if not complete_preedit(raw):
                return False
            self.report["ime"]["preedit"] = raw
        return super().record(step, event, state, started, target)


def execute(output, report):
    options = report["options"]
    env, build, environment = configure(options)
    environment["screenPx"] = prepare_display()
    report.update(build=build, environment=environment)
    data = output/"data.json"
    shutil.copyfile(WORKSPACE/"spec/data.json", data)
    content = validate.read_json(data)
    framework = options["framework"]
    cmd = [WORKSPACE/FRONTENDS[framework]/"run", "--framework", framework,
           "--layout", options["layout"], "--page", "editor", "--data", data, "--state", output/"state.json"]
    context = private_ime(env, report) if options["check"] in ("ime", "both") else nullcontext()
    with context as method, subprocess.Popen(cmd, env=env) as process:
        display = None
        try:
            display = Display(process, options["scale"])
            driver = Editor(process, display, output, report, validate.load_manifest(), content["window"])
            driver.method = method
            report.update(pid=process.pid, topLevelMoves=display.moves)
            try:
                driver.run(scenario(content, options))
            except Exception:
                driver.failure()
                raise
        finally:
            try:
                if display:
                    display.close()
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()


def main(output):
    options = validate.read_json(output/"request.json")
    report = dict(version=1, run=uuid4().hex, options=options, start=timestamp(), complete=False, steps=[])
    try:
        execute(output, report)
        report["complete"] = True
    except Exception as exc:
        report["error"] = str(exc) or type(exc).__name__
        traceback.print_exc()
    report["end"] = timestamp()
    write(output/"result.json", report)
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
