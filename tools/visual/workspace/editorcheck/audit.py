# SPDX-License-Identifier: GPL-3.0-or-later
"""从本次实窗独立复核输入、内容、加载身份与原图。"""
from hashlib import sha256
import math

import cairo

from ..replay.audit import verify_input
from ..replay.display import hit_point
from ..replay.launch import verify_load
from ..replay.session import ROOT, WORKSPACE
from ..replay.worker import reached
from ..spec.validate import load_manifest, read_json, require, validate_state
from .pixels import blocks, paper, selection, verify_zoom
from .steps import complete_preedit, scenario


def input_check(step, item, before):
    event = item["input"]
    previous = before["state"]
    verify_input(step, item, previous, False)
    action, name = step["action"], step.get("target")
    if action in ("click", "navigate"):
        if action == "navigate":
            bounds = previous["values"]["pageLinks"][name]
            require(event.get("linkRect") == bounds, "侧栏目标不符")
            side = previous["objects"]["sidebar"]
            obj = dict(rect=bounds, clip=side.get("clip", side["rect"]))
        else:
            obj = previous["objects"][name]
            require("disabled" not in obj["states"], "目标已禁用")
        point = hit_point(obj, previous["window"])
        expected = [o + math.floor(p*previous["window"]["scale"]) for p, o in zip(point, before["originPx"])]
        require(expected == event["pointPx"], step["id"], "输入点不符")
    elif action == "resize":
        window = item["state"]["window"]
        require(event["size"] == [window["width"], window["height"]], "窗口尺寸未生效")
    else:
        require(previous["focus"] == name and name in previous["objects"], step["id"], "键盘焦点不符")
        require(event.get("keys") == step.get("keys", step.get("text", step.get("key"))), "按键不符")
        if action in ("compose", "commit"):
            module = {"gtk3": "im-ibus.so", "gtk4": "libim-ibus.so", "libadwaita": "libim-ibus.so"}.get(
                previous["framework"], "libibusplatforminputcontextplugin.so")
            require(event["engine"] == "libpinyin" and module in event["modules"], "输入法未加载")


def ime_check(info, pre, committed):
    require(info["provider"] == "IBus" and info["pid"] > 0 and info["busPid"] > 0, "缺少独立输入法记录")
    require([s["actual"] for s in info["switches"]] == ["xkb:us::eng", "libpinyin"], "未切换智能拼音")
    require(pre["composing"] is True and pre["preedit"] == info["preedit"] and complete_preedit(pre["preedit"])
            and not pre["dirty"] and pre["selection"] == [0, 0], "未暴露真实预编辑")
    require(committed["composing"] is False and committed["preedit"] == "" and committed["dirty"]
            and committed["text"] == "你好"+pre["text"] and committed["selection"] == [2, 2], "拼音未提交到正文")


def audit(folder, options, build):
    report = read_json(folder/"result.json")
    require(report["complete"] is True and not report.get("error"), report.get("error") or "执行尚未结束")
    require(options == read_json(folder/"request.json") == report["options"] and report["build"] == build,
            "请求或构建不符")
    data = read_json(folder/"data.json")
    require(data == read_json(WORKSPACE/"spec/data.json"), "样例初值变更")
    manifest = load_manifest()
    plan = scenario(data, options)
    steps = [dict(id="ready", expect=plan["before"], sample=["body"]), *plan["steps"]]
    require(len(steps) == len(report["steps"]), "步骤不完整")
    history, visuals = {}, {}
    previous = previous_frame = None
    for index, (step, item) in enumerate(zip(steps, report["steps"])):
        name, state = step["id"], item["state"]
        validate_state(state, manifest)
        window, scale = state["window"], options["scale"]
        require(report["run"] == item["run"] and item["step"] == name and item["build"] == build
                and report["pid"] == state["pid"] and window["xid"] == item["xid"] > 0
                and item["page"] == state["page"] and item["scenario"] == options["scenario"]
                and all(options[k] == item[k] == state[k] for k in ("framework", "layout"))
                and reached(step, state, history, data["window"]), name, "窗口、页面或业务值不符")
        if previous:
            old = previous["state"]
            require(state["seq"] > old["seq"] or state == old, name, "状态序号异常")
            input_check(step, item, previous)
        load = verify_load(options, report["environment"]["theme"], state, {ROOT / p for p in item["load"]["mapped"]})
        require(load == item["load"] and load["managed"], name, "样式证据不符")
        path = folder/f"{index:02}-{name}.png"
        require(item["screenshot"] == path.name and not path.is_symlink()
                and sha256(path.read_bytes()).hexdigest() == item["sha256"], name, "原图丢失或被替换")
        surface = cairo.ImageSurface.create_from_png(str(path))
        dimensions = [round(window[k]*scale) for k in ("width", "height")]
        require(window["scale"] == scale and item["sizePx"] == dimensions ==
                [surface.get_width(), surface.get_height()], name, "原图尺寸不符")
        objects = state["objects"]
        if name == "commit-name":
            require(state["values"]["fileNames"]["notes"] == "draft", "文件页未提交新名称")
        if name in ("select", "match"):
            old = previous["state"]["objects"]["body"]
            body = objects["body"]
            require(old.get("clip", old["rect"]) == body.get("clip", body["rect"]),
                    name, "选区前后正文可见区域改变")
            visuals[name] = selection(previous_frame, surface, body, scale)
        if name in ("image", "larger", "restore"):
            visuals[name] = blocks(surface, objects["preview"], scale, data["editor"]["image"])
        if name == "document":
            visuals[name] = paper(surface, objects["paper"], scale)
        history[name] = state
        previous, previous_frame = item, surface
    if options["check"] != "ime":
        verify_zoom(visuals)
    if options["check"] in ("ime", "both"):
        ime_check(report["ime"], history["compose"]["values"], history["commit"]["values"])
    return dict(run=report["run"], steps=len(steps), visuals=visuals, ime=report.get("ime"))
