# SPDX-License-Identifier: GPL-3.0-or-later
"""独立复查实窗、加载、目录变化与实际指针轨迹。"""
from hashlib import sha256
import math

import cairo

from ..replay.audit import verify_input
from ..replay.display import hit_point
from ..replay.launch import verify_load
from ..replay.session import ROOT
from ..replay.worker import reached
from ..spec import validate
from .plan import arrived, drag_path, expected, sample, scenario


def verify_gesture(step, item, previous):
    event = item["input"]
    state = event["before"]
    verify_input(step, item, previous["state"], False)
    action, target = step["action"], step["target"]
    if action == "resize":
        if event.get("size") != [item["state"]["window"][k] for k in ("width", "height")]:
            raise ValueError("收窄请求与实际窗口不符")
        return
    if action in ("key", "replace"):
        keys = step["key"] if action == "key" else ["Ctrl+a", step["text"]]
        if event.get("keys") != keys or state["focus"] != target:
            raise ValueError("按键或输入焦点不符")
        return

    def px(obj):
        point = hit_point(obj, state["window"])
        return [o + math.floor(p * state["window"]["scale"]) for o, p in zip(event["originPx"], point)]

    source = state["objects"][target]
    if target == "scrollbar":
        x, y, w, h = source["rect"]
        start = px(dict(source, hit=[x + w / 2, y + h * state["values"]["fileThumb"]]))
        end = px(dict(source, hit=[x + w / 2, y + h - 1]))
    else:
        start = px(source)
        if action == "drag":
            end = px(state["objects"][step["dest"]])
    if event.get("pointPx") != start:
        raise ValueError(f'{step["id"]} 指针未命中原目标')
    if action == "drag":
        trace = [[*start, True]]
        trace.extend([*point, True] for point in drag_path(start, end, target != "scrollbar"))
        trace.append([*end, False])
        if target != "scrollbar" and state.get("framework") in ("gtk3", "gtk4", "libadwaita", "quick", "kirigami"):
            active = event.get("dragBegin", {})
            if (active.get("pid") != state["pid"] or not state["seq"] < active["seq"] < item["state"]["seq"]
                    or active["window"] != state["window"] or active["page"] != "files"
                    or active["values"]["fileDragging"] != target.removeprefix("file.")):
                raise ValueError("原生起拖信号不符")
        if (start == end or event.get("dest") != step.get("dest") or event.get("dropPx") != end
                or event.get("trace") != trace):
            raise ValueError("拖动路径、按住状态或释放位置不符")


def audit(output, options):
    report = validate.read_json(output / "result.json")
    if (report.get("complete") is not True or report.get("error") or report["version"] != 1
            or report["options"] != options or validate.read_json(output / "request.json") != options):
        raise ValueError("采集未完成或请求不一致")
    if ((output / "manifest.json").read_bytes() != (validate.ROOT / "manifest.json").read_bytes()
            or validate.read_json(output / "data.json") != sample()):
        raise ValueError("初始数据或对象清单不符")
    manifest = validate.load_manifest(output / "manifest.json")
    wanted = expected()
    plan = scenario()
    steps = [dict(id="ready", expect=plan["before"], sample=[]), *plan["steps"]]
    if len(steps) != len(report["steps"]):
        raise ValueError("步骤数量不符")
    history = {}
    sizes = sample()["window"]
    for index, (step, item) in enumerate(zip(steps, report["steps"])):
        name, state = step["id"], item["state"]
        validate.validate_state(state, manifest)
        window = state["window"]
        if (not set(manifest["evidence"]) <= item.keys() or item["run"] != report["run"]
                or item["build"] != report["build"] or item["scenario"] != options["scenario"]
                or item["step"] != name or item["page"] != "files" or state["pid"] != report["pid"]
                or item["xid"] != window["xid"] or not state["active"]
                or any(item[k] != options[k] or state[k] != options[k] for k in ("framework", "layout"))
                or not reached(step, state, history, sizes) or not arrived(name, state, wanted)):
            raise ValueError(f"{name} 身份、状态或目录不符")
        if index:
            if name != "choose" and history["ready"]["window"]["xid"] != window["xid"]:
                raise ValueError(f"{name} 未返回原窗口")
            previous = steps[index - 1]
            old = history[previous["id"]]
            event = item["input"]
            before = event["before"]
            validate.validate_state(before, manifest)
            if (event["beforeSeq"] != before["seq"] or before["window"] != old["window"]
                    or any(old[k] != before[k] for k in ("framework", "layout", "pid", "active"))
                    or event["originPx"] != report["steps"][index - 1]["originPx"]
                    or not reached(previous, before, history, sizes) or not arrived(previous["id"], before, wanted)):
                raise ValueError(f"{name} 输入前的状态或窗口已改变")
            verify_gesture(step, item, report["steps"][index - 1])
        mapped = {ROOT / path for path in item["load"]["mapped"]}
        if item["load"] != verify_load(options, report["environment"]["theme"], state, mapped):
            raise ValueError(f"{name} 加载证据不符")
        path = output / f"{index:02}-{name}.png"
        if item["screenshot"] != path.name or sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError(f"{name} 截图缺失或已变更")
        image = cairo.ImageSurface.create_from_png(str(path))
        size = [round(window[k] * options["scale"]) for k in ("width", "height")]
        if (window["scale"] != options["scale"] or item["sizePx"] != size
                or size != [image.get_width(), image.get_height()]):
            raise ValueError(f"{name} 截图尺寸不符")
        history[name] = state
    return report["build"]
