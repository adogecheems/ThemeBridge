# SPDX-License-Identifier: GPL-3.0-or-later
"""复核原图和实测状态，只有可复查的步骤序列才能证明交互。"""
from hashlib import sha256
import math
from types import SimpleNamespace

import cairo

from ..replay.display import hit_point
from ..replay.launch import verify_load
from ..replay.session import ROOT, WORKSPACE
from ..replay.worker import check_identity
from ..spec.validate import load_manifest, read_json, require, validate_state
from .routes import PICTURES, directory, trigger

STATIC = {"normal", "disabled", "readonly", "partial", "selected", "loading"}
TARGETED = {"hover", "press", "click", "right-click", "scroll", "double-click"}
# 有意触发的应用错误，要求实际点击、反馈值及提示控件三者同时成立。
EXPECTED = {"failure": ("load", "error", "failed"), "denied": ("file.private", "error", "denied"),
            "timeout": ("pair", "deviceStatus", "timeout"), "invalid": ("apply", "draftPath", "")}
ACTIONS = TARGETED | {"activate", "deactivate", "key", "escape", "select-all", "tab", "wait", "small",
                      "observe", "leave-tooltip", "neutral", "outside", "drag", "release"}


def visible(state, key):
    obj = state["objects"].get(key)
    if not obj:
        return False
    try:
        hit_point(obj, state["window"])
    except ValueError:
        return False
    return True


def contains(frame, key, point):
    state = frame["state"]
    obj = state["objects"][key]
    logical = [(a-b)/state["window"]["scale"] for a, b in zip(point, frame["originPx"])]
    try:
        hit_point(dict(obj, hit=logical), state["window"])
    except ValueError:
        return False
    return True


def flags(state, key):
    return set(state["objects"].get(key, {}).get("states", ()))


def activation(frames, index, source):
    """文件夹激活序列。回车只有在已双击同一行且尚未打开时才算重试。"""
    event = frames[index]["input"]
    if event.get("target") != source:
        return []
    start = index
    if event["action"] == "key" and event.get("key") == "Return" and index >= 2:
        start -= 1
        prior = frames[start]
        if (prior["state"]["focus"] != source or not prior["state"]["active"]
                or directory(prior["state"]) != "home" or prior["state"]["values"].get("error") == "denied"
                or prior["xid"] != frames[index]["xid"]):
            return []
    first = frames[start]["input"]
    if (first["action"] != "double-click" or first.get("target") != source
            or directory(frames[start-1]["state"]) != "home"):
        return []
    return list(range(start-1, index+1))


def expected_error(frames, key, steps):
    if not steps or key not in EXPECTED:
        return steps
    trigger, field, value = EXPECTED[key]
    if frames[steps[-1]]["state"]["values"].get(field) != value:
        return []
    for index in range(steps[-1], 0, -1):
        event = frames[index]["input"]
        if key == "denied":
            sequence = activation(frames, index, trigger)
            if not sequence:
                continue
            if (any(visible(frames[i]["state"], key) or frames[i]["state"]["values"].get("error") == "denied"
                    for i in sequence[:-1]) or any(directory(item["state"]) != "home" or not visible(item["state"], key)
                    or item["state"]["values"].get("error") != "denied" for item in frames[index:steps[-1]+1])):
                return []
            return sorted({*sequence, *steps})
        if event["action"] == "click" and event["target"] == trigger:
            if not visible(frames[index-1]["state"], key):
                return sorted({index-1, index, *steps})
            return []
    return []


def tip_proof(frames):
    for index in range(1, len(frames)-1):
        old, tip, left = frames[index-1:index+2]
        base = old["state"]
        event = tip["input"]
        action, source = trigger("tooltip", base["framework"])
        leave = left["input"]
        if base["framework"] not in ("quick", "kirigami") and tip["xid"] == old["xid"]:
            # 单独顶层被遮挡时，父窗口截图里只留下黑块。
            continue
        if (event["action"] == action and event.get("target") == source and event.get("reveals") == "tooltip"
                and leave["action"] == "leave-tooltip" and leave["target"] == "readonly"
                and leave["owner"] == old["xid"] == left["xid"]
                and visible(base, source) and visible(base, "readonly") and visible(left["state"], "readonly")
                and "tooltip" not in base["objects"] and "tooltip" not in left["state"]["objects"]
                and visible(tip["state"], "tooltip") and "normal" in flags(tip["state"], "tooltip")
                and type(base["values"].get("activations")) is int
                and all(f["state"]["active"] and f["state"]["page"] == "controls" and not f["held"]
                        and f["state"]["values"].get("activations") == base["values"]["activations"]
                        for f in (old, tip, left))):
            return [index-1, index, index+1]
    return []


def proof(frames, key, flag):
    """按实际入口复核动态对象，展开树中原本可见的复选框可独立操作。"""
    if key == "tooltip":
        tip = tip_proof(frames)
        if flag == "normal" or not tip:
            return tip
        inactive = state_proof(frames, key, flag)
        if not inactive or inactive[0] <= tip[-1]:
            return []
        shown = frames[inactive[0]]
        action, source = trigger(key, shown["state"]["framework"])
        if (shown["input"].get("action") != action or shown["input"].get("target") != source
                or shown["input"].get("reveals") != key):
            return []
        return sorted({*tip, inactive[0]-1, *inactive})
    steps = state_proof(frames, key, flag)
    if not steps or key not in PICTURES:
        return steps
    if key == "fileCheck.lake" and visible(frames[0]["state"], key):
        return steps
    last = steps[-1]
    for i in range(last, 0, -1):
        item = frames[i]
        if directory(item["state"]) != "photos":
            break
        sequence = activation(frames, i, "file.photos")
        if sequence and visible(item["state"], "file.lake"):
            return sorted({*sequence, *steps})
    return []


def drag_proof(frames, index, key):
    """按下、拖动、释放之间只允许指针和抓取状态不变的被动观察。"""
    start, end = index-1, index+1
    while start > 0 and frames[start]["input"]["action"] == "observe":
        start -= 1
    while end < len(frames) and frames[end]["input"]["action"] == "observe":
        end += 1
    if start < 1 or end >= len(frames):
        return []
    base, down, drag, up = (frames[j] for j in (start-1, start, index, end))
    if base["held"] or up["held"]:
        return []
    for frame, action in ((down, "press"), (drag, "drag"), (up, "release")):
        event = frame["input"]
        if (event["action"] != action or event.get("target") != key or event.get("dispatched") is not True
                or event["pointPx"] != frame["pointerPx"]):
            return []
    if (down["pointerPx"] == drag["pointerPx"] or drag["pointerPx"] != up["pointerPx"]
            or not contains(base, key, down["pointerPx"])):
        return []
    for j in range(start-1, end+1):
        frame = frames[j]
        state = frame["state"]
        if (frame["xid"] != base["xid"] or state["page"] != base["state"]["page"]
                or not state["active"] or not visible(state, key) or "disabled" in flags(state, key)):
            return []
        if start <= j < end:
            expected = down if j < index else drag
            if not frame["held"] or frame["pointerPx"] != expected["pointerPx"]:
                return []
            if j not in (start, index) and frame["input"].get("dispatched") is not False:
                return []
    # 与移动前最后一帧比较。按下本身或等待期间发生的变化不能算作拖动。
    old, new = frames[index-1]["state"], drag["state"]
    field = {"volume": "draftVolume", "connections": "draftConnections"}.get(key, key)
    if ("drag" in flags(new, key) - flags(old, key)
            or old["objects"][key]["rect"] != new["objects"][key]["rect"]
            or field in old["values"] and field in new["values"] and old["values"][field] != new["values"][field]):
        return list(range(start-1, end+1))
    return []


def state_proof(frames, key, flag):
    """返回证据帧下标。静态状态可直接观察，连续动作不能从末帧倒推。"""
    for i, frame in enumerate(frames):
        state, event = frame["state"], frame["input"]
        action = event["action"]
        now = flags(state, key)
        if flag in STATIC and state["active"] and flag in now and visible(state, key):
            result = expected_error(frames, key, [i])
            if result:
                return result
        if i == 0:
            continue
        before = frames[i-1]
        old = before["state"]
        same = (old["page"], before["xid"]) == (state["page"], frame["xid"])
        if flag == "inactive" and action == "deactivate" and same and old["active"] and not state["active"]:
            if visible(old, key) and visible(state, key) and "inactive" in now and frame["focusXid"] != frame["xid"]:
                result = expected_error(frames, key, [i-1, i])
                if result:
                    return result
        if event.get("target") != key or not (state["active"] and old["active"]):
            continue
        if flag in ("dismiss", "refocus") and action == "escape" and i >= 2:
            base, opened = frames[i-2], before["input"]
            trigger = opened.get("target")
            if (opened["action"] in ("click", "right-click") and opened.get("reveals") == key
                    and base["state"]["active"] and visible(base["state"], trigger) and visible(state, trigger)
                    and visible(old, key) and key not in state["objects"]
                    and key not in base["state"]["objects"] and base["xid"] == frame["xid"]
                    and base["state"]["page"] == state["page"]
                    and (flag == "dismiss" or state["focus"] == trigger)):
                return [i-2, i-1, i]
        if not same or not visible(state, key) or not visible(old, key):
            continue
        previous = flags(old, key)
        if action == "tab" and flag == "focused" and state["focus"] == key and "focused" in now:
            if old["focus"] != key and event.get("tabs", [])[-1:] == [key]:
                return [i-1, i]
        if action in ("hover", "press") and not before["held"] and frame["held"] == (action == "press"):
            actual = "hover" if action == "hover" else "pressed"
            if actual not in now or actual in previous or not contains(frame, key, event["pointPx"]):
                continue
            if flag == actual or (flag == "selected-" + actual and "selected" in previous & now):
                return [i-1, i]
            if (flag == "pointer" and action == "hover" and i >= 2 and old["focus"] == key
                    and before["input"]["action"] == "tab" and before["input"]["target"] == key
                    and "focused" in previous and frames[i-2]["state"]["focus"] != key):
                return [i-2, i-1, i]
        if action == "select-all" and flag == "selection" and old["focus"] == state["focus"] == key:
            if "selection" in now and "selection" not in previous:
                return [i-1, i]
        if action == "drag" and flag == "drag":
            steps = drag_proof(frames, i, key)
            if steps:
                return steps
        if action == "release" and flag == "release-outside" and i >= 3:
            original, down = frames[i-3:i-1]
            if (before["input"]["action"] == "outside" and before["input"]["target"] == key
                    and down["input"]["action"] == "press" and down["input"]["target"] == key
                    and not original["held"] and down["held"] and before["held"] and not frame["held"]
                    and all(f["xid"] == frame["xid"] and f["state"]["active"] and f["state"]["page"] == state["page"]
                            and visible(f["state"], key) for f in (original, down))
                    and "pressed" not in flags(original["state"], key)
                    and contains(down, key, down["input"]["pointPx"])
                    and not contains(original, key, event["pointPx"])
                    and "pressed" in flags(down["state"], key) and "pressed" not in now
                    and before["input"]["pointPx"] == event["pointPx"] and not contains(before, key, event["pointPx"])
                    and original["state"]["values"] == state["values"] and ("selected" in now)
                    == ("selected" in flags(original["state"], key))):
                return [i-3, i-2, i-1, i]
    return []


def inspect_frame(previous, frame, report, manifest):
    state, event, opts = frame["state"], frame["input"], report["options"]
    validate_state(state, manifest)
    check_identity(state, previous["state"] if previous else None, SimpleNamespace(pid=report["pid"]), opts)
    window = state["window"]
    require(type(state["pid"]) is int and state["pid"] > 0 and type(window["xid"]) is int
            and state["pid"] == report["pid"] and window["xid"] == frame["xid"]
            and window["scale"] == opts["scale"] and window["xid"] > 0, "进程或窗口身份错误")
    require(frame["sizePx"] == [round(window[k]*window["scale"]) for k in ("width", "height")], "实测尺寸不符")
    load = verify_load(opts, report["environment"]["theme"], state, {ROOT / p for p in frame["load"]["mapped"]})
    require(load == frame["load"] and load["managed"], "加载证据不符")
    for pair in ("originPx", "pointerPx"):
        require(len(frame[pair]) == 2 and all(type(x) is int for x in frame[pair]), "实际坐标错误")
    require(type(frame["held"]) is bool and frame["requestNs"] >= event["completedNs"] >= event["startedNs"],
            "操作计时不符")
    if not previous:
        require(event["action"] == "ready" and not frame["held"] and state["page"] == opts["page"]
                and state["active"], "起始页不符")
        return
    old = previous["state"]
    action, target = event["action"], event.get("target")
    require(action in ACTIONS and event["beforeSeq"] == old["seq"] and previous["requestNs"] <= event["startedNs"]
            and event["dispatched"] is (action not in ("wait", "observe")), "动作遗漏或顺序错误")
    if action in TARGETED:
        obj = old["objects"][target]
        require(old["active"] and "disabled" not in obj["states"], "目标失活或禁用")
        require(event["originPx"] == previous["originPx"] or any(
            move["xid"] == previous["xid"] and move["reason"] == "target-offscreen"
            and move["fromPx"] == previous["originPx"] and move["toPx"] == event["originPx"]
            for move in report["topLevelMoves"]), "输入窗口原点错误")
        point = hit_point(obj, old["window"])
        expected = [o+math.floor(x*opts["scale"]) for o, x in zip(event["originPx"], point)]
        require(event["pointPx"] == expected, "输入点错误")
    if action == "double-click":
        buttons = event["buttons"]
        require(not previous["held"] and not frame["held"] and frame["pointerPx"] == event["pointPx"]
                and len(buttons) == 4 and all(button["held"] is down and button["pointerPx"] == event["pointPx"]
                    for button, down in zip(buttons, (True, False, True, False))), "双击按键或位置不符")
        times = [event["startedNs"], *(b["atNs"] for b in buttons), event["completedNs"]]
        require(all(type(t) is int for t in times) and all(a < b for a, b in zip(times, times[1:])), "双击时序不符")
    if action in ("key", "select-all"):
        require(old["active"] and old["focus"] == target and visible(old, target), "按键前焦点不符")
    if action == "escape":
        require(event["key"] == "Escape" and old["active"] and visible(old, target), "关闭前弹层不可见")
    if action == "tab":
        require(old["active"] and state["active"] and old["window"]["xid"] == window["xid"],
                "键盘操作窗口改变")
        require(event["tabs"] and event["tabs"][-1] == state["focus"] == target, "键盘反馈不符")
    if action in ("drag", "outside", "release"):
        require(previous["held"] and frame["held"] == (action != "release"), "鼠标抓取不符")
    elif action == "press":
        require(not previous["held"] and frame["held"], "未按住鼠标")
    else:
        require(frame["held"] == previous["held"], "意外按下或释放")
    if action in ("press", "hover", "drag", "outside", "release", "neutral"):
        require(frame["pointerPx"] == event["pointPx"], "指针实际位置不符")
    if action == "deactivate":
        require(event["focusXid"] == frame["focusXid"] != frame["xid"], "焦点没有离开原窗口")


def audit(folder, request, build):
    report = read_json(folder/"result.json")
    require(read_json(folder/"request.json") == request and report["request"] == request
            and report["options"] == request["options"] and report["build"] == build
            and report["run"] and report["complete"] is True and not report.get("error"), "批次、构建或运行不完整")
    from themebridge.core import theme_name
    opts = report["options"]
    require(report["environment"]["theme"] == theme_name(opts["accent"], opts["scheme"] == "prefer-dark",
                                                        opts["style"]), "运行主题与计划不一致")
    require(read_json(folder/"data.json") == read_json(WORKSPACE/"spec/data.json"), "初值已改变")
    require(report["frames"] and not report["frames"][-1]["held"], "缺图或按键未释放")
    manifest = load_manifest()
    checked = {}
    previous = None
    for index, frame in enumerate(report["frames"]):
        inspect_frame(previous, frame, report, manifest)
        event = frame["input"]
        if event["action"] == "leave-tooltip":
            require(index >= 2 and visible(previous["state"], "tooltip") and not previous["held"], "移出前无提示")
            owner = report["frames"][index-2]
            require(event["target"] == "readonly" and event["owner"] == owner["xid"]
                    and event["originPx"] == owner["originPx"] and visible(owner["state"], "readonly")
                    and event["pointPx"] == frame["pointerPx"] and contains(owner, "readonly", frame["pointerPx"]),
                    "工具提示移出点不符")
        path = folder/frame["screenshot"]
        require(path.parent == folder and path.name == frame["sha256"] + ".png" and not path.is_symlink(), "非法原图路径")
        if path not in checked:
            require(sha256(path.read_bytes()).hexdigest() == frame["sha256"], "图像缺失或被替换")
            image = cairo.ImageSurface.create_from_png(str(path))
            checked[path] = [image.get_width(), image.get_height()]
            pixels = image.get_data()
            require(bytes(pixels).count(bytes(pixels[:4])) != image.get_width()*image.get_height(), "原图只有一种颜色")
        require(checked[path] == frame["sizePx"], "原图尺寸不符")
        previous = frame
    return report
