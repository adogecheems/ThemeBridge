# SPDX-License-Identifier: GPL-3.0-or-later
"""只通过 XTest 和真实窗口驱动操作。不向样例传递预期值或目标状态。"""
from collections import deque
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
from . import journeys
from .display import FRAME_NS, Display, hit_point, prepare_display
from .launch import configure, mapped_files, verify_load
from .session import FRONTENDS, WORKSPACE, write


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def scenario_for(manifest, options):
    if options.get("page"):
        page = options["page"]
        return {"start": page, "before": {"page": page}, "steps": []}
    if options["scenario"] in journeys.PAGES:
        return journeys.scenario(options["scenario"], options["layout"], options["framework"])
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
    # Quick 同窗点击可能先发布新控件和旧命中区，交换后才开始判定稳定。
    # 定时采样仍以原始输入时钟核验。
    if step.get("action") == "click" and "atMs" not in step and state.get("layoutPending"):
        return False
    if not validate.matches(state, step["expect"], history, step["sample"]):
        return False
    if step.get("action") == "release-at" and "pressed" in state["objects"]["action"]["states"]:
        return False
    if step.get("action") == "resize":
        actual = [state["window"][k] for k in ("width", "height")]
        if actual != sizes[step["size"]]:
            return False
    if "observe" in step and not journeys.observed(step["observe"], state, history, step.get("vector")):
        return False
    for name in step["sample"]:
        hit_point(state["objects"][name], state["window"])
    return True


def unambiguous_button(state, target, manifest):
    """同层按钮不能重叠。弹层内只排除确有页面层证据的底层按钮。"""
    roles = manifest["layouts"][state["layout"]] | manifest["pages"][state["page"]]["objects"]
    if roles.get(target) != "button":
        return True
    objects = state["objects"]
    obj = objects.get(target)
    if not obj or not state["active"] or "disabled" in obj["states"]:
        return False
    point = hit_point(obj, state["window"])
    owner = obj.get("popupOwner")
    if owner is not None:
        if (state["framework"] not in ("quick", "kirigami") or not isinstance(owner, str)
                or roles.get(owner) != "popup" or owner not in objects):
            return False
        try:
            hit_point(dict(objects[owner], hit=point), state["window"])
        except ValueError:
            return False
    for name, peer in objects.items():
        if name == target or roles.get(name) != "button":
            continue
        try:
            hit_point(dict(peer, hit=point), state["window"])
        except ValueError:
            continue
        if owner is None or "popupOwner" not in peer or peer["popupOwner"] is not None:
            return False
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
        self.pending_frames = deque()
        self.defer = False
        self.next_click = None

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
            focus = previous["focus"]
            profiles = {}
            if self.manifest:
                profiles = (self.manifest["layouts"][previous["layout"]]
                            | self.manifest["pages"][previous["page"]]["objects"])
            grouped = focus is None or profiles.get(focus) in ("surface", "popup")
            # 导航等独立控件未反馈时不能再发下一次 Tab，否则负载恢复后会越过目标。
            end = time.monotonic() + (.90 if grouped else 6)
            while True:
                time.sleep(.012)
                state = self.read()
                if state and state["active"] and state["focus"] != previous["focus"]:
                    break
                if time.monotonic() > end:
                    if not state or not state["active"]:
                        raise RuntimeError("按 Tab 时操作窗口失活或更换")
                    if not grouped or previous["focus"] == target:
                        raise RuntimeError(f"按 Tab 后无焦点反馈 {previous['focus']}")
                    break
            focus = state["focus"]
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

    def timed_click(self, target, state):
        # 高负载下移动、按下和释放会在应用队列中积压。先确认同一控件收到按下，
        # 再完成点击。从实际释放计时，保留从按下到反馈的全部耗时。
        event = self.report["pendingInput"]
        point = self.display.move_to(state["objects"][target], state["window"])
        event["pointPx"] = point
        time.sleep(.035)
        event["pressSentNs"] = time.monotonic_ns()
        self.display.mouse(1, True)
        event["pressCompletedNs"] = time.monotonic_ns()
        deadline = event["pressCompletedNs"] + 900_000_000
        try:
            while time.monotonic_ns() < deadline:
                current = self.read()
                if (not current or not current["active"] or current["window"] != state["window"]
                        or current["page"] != state["page"] or target not in current["objects"]):
                    raise RuntimeError(f"点击期间窗口或目标已变更 {target}")
                obj = current["objects"][target]
                if current["seq"] > state["seq"] and "pressed" in obj["states"]:
                    # 复查按下时的同一像素仍在目标可命中区。
                    hit = [(p-o)/self.display.scale for p, o in zip(point, self.display.origin)]
                    hit_point(dict(obj, hit=hit), current["window"])
                    event["pressObservedNs"] = time.monotonic_ns()
                    if event["pressObservedNs"] > deadline:
                        break
                    event["pressSeq"] = current["seq"]
                    left = event["pressCompletedNs"] + 40_000_000 - event["pressObservedNs"]
                    if left > 0:
                        time.sleep(left / 1e9)
                    return {}
                time.sleep(.005)
            raise TimeoutError(f"点击期间未收到按下反馈 {target}")
        finally:
            event["releaseSentNs"] = time.monotonic_ns()
            self.display.mouse(1, False)

    def click_ready(self, state, latest):
        # 弹窗首帧可能仍在重排。目标与活动窗口须一致，允许悬停状态改变。
        if (not state["active"] or not latest or not latest["active"] or state["window"] != latest["window"]
                or state["page"] != latest["page"]):
            return False
        target = self.next_click
        obj = latest["objects"].get(target)
        before = state["objects"].get(target)
        if not obj or not before or "disabled" in obj["states"] or "disabled" in before["states"]:
            return False
        if any(before.get(k) != obj.get(k) for k in ("rect", "clip", "hit", "popupOwner")):
            return False
        return unambiguous_button(state, target, self.manifest) and unambiguous_button(latest, target, self.manifest)

    def send(self, step, state):
        action, target = step["action"], step.get("target")
        if action == "leave-tooltip":
            # GTK 的工具提示有自己的 X 窗口。只在原窗口仍匹配时移往先前可见的只读框。
            owner = self.history["close"]
            if "tooltip" not in state["objects"] or not self.display.sync(owner["window"]):
                raise ValueError("提示已消失或所属主窗口不可用")
            point = self.display.move_to(owner["objects"][target], owner["window"])
            return {"owner": self.display.xid, "pointPx": point}
        if target:
            obj = state["objects"].get(target)
            if obj is None or ("disabled" in obj["states"] and action != "release-at"):
                raise ValueError(f"目标 {target} 不可见或已禁用")
            hit_point(obj, state["window"])
        if action == "click" and "atMs" in step:
            return self.timed_click(target, state)
        if action == "click" and self.next_click:
            frame = self.report["steps"][-1]

            if not self.click_ready(frame["state"], state):
                raise RuntimeError(f"移动前目标 {target} 的命中区已改变")

            def verify_click():
                origin = self.display.origin
                latest = self.read()
                if (self.display.origin != origin or self.display.xid != frame["xid"]
                        or not self.click_ready(state, latest)):
                    raise RuntimeError(f"按下前目标 {target} 的命中区已改变")

            return {"pointPx": self.display.pointer(step, state, before_press=verify_click)}
        if action == "drag":
            return journeys.drag(self.display, state, target, step["vector"])
        if action == "activate":
            # 部分原生表格单击仅切换选中行，激活动作需要双击。
            gesture = "double-click" if state["framework"] in ("gtk4", "libadwaita", "qt5", "qt6") else "click"
            return {"gesture": gesture, "pointPx": self.display.pointer(dict(step, action=gesture), state)}
        if action == "day":
            # 在日历左半侧的中间周选择一格，避开标题和初始日期。
            x, y, w, h = obj["rect"]
            pos = self.display.move_to(dict(obj, hit=[x + w * .24, y + h * .60]), state["window"])
            self.display.mouse(1, True)
            time.sleep(.07)
            self.display.mouse(1, False)
            return {"pointPx": pos}
        if action in ("clear", "select-all"):
            if state["focus"] != target:
                raise ValueError("清空操作前输入焦点已变化")
            self.display.key_event("Control_L", True)
            try:
                self.display.key("a")
            finally:
                self.display.key_event("Control_L", False)
            if action == "select-all":
                return {"keys": ["Ctrl+a"]}
            self.display.key("BackSpace")
            return {"keys": ["Ctrl+a", "BackSpace"]}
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
        if target is not None:
            deadline = target + FRAME_NS / 1e9
        # 高负载下会连续收到数个相同的中间偏移，需覆盖滚轮惯性并在读帧后复查。
        scrolling = step.get("action") == "scroll"
        delay = max(.55 if scrolling else .10, step.get("settleMs", 0) / 1000)
        stable, since = None, None
        unmatched = None
        while time.monotonic() < deadline:
            if target and unmatched:
                info = self.state_path.stat()
                if unmatched == (info.st_ino, info.st_mtime_ns):
                    time.sleep(.002)
                    continue
            state = self.read()
            now = time.monotonic()
            if state and reached(step, state, self.history, self.sizes):
                observed = (state["window"], state["focus"], state["values"], state["objects"])
                if stable != observed:
                    stable, since = observed, now
                if scrolling and state["values"].get("scrollMoving"):
                    since = now
                if target is not None or now - since >= delay:
                    if self.record(step, event, state, started, target):
                        return
                    stable, since = None, None
                    continue
            else:
                stable, since = None, None
                unmatched = self.last_file if state else None
            time.sleep(.002 if target else .015)
        if target:
            event["missedNs"] = time.monotonic_ns()
        label = "错过采样时点" if target else "窗口或预期状态超时"
        raise TimeoutError(f'{step["id"]} {label}，预期 {step["expect"]}，取样 {step["sample"]}')

    def record(self, step, event, state, started, target):
        # 先核对状态与活动样式，再取帧。复用首帧已经核对的映射，取帧后再查一次。
        theme = self.report["environment"]["theme"]
        if not self.history:
            self.mapped = mapped_files(self.process.pid)
        verify_load(self.options, theme, state, self.mapped)
        if target is not None:
            # 反馈已到时先完成窗口和插件核实，留出读帧时点。快照有更新就重验，
            # 不用旧状态取图，也不在截止前反复查询整棵 X 窗口树。
            target_ns = event["completedNs"] + step["atMs"] * 1_000_000
            while True:
                remaining = target_ns - time.monotonic_ns()
                if remaining > 0:
                    time.sleep(min(.004, remaining / 1e9))
                info = self.state_path.stat()
                if (info.st_ino, info.st_mtime_ns) != self.last_file:
                    return False
                if remaining <= 4_000_000:
                    break
        else:
            target_ns = None
        instant = timestamp()
        moment = time.monotonic()
        try:
            surface = self.display.capture_frame(target_ns=target_ns)
        except TimeoutError:
            event["missedNs"] = self.display.request_ns
            raise
        captured = time.monotonic()
        if target is not None:
            moment = self.display.request_ns / 1e9
        load = verify_load(self.options, theme, state, mapped_files(self.process.pid))
        path = self.output / f'{len(self.history):02}-{step["id"]}.png'
        origin, size, xid = self.display.origin, self.display.size, self.display.xid
        encoded = None
        scrolling = step.get("action") == "scroll"
        if scrolling or (target is None and self.next_click):
            # 编码期间滚动或布局仍可能变化。写盘后复查，失效时整帧重采。
            encoded = self.encode(surface, path)
            latest = self.read()
            if scrolling and (not latest or latest["values"].get("scrollMoving")
                              or latest["values"].get("scroll") != state["values"].get("scroll")):
                path.unlink()
                return False
            if self.next_click and (self.display.xid != xid or self.display.origin != origin
                                    or not self.click_ready(state, latest)):
                path.unlink()
                return False
        evidence = dict(run=self.report["run"], build=self.report["build"],
                        framework=state["framework"], layout=state["layout"], page=state["page"],
                        scenario=self.options["scenario"], step=step["id"], timestamp=instant, load=load,
                        state=state, originPx=origin, sizePx=size, screenshot=path.name, xid=xid,
                        input=event, elapsedMs=round((moment - self.start) * 1000, 3),
                        responseMs=round((moment - started) * 1000, 3), captureMs=round((captured - moment) * 1000, 3))
        if encoded is not None:
            evidence["encodeMs"] = encoded
        if target is not None:
            evidence["requestNs"] = self.display.request_ns
            evidence["responseMs"] = round((self.display.request_ns - event["completedNs"]) / 1e6, 3)
        self.history[step["id"]] = state
        # 悬停、按下和移出释放之间不编码或写盘，避免提示窗抢先弹出或拖长按住时间。
        self.pending_frames.append((surface, path, evidence))
        if not self.defer:
            self.flush()
        return True

    @staticmethod
    def encode(surface, path):
        start = time.monotonic_ns()
        surface.write_to_png(str(path))
        return round((time.monotonic_ns() - start) / 1e6, 3)

    def flush(self):
        while self.pending_frames:
            surface, path, evidence = self.pending_frames.popleft()
            if "encodeMs" not in evidence:
                evidence["encodeMs"] = self.encode(surface, path)
            evidence["sha256"] = sha256(path.read_bytes()).hexdigest()
            self.report["steps"].append(evidence)
            write(self.output / "result.json", self.report)

    def begin(self, previous, step, state):
        passive = step["action"] == "wait" and "target" not in step
        if not state:
            raise RuntimeError(f'{step["id"]} 输入前窗口不可用')
        event = dict(action=step["action"], target=step.get("target"), beforeSeq=state["seq"],
                     attemptedAt=timestamp(), dispatched=False)
        if not reached(previous, state, self.history, self.sizes):
            # 等待本身不发送输入。只接受同窗同页中从已取到的上一步自然进入指定结果。
            earlier = self.history[previous["id"]]
            if not (passive and state["window"] == earlier["window"] and state["page"] == earlier["page"]
                    and state["seq"] > earlier["seq"] and reached(step, state, self.history, self.sizes)):
                raise RuntimeError(f'{step["id"]} 输入前状态已改变，上一结果为 {previous["id"]}')
            event["alreadyReached"] = True
        return event

    def run(self, scenario):
        steps = scenario["steps"]

        def next_click(index):
            if index < len(steps) and steps[index]["action"] == "click" and "atMs" not in steps[index]:
                return steps[index]["target"]

        self.next_click = next_click(0)
        previous = {"id": "ready", "expect": scenario["before"], "sample": []}
        self.active = previous
        self.collect(previous, {}, self.start)
        for index, step in enumerate(steps):
            self.active = step
            state = self.read()
            event = self.begin(previous, step, state)
            event["beforeXid"] = self.display.xid
            self.report["pendingInput"] = event
            details = self.send(step, state)
            completed = time.monotonic_ns()
            event.update(details, dispatched=True, completedNs=completed)
            following = steps[index + 1]["action"] if index + 1 < len(steps) else None
            self.defer = following in ("wait", "release-at") or (
                step["action"] == "hover" and following == "press")
            self.next_click = next_click(index + 1) if "atMs" not in step and not self.display.held else None
            self.collect(step, event, completed / 1e9)
            self.report.pop("pendingInput")
            if self.options.get("navigationProbe") and step["id"] == "network":
                from .navigation import probe
                probe(self)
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
    # 导航连续落点可能被 QSaveFile 在慢磁盘上的同步刷写阻塞。
    # 在此会话的私有运行目录内原子交换快照，退出后原样归档最后一份。
    state_path = output / "state.json"
    if options.get("navigationProbe"):
        state_path = Path(env["XDG_RUNTIME_DIR"]) / "workspace-state.json"
        report["stateTransport"] = "private-runtime"
    cmd = [WORKSPACE / FRONTENDS[framework] / "run", "--framework", framework,
           "--layout", options["layout"], "--page", scenario["start"],
           "--data", data, "--state", state_path]
    with subprocess.Popen(cmd, env=env) as process:
        display = None
        try:
            display = Display(process, options["scale"])
            driver = Driver(process, display, output, report, manifest, sizes)
            driver.state_path = state_path
            report.update(pid=process.pid, topLevelMoves=display.moves)
            try:
                driver.run(scenario)
            except Exception:
                driver.failure()
                raise
            finally:
                driver.flush()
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
    report = dict(version=1, timingVersion=1, run=uuid4().hex, options=options, start=timestamp(), complete=False, steps=[])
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
