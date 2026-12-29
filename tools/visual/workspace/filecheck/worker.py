# SPDX-License-Identifier: GPL-3.0-or-later
"""只在独立显示中驱动实际文件页。"""
import ctypes as c
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback
from uuid import uuid4

from ..replay.worker import Driver, Display, configure, prepare_display, timestamp
from ..replay.session import FRONTENDS, WORKSPACE, fingerprint, write
from ..spec import validate
from .plan import arrived, drag_path, expected, sample, scenario


def pointer(display):
    root, child, mask = c.c_ulong(), c.c_ulong(), c.c_uint()
    x, y, wx, wy = (c.c_int() for _ in range(4))
    if not display.x.XQueryPointer(display.display, display.root, c.byref(root), c.byref(child),
                                   c.byref(x), c.byref(y), c.byref(wx), c.byref(wy), c.byref(mask)):
        raise RuntimeError("无法读取真实指针")
    return [x.value, y.value, bool(mask.value & 256)]


class FileDriver(Driver):
    def record(self, step, event, state, started, target):
        # 编辑器隐藏时文字和行高可能在不同帧更新。等重排后才记录并起拖。
        if step["id"] == "commit" and time.monotonic() - started < .65:
            return False
        if not arrived(step["id"], state, self.wanted):
            return False
        return super().record(step, event, state, started, target)

    def begin(self, previous, step, state):
        event = super().begin(previous, step, state)
        if not arrived(previous["id"], state, self.wanted):
            raise RuntimeError(f'{step["id"]} 输入前目录或选区变化')
        event.update(before=state, originPx=self.display.origin)
        return event

    def send(self, step, state):
        target = step["target"]
        if step["action"] == "replace":
            if state["focus"] != target:
                raise RuntimeError("行内编辑未获得焦点")
            self.display.key_event("Control_L", True)
            try:
                self.display.key("a")
            finally:
                self.display.key_event("Control_L", False)
            for char in step["text"]:
                self.display.key(char)
            return {"keys": ["Ctrl+a", step["text"]]}
        if step["action"] != "drag":
            return super().send(step, state)
        obj, window = state["objects"][target], state["window"]
        if target == "scrollbar":
            x, y, width, height = obj["rect"]
            start = dict(obj, hit=[x + width / 2, y + height * state["values"]["fileThumb"]])
            finish = dict(obj, hit=[x + width / 2, y + height - 1])
        else:
            start, finish = obj, state["objects"][step["dest"]]
        display = self.display
        end = display.move_to(finish, window)
        pos = display.move_to(start, window)
        time.sleep(.12)
        display.mouse(1, True)
        event = self.report["pendingInput"]
        trace = event["trace"] = []
        event.update(pointPx=pos, dropPx=end, dest=step.get("dest"))
        try:
            trace.append(pointer(display))
            if trace[0] != [*pos, True]:
                raise RuntimeError("未在起点按下")
            time.sleep(.18)
            for i, point in enumerate(drag_path(pos, end, target != "scrollbar"), 1):
                if not display.input.XTestFakeMotionEvent(display.display, 0, *point, 0):
                    raise RuntimeError("拖动事件未发送")
                trace.append(pointer(display))
                if trace[-1] != [*point, True]:
                    raise RuntimeError("按住状态或实际路径不符")
                if i == 4 and target != "scrollbar" and "fileDragging" in state["values"]:
                    # 拖放期间可有独立图标窗口。此时只读同一进程的业务快照。
                    deadline = time.monotonic() + 3
                    while time.monotonic() < deadline:
                        current = validate.read_json(self.state_path)
                        if (current["pid"] == state["pid"] and current["seq"] > state["seq"]
                                and current["values"]["fileDragging"] == target.removeprefix("file.")):
                            event["dragBegin"] = current
                            break
                        time.sleep(.04)
                    else:
                        raise RuntimeError("未收到原生拖放开始信号")
                # 横向起拖时给工具包处理每次移动的时间，避免合并成一次跨行位移。
                time.sleep(.11 if target != "scrollbar" and i < 5 else .055)
            time.sleep(.4)
        finally:
            display.mouse(1, False)
        trace.append(pointer(display))
        if trace[-1] != [*end, False]:
            raise RuntimeError("未在目标上释放")
        return {}


def execute(output, report):
    options = report["options"]
    env, build, environment = configure(options)
    environment["screenPx"] = prepare_display()
    build["filemodel"] = sha256((WORKSPACE / "filemodel.py").read_bytes()).hexdigest()
    for folder in ("filecheck", "replay"):
        build[folder] = fingerprint(WORKSPACE / folder)
    report.update(build=build, environment=environment)
    data = sample()
    write(output / "data.json", data)
    shutil.copyfile(WORKSPACE / "spec/manifest.json", output / "manifest.json")
    manifest = validate.load_manifest(output / "manifest.json")
    framework = options["framework"]
    command = [WORKSPACE / FRONTENDS[framework] / "run", "--framework", framework,
               "--layout", options["layout"], "--page", "files",
               "--data", output / "data.json", "--state", output / "state.json"]
    with subprocess.Popen(command, env=env) as process:
        display = None
        try:
            display = Display(process, options["scale"])
            driver = FileDriver(process, display, output, report, manifest, data["window"])
            driver.wanted = expected()
            report.update(pid=process.pid, topLevelMoves=display.moves)
            try:
                driver.run(scenario())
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


def main(output):
    options = validate.read_json(output / "request.json")
    report = dict(version=1, run=uuid4().hex, options=options, complete=False, start=timestamp(), steps=[])
    try:
        execute(output, report)
        report["complete"] = True
    except Exception as error:
        report["error"] = str(error) or type(error).__name__
        traceback.print_exc()
    report["end"] = timestamp()
    write(output / "result.json", report)
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
