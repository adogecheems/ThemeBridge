# SPDX-License-Identifier: GPL-3.0-or-later
"""在受测工作树中重采指定矩阵案。只为普通帧增加绘制就绪检查。"""
import argparse
from hashlib import sha256
from math import ceil, floor
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import cairo

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path.cwd()))

from tools.visual.workspace import matrix
from tools.visual.workspace.replay import journeys, worker
from tools.visual.workspace.replay.session import ROOT, private_desktop, write
from tools.visual.workspace.spec.validate import load_manifest, read_json, require

SCRIPT = Path(__file__).resolve()
SOURCE = SCRIPT.read_bytes()
STABLE_MS = 280
GAP_MS = 80


def controller():
    return dict(version=2, script=SCRIPT.name, sha256=sha256(SOURCE).hexdigest())


def digest(path):
    require(path.is_file() and not path.is_symlink(), str(path), "需要原始文件")
    return sha256(path.read_bytes()).hexdigest()


def selected(root, keys):
    plan = matrix.read_plan(root)
    require(plan["filters"] in ({"matrix": "all"}, {"matrix": "journeys"}), "需要完整矩阵计划")
    require(keys and len(keys) == len(set(keys)) and set(keys) <= plan["cases"].keys(), "案号缺失、重复或越界")
    return {key: plan["cases"][key] for key in keys}


def check_plan(dest, case, *, live=False):
    root = dest.parents[5]
    key = matrix.case_key(case)
    require(dest.resolve() == dest.absolute() and root.is_relative_to(ROOT/"build")
            and dest.parent == root/"cases"/key, "输出路径与受测树或计划不符")
    plan = matrix.read_plan(root)
    require(plan["filters"] in ({"matrix": "all"}, {"matrix": "journeys"})
            and case == plan["cases"].get(key), "请求与完整原计划不符")
    stamp = read_json(root/"build.json")
    if live:
        require(ROOT == Path.cwd() and stamp["commit"] and
                matrix.identity(plan["cases"].values()) == stamp,
                "受测提交、样例或构建指纹变化")
    return stamp


def provenance(dest, case, stamp):
    root = dest.parents[5]
    return dict(controller(), key=matrix.case_key(case), attempt=dest.name, commit=stamp["commit"],
                planSha256=digest(root/"plan.json"), buildSha256=digest(root/"build.json"),
                requestSha256=digest(dest/"request.json"))


def check_files(dest, case, stamp):
    require(not any(p.is_symlink() for p in dest.iterdir()), "证据不能使用链接")
    identity = provenance(dest, case, stamp)
    require(digest(dest/SCRIPT.name) == identity["sha256"] == digest(SCRIPT)
            and read_json(dest/"controller.json") == identity, "驱动原文、计划或请求已改变")
    return identity


def ordinary(step, deferred):
    # 定时、仍按住、等待异步变化和紧接等待的过渡帧全部由原驱动采集。
    return (not deferred and "atMs" not in step
            and step.get("action") not in ("press", "release-at", "wait"))


def ready(scenario, step, state, previous):
    """仅在原 reached 已通过后检查控件是否完成了相应的变化。"""
    name = step["id"]
    objects, values = state["objects"], state["values"]
    if scenario == "columns" and name in ("clear", "none"):
        rows = journeys.visible_rows(state)
        return len(rows) >= 2 if name == "clear" else not rows
    if scenario == "form-draft" and name == "invalid":
        if "path" not in objects:
            return False
        _, y, _, height = objects["path"]["rect"]
        return objects["invalid"]["rect"][1] >= y + height
    if scenario == "edit-draft" and name == "write":
        old = previous["values"]
        start, end = sorted(old["selection"])
        return values["text"] == old["text"][:start] + step["text"] + old["text"][end:]
    if name in ("apply", "cancel", "dismiss", "escape") and state["page"] == "transfers":
        return bool(journeys.visible_rows(state)) and "list" in objects
    return True


def regions(scenario, name):
    if (scenario, name) in (("columns", "none"), ("columns", "clear"), ("handoff", "filter")):
        return ("search", "list")
    if scenario == "columns" and name in ("sort", "reverse", "drag"):
        return ("list",)
    if (scenario, name) in (("columns", "select"), ("handoff", "first"), ("transfer-actions", "select")):
        return ("row.t01",)
    if (scenario, name) == ("handoff", "multi"):
        return ("row.t03",)
    if (scenario, name) in (("handoff", "edit"), ("settings", "modify"), ("form-draft", "toggle"),
                            ("form-draft", "change")):
        return ("notify",)
    if (scenario, name) == ("form-draft", "mode"):
        return ("manual",)
    if (scenario, name) in (("device-actions", "disable"), ("device-actions", "enable"), ("device-pair", "toggle")):
        return ("share",)
    if (scenario, name) == ("panels", "search"):
        return ("search",)
    if scenario == "form-draft" and name in ("clear", "fix", "invalid"):
        return ("invalid" if name == "invalid" else "path",)
    if (scenario, name) == ("edit-draft", "write"):
        return ("body",)
    if name in ("apply", "cancel", "dismiss", "escape"):
        return (None,)
    return ()


def changed(before, after, state, part):
    """同一位置须出现超过光标宽度的实际像素变化，排除插入符闪烁。"""
    w, h = after.get_width(), after.get_height()
    if (before.get_width(), before.get_height()) != (w, h):
        return True
    scale = state["window"]["scale"]
    x1, y1, x2, y2 = 0, 0, w, h
    if part:
        obj = state["objects"][part]
        x, y, width, height = obj.get("clip", obj["rect"])
        x1, y1 = max(0, ceil(x*scale)), max(0, ceil(y*scale))
        x2, y2 = min(w, floor((x+width)*scale)), min(h, floor((y+height)*scale))
    left, right = before.get_data(), after.get_data()
    columns = set()
    for y in range(y1, y2):
        offset = y * before.get_stride()
        start, end = offset + x1*4, offset + x2*4
        a, b = bytes(left[start:end]), bytes(right[start:end])
        if a != b:
            for i in range(0, len(a), 4):
                if a[i:i+3] != b[i:i+3]:
                    columns.add(i)
                    if len(columns) > 3 * scale:
                        return True
    return False


def rgb_digest(surface):
    # X11 和 PNG 解码后的 RGB24 填充字节不一定相同，按本机字节序清零再核对。
    data = bytearray(surface.get_data())
    alpha = 3 if sys.byteorder == "little" else 0
    data[alpha::4] = bytes(len(data)//4)
    return sha256(data).hexdigest()


def image(dest, item):
    return cairo.ImageSurface.create_from_png(str(dest/item["screenshot"]))


# columns 只在默认浅色、1 倍、左到右的完整计划中运行。以同一窗口拖动后的
# 名称列为参照，去掉斑马纹与选中背景，比较文字前 152 像素的深色笔画。
_INK = bytes([1]*128 + [0]*128)
_LINE_BITS = 152 * 8


def row_mask(surface, state, key):
    obj = state["objects"][key]
    x, y, width, height = obj["rect"]
    left, top = round(x)+4, round(y+height/2)-10
    for a, b, w, h in (obj["rect"], obj.get("clip", obj["rect"]), state["objects"]["list"]["rect"],
                       (0, 0, surface.get_width(), surface.get_height())):
        if left < a or top < b or left+152 > a+w or top+20 > b+h:
            return None
    stride = surface.get_stride()
    pixels = surface.get_data()
    green = 1 if sys.byteorder == "little" else 2
    lines = []
    for i in range(top, top+20):
        start = stride*i + 4*left + green
        lines.append(bytes(pixels[start:start+4*152:4]))
    return int.from_bytes(b"".join(lines).translate(_INK), "big")


def matching_ink(reference, actual):
    # 行高取整或焦点框可能带来两像素的垂直变化。按差异与并集的比例复核，
    # 允许少量抗锯齿和选中颜色变化，排除空白区和整块暗色背景。
    if any(not 32 <= mask.bit_count() <= 1520 for mask in (reference, actual)):
        return False
    for delta in range(-2, 3):
        shift = _LINE_BITS * delta
        aligned = actual << shift if shift >= 0 else actual >> -shift
        if (reference ^ aligned).bit_count() * 4 <= (reference | aligned).bit_count():
            return True
    return False


def sorted_rows(name, baseline, reference, state, surface):
    # 框架可能因选中行自动滚动。核对可见片段顺序和最先能完整比较的两行。
    rows = journeys.visible_rows(state)
    order = journeys.NAME_ORDER if name == "sort" else journeys.NAME_ORDER[::-1]
    if not rows or rows[0] not in order or state["window"]["scale"] != 1:
        return False
    start = order.index(rows[0])
    if tuple(rows) != order[start:start+len(rows)]:
        return False
    common = set(journeys.visible_rows(baseline))
    matched = 0
    for key in rows:
        if key not in common:
            continue
        a, b = row_mask(reference, baseline, key), row_mask(surface, state, key)
        if a is None or b is None:
            continue
        if not matching_ink(a, b):
            return False
        matched += 1
        if matched == 2:
            return True
    return False


def paint_check(dest, frames, scenario, name, state):
    parts = regions(scenario, name)
    if not parts:
        return lambda surface: True
    previous = frames[-1]
    before = image(dest, previous)
    sorting = scenario == "columns" and name in ("sort", "reverse", "clear")
    if sorting:
        drag = next(frame for frame in frames if frame["step"] == "drag")
        reference = before if drag == previous else image(dest, drag)

    def check(surface):
        if any(part and part not in state["objects"] for part in parts):
            return False
        if not all(changed(before, surface, state, part) for part in parts):
            return False
        return not sorting or sorted_rows(name, drag["state"], reference, state, surface)

    return check


class Unsettled(Exception):
    """在原截止时间内继续观察同一次输入。"""


class Display(worker.Display):
    check = None

    def capture_frame(self, *, target_ns=None):
        surface = super().capture_frame(target_ns=target_ns)
        if self.check:
            self.check(surface)
        return surface


class Driver(worker.Driver):
    def run(self, scenario):
        self.report.update(controller=read_json(self.output/"controller.json"), settled={})
        super().run(scenario)

    def collect(self, step, event, started):
        if ordinary(step, self.defer):
            step = dict(step, settleMs=max(step.get("settleMs", 0), STABLE_MS))
        super().collect(step, event, started)

    def record(self, step, event, state, started, target):
        if not ordinary(step, self.defer):
            return super().record(step, event, state, started, target)
        name, scenario = step["id"], self.options["scenario"]
        previous = self.report["steps"][-1] if self.report["steps"] else None
        if not ready(scenario, step, state, previous and previous["state"]):
            return False
        painted = paint_check(self.output, self.report["steps"], scenario, name, state)
        display = self.display
        xid, origin = display.xid, display.origin

        def same():
            return self.read() == state and display.xid == xid and display.origin == origin

        if not same():
            return False
        first = display.capture_frame()
        first_ns = display.request_ns
        time.sleep(GAP_MS / 1000)
        if not same():
            return False

        def check(surface):
            if (not same() or bytes(first.get_data()) != bytes(surface.get_data())
                    or not painted(surface)):
                raise Unsettled
            self.report["settled"][name] = dict(firstNs=first_ns, lastNs=display.request_ns,
                                                seq=state["seq"], firstRgbSha256=rgb_digest(first))

        # 原记录器仍负责实际截图、加载复核、编码和取证。第二帧变化则放弃这一对，绝不重发操作。
        display.check = check
        try:
            if not super().record(step, event, state, started, target):
                return False
        except Unsettled:
            return False
        finally:
            display.check = None
        return True


def verify_steps(dest, report):
    case = report["options"]
    scenario = worker.scenario_for(load_manifest(), case)
    steps = [dict(id="ready"), *scenario["steps"]]
    expected = set()
    previous = None
    for index, (step, item) in enumerate(zip(steps, report["steps"], strict=True)):
        name = step["id"]
        deferred = index+1 < len(steps) and steps[index+1]["action"] in ("wait", "release-at")
        event = item["input"]
        if index:
            require(type(event["completedNs"]) is int and event["completedNs"] > 0, name, "输入时间无效")
            if step["action"] in ("type", "key"):
                require(event.get("keys") == step.get("text", step.get("key")), name, "实际按键不符")
        if ordinary(step, deferred):
            expected.add(name)
            mark = report["settled"][name]
            first, last = mark["firstNs"], mark["lastNs"]
            state = item["state"]
            surface = image(dest, item)
            require(type(first) is type(last) is int and 0 < first <= last - GAP_MS * 1_000_000
                    and (not index or first >= event["completedNs"] + STABLE_MS * 1_000_000)
                    and mark["seq"] == state["seq"] and mark["firstRgbSha256"] == rgb_digest(surface),
                    name, "连续两帧时点、状态或图像不符")
            require(ready(case["scenario"], step, state, previous and previous["state"])
                    and paint_check(dest, report["steps"][:index], case["scenario"], name, state)(surface),
                    name, "状态或实际绘制未就绪")
        previous = item
    require(set(report["settled"]) == expected, "补采的普通帧范围不符")


def verify_case(dest, case, stamp):
    dest = Path(dest).absolute()
    require(check_plan(dest, case) == stamp, "受测构建与原计划不符")
    identity = check_files(dest, case, stamp)
    report = matrix.verify_case(dest, case, stamp)
    require(report["controller"] == identity and report["timingVersion"] == 1, "报告与驱动不符")
    require(read_json(dest/"exit.json") == dict(status=0, resultSha256=digest(dest/"result.json"),
                                                run=report["run"]), "子进程退出或结果摘要异常")
    verify_steps(dest, report)
    return report


def execute(dest, timeout):
    with private_desktop() as (env, prefix), (dest/"session.log").open("xb") as log:
        cmd = [*prefix, sys.executable, "-I", "-B", SCRIPT, "--child", dest]
        with subprocess.Popen(cmd, env=env, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                              start_new_session=True) as process:
            try:
                return process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
                raise


def next_attempt(root, key):
    attempts = matrix.attempt_paths(root, key)
    require(attempts, key, "补采需要保留原轮")
    return attempts[-1].with_name(f"run-{int(attempts[-1].name[4:])+1}")


def run_case(case, dest, *, timeout=150):
    dest = Path(dest).absolute()
    stamp = check_plan(dest, case, live=True)
    require(dest == next_attempt(dest.parents[5], matrix.case_key(case)), "只能续采下一轮")
    dest.mkdir()
    try:
        write(dest/"request.json", case)
        (dest/SCRIPT.name).write_bytes(SOURCE)
        write(dest/"controller.json", provenance(dest, case, stamp))
        status = execute(dest, timeout)
        result = read_json(dest/"result.json")
        write(dest/"exit.json", dict(status=status, resultSha256=digest(dest/"result.json"), run=result["run"]))
        require(status == 0, str(dest), result.get("error", "子进程退出异常"))
        require(check_plan(dest, case, live=True) == stamp, "补采前后构建变化")
        return verify_case(dest, case, stamp)
    except Exception as error:
        write(dest.with_name(dest.name+"-error.json"), dict(error=str(error)))
        raise


def child(dest):
    require(os.getenv("DBUS_SYSTEM_BUS_ADDRESS") == "disabled:" and os.getenv("GSETTINGS_BACKEND") == "keyfile"
            and Path.home().name.startswith("tb-workspace-"), "需要隔离会话")
    case = read_json(dest/"request.json")
    check_files(dest, case, check_plan(dest, case, live=True))
    require(set(p.name for p in dest.iterdir()) == {"request.json", SCRIPT.name, "controller.json", "session.log"},
            "只允许在新轮目录启动")
    worker.Driver, worker.Display = Driver, Display
    return worker.main(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("keys", nargs="*")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    mode.add_argument("--run", action="store_true", help="在受测树续采给定案号的下一轮")
    mode.add_argument("--audit", action="store_true", help="只读复核给定案号的末轮")
    args = parser.parse_args()
    root = args.folder.absolute()
    if args.child:
        return child(root)
    for key, case in selected(root, args.keys).items():
        if args.run:
            dest = next_attempt(root, key)
            result = run_case(case, dest)
        else:
            dest = matrix.attempt_paths(root, key)[-1]
            result = verify_case(dest, case, read_json(root/"build.json"))
        print(key, dest.name, len(result["steps"]), "帧复核通过", flush=True)


if __name__ == "__main__":
    sys.exit(main())
