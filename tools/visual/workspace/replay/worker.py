# SPDX-License-Identifier: GPL-3.0-or-later
"""只通过 XTest 和真实窗口驱动操作。不向样例传递预期值或目标状态。"""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback
from uuid import uuid4

from ..spec import validate
from .display import Display, hit_point, prepare_display
from .launch import configure, mapped_files, verify_load
from .session import FRONTENDS, WORKSPACE, write


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def scenario_for(manifest, options):
    if options.get("page"):
        page = options["page"]
        return {"start": page, "before": {"page": page}, "steps": []}
    scenario = manifest["scenarios"][options["scenario"]]
    if not options.get("sizes") or options["scenario"] == "handoff":
        return scenario
    # 先在原始页面验证收窄和还原。实际业务动作仍按共享清单执行。
    steps = [{"id": "window-" + size, "action": "resize", "size": size,
              "expect": scenario["before"], "sample": []} for size in ("small", "wide")]
    return dict(scenario, steps=steps + scenario["steps"])


def check_identity(state, previous, process, options):
    if state["status"] == "error":
        raise ValueError(f'{state["code"]} {state["message"]}')
    if previous:
        if state["seq"] < previous["seq"] or state["seq"] == previous["seq"] and state != previous:
            raise ValueError("状态序号倒退或重复使用")
    if (state["framework"] != options["framework"] or state["layout"] != options["layout"]
            or state.get("pid", process.pid) != process.pid):
        raise ValueError("进程、框架或布局与本次请求不符")


def reached(step, state, history, sizes):
    if not validate.matches(state, step["expect"], history, step["sample"]):
        return False
    if step.get("action") == "release-at" and "pressed" in state["objects"]["action"]["states"]:
        return False
    if step.get("action") == "resize":
        actual = [state["window"][k] for k in ("width", "height")]
        if actual != sizes[step["size"]]:
            return False
    for name in step["sample"]:
        hit_point(state["objects"][name], state["window"])
    return True


class Driver:
    def __init__(self, process, display, output, report, manifest, sizes):
        self.process, self.display = process, display
        self.output, self.report, self.manifest, self.sizes = output, report, manifest, sizes
        self.options = report["options"]
        self.state_path = output / "state.json"
        self.state = self.last_file = None
        self.history = {}
        self.start = time.monotonic()
        self.active = None

    def read(self):
        if self.process.poll() is not None:
            raise RuntimeError(f"样例提前退出，退出码 {self.process.returncode}")
        try:
            info = self.state_path.stat()
        except FileNotFoundError:
            if self.state is not None:
                raise RuntimeError("样例快照丢失")
            self.display.sync()
            return
        key = (info.st_ino, info.st_mtime_ns)
        if self.last_file != key:
            state = validate.read_json(self.state_path)
            validate.validate_state(state, self.manifest)
            check_identity(state, self.state, self.process, self.options)
            self.state, self.last_file = state, key
        if self.display.sync(self.state["window"]):
            return self.state

    def tab_to(self, target):
        visited, groups = [], []
        for _ in range(64):
            previous = self.read()
            if not previous or not previous["active"]:
                raise RuntimeError("按 Tab 前操作窗口失活或更换")
            self.display.key("Tab")
            # 有些中间焦点没有业务标识。等待上一个按键反馈，允许经过这些控件。
            # 未收到有效反馈前不连发。可重复的容器焦点由上面的业务标识区分。
            end = time.monotonic() + .90
            while True:
                time.sleep(.012)
                state = self.read()
                if state and state["active"] and state["focus"] != previous["focus"]:
                    break
                if time.monotonic() > end:
                    if not state or not state["active"]:
                        raise RuntimeError("按 Tab 时操作窗口失活或更换")
                    break
            focus = state["focus"]
            if focus == target and focus == previous["focus"] and state["seq"] == previous["seq"]:
                # 输入前已处在目标上时，原快照不能证明 Tab 已被执行。
                raise RuntimeError(f"按 Tab 后无焦点反馈 {target}")
            visited.append(focus)
            if focus == target:
                return visited
            # 多行侧栏可能只公开容器焦点。离开后反复返回同一组才构成循环。
            if not groups or groups[-1] != focus:
                groups.append(focus)
            if any(groups[-width:] == groups[-2*width:-width] == groups[-3*width:-2*width]
                   for width in range(2, len(groups)//3 + 1)):
                break
        raise RuntimeError(f"键盘无法到达 {target}，焦点顺序 {visited}")

    def send(self, step, state):
        action, target = step["action"], step.get("target")
        if target:
            obj = state["objects"].get(target)
            if obj is None or ("disabled" in obj["states"] and action != "release-at"):
                raise ValueError(f"目标 {target} 不可见或已禁用")
            hit_point(obj, state["window"])
        if action == "tab-to":
            return {"tabs": self.tab_to(target)}
        if action in ("type", "key"):
            if target and state["focus"] != target:
                raise ValueError(f"键盘焦点不在 {target}")
            for key in step["text"] if action == "type" else [step["key"]]:
                self.display.key(key)
            return {"keys": step.get("text", step.get("key"))}
        if action == "resize":
            size = self.sizes[step["size"]]
            self.display.resize(*size)
            return {"size": size}
        if action == "wait":
            return {}
        return {"pointPx": self.display.pointer(step, state)}

    def collect(self, step, event, started):
        deadline = started + (20 if step["id"] == "ready" else 6)
        target = started + step["atMs"] / 1000 if "atMs" in step else None
        if target:
            deadline = target + 1 / 60
        # 高负载下会连续收到数个相同的中间偏移，需覆盖滚轮惯性并在读帧后复查。
        scrolling = step.get("action") == "scroll"
        delay = .55 if scrolling else .10
        stable, since = None, None
        while time.monotonic() < deadline:
            state = self.read()
            now = time.monotonic()
            if state and reached(step, state, self.history, self.sizes):
                observed = (state["window"], state["focus"], state["values"], state["objects"])
                if stable != observed:
                    stable, since = observed, now
                if scrolling and state["values"].get("scrollMoving"):
                    since = now
                if target and now >= target or not target and now - since >= delay:
                    if self.record(step, event, state, started, target):
                        return
                    stable, since = None, None
            else:
                stable, since = None, None
            time.sleep(.002 if target else .015)
        label = "错过采样时点" if target else "窗口或预期状态超时"
        raise TimeoutError(f'{step["id"]} {label}，预期 {step["expect"]}，取样 {step["sample"]}')

    def record(self, step, event, state, started, target):
        # 先核对状态与活动样式，再取帧。复用首帧已经核对的映射，取帧后再查一次。
        theme = self.report["environment"]["theme"]
        if not self.history:
            self.mapped = mapped_files(self.process.pid)
        verify_load(self.options, theme, state, self.mapped)
        moment = time.monotonic()
        if target and moment - target > 1 / 60:
            raise TimeoutError(f'{step["id"]} 采样晚了 {(moment - target)*1000:.2f} 毫秒')
        instant = timestamp()
        surface = self.display.capture_frame()
        captured = time.monotonic()
        load = verify_load(self.options, theme, state, mapped_files(self.process.pid))
        path = self.output / f'{len(self.history):02}-{step["id"]}.png'
        surface.write_to_png(str(path))
        if step.get("action") == "scroll":
            latest = self.read()
            if (not latest or latest["values"].get("scrollMoving")
                    or latest["values"].get("scroll") != state["values"].get("scroll")):
                path.unlink()
                return False
        evidence = dict(run=self.report["run"], build=self.report["build"],
                        framework=state["framework"], layout=state["layout"], page=state["page"],
                        scenario=self.options["scenario"], step=step["id"], timestamp=instant, load=load,
                        state=state, originPx=self.display.origin, sizePx=self.display.size, screenshot=path.name,
                        xid=self.display.xid, sha256=sha256(path.read_bytes()).hexdigest(),
                        input=event, elapsedMs=round((moment - self.start) * 1000, 3),
                        responseMs=round((moment - started) * 1000, 3), captureMs=round((captured - moment) * 1000, 3))
        self.history[step["id"]] = state
        self.report["steps"].append(evidence)
        write(self.output / "result.json", self.report)
        return True

    def run(self, scenario):
        previous = {"id": "ready", "expect": scenario["before"], "sample": []}
        self.active = previous
        self.collect(previous, {}, self.start)
        for step in scenario["steps"]:
            self.active = step
            state = self.read()
            if not state or not reached(previous, state, self.history, self.sizes):
                raise RuntimeError(f'{step["id"]} 输入前状态已改变，上一结果为 {previous["id"]}')
            event = dict(action=step["action"], target=step.get("target"), beforeSeq=state["seq"],
                         attemptedAt=timestamp(), dispatched=False)
            self.report["pendingInput"] = event
            event.update(self.send(step, state), dispatched=True)
            self.collect(step, event, time.monotonic())
            self.report.pop("pendingInput")
            previous = step
        if self.display.held:
            raise RuntimeError("鼠标未释放")

    def failure(self):
        self.report.update(failedStep=self.active, lastState=self.state)
        try:
            frames = self.display.windows()
            if frames:
                xid = list(frames)[-1]
                self.display.xid = xid
                self.display.size = [frames[xid].width, frames[xid].height]
                self.display.capture_frame().write_to_png(str(self.output / "failed.png"))
                self.report["failedImage"] = "failed.png"
        except Exception as error:
            self.report["failedCapture"] = str(error)


def execute(output, report):
    options = report["options"]
    manifest = validate.load_manifest()
    scenario = scenario_for(manifest, options)
    env, build, environment = configure(options)
    environment["screenPx"] = prepare_display()
    report.update(build=build, environment=environment)
    data = output / "data.json"
    shutil.copyfile(WORKSPACE / "spec/data.json", data)
    sizes = validate.read_json(data)["window"]
    framework = options["framework"]
    cmd = [WORKSPACE / FRONTENDS[framework] / "run", "--framework", framework,
           "--layout", options["layout"], "--page", scenario["start"],
           "--data", data, "--state", output / "state.json"]
    with subprocess.Popen(cmd, env=env) as process:
        display = None
        try:
            display = Display(process, options["scale"])
            driver = Driver(process, display, output, report, manifest, sizes)
            report.update(pid=process.pid, topLevelMoves=display.moves)
            try:
                driver.run(scenario)
            except Exception:
                driver.failure()
                raise
        finally:
            if display:
                display.close()
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def main(output):
    options = validate.read_json(output / "request.json")
    report = dict(version=1, run=uuid4().hex, options=options, start=timestamp(), complete=False, steps=[])
    try:
        execute(output, report)
        from .audit import audit
        audit(output, report)
        report["complete"] = True
    except Exception as error:
        report.update(error=str(error) or type(error).__name__)
        traceback.print_exc()
    report["end"] = timestamp()
    write(output / "result.json", report)
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
