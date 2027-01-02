# SPDX-License-Identifier: GPL-3.0-or-later
"""独立复查原始证据，缺少操作、步骤或图像都不计为完成。"""
from hashlib import sha256

import cairo

from ..spec import validate
from .display import FRAME_NS
from .journeys import PAGES, check_action, check_drag
from .launch import verify_load
from .session import ROOT


def verify_dispatch(step, item, previous):
    """共用输入身份与顺序。区域拖动和文件拖放各自核对完整轨迹。"""
    event = item["input"]
    state = item["state"]
    name = step["id"]
    if (event.get("dispatched") is not True or event.get("action") != step["action"]
            or event.get("target") != step.get("target")
            or not previous["seq"] <= event["beforeSeq"] <= state["seq"]):
        raise ValueError(f"{name} 输入记录不符")
    if event.get("alreadyReached") and (step["action"] != "wait" or event["beforeSeq"] <= previous["seq"]):
        raise ValueError(f"{name} 不能替代真实输入")


def verify_input(step, item, previous, timed):
    verify_dispatch(step, item, previous)
    event = item["input"]
    state = item["state"]
    name = step["id"]
    if step["action"] == "drag":
        vector = step.get("vector")
        if not isinstance(vector, list) or len(vector) != 2 or not all(type(n) is int for n in vector):
            raise ValueError(f"{name} 缺少布局拖动的二维位移")
        check_drag(step, event, previous)
    if step["action"] == "select-all" and (previous["focus"] != step["target"]
                                           or event.get("keys") != ["Ctrl+a"]):
        raise ValueError(f"{name} 缺少全选事件")
    if step["action"] == "clear" and (previous["focus"] != step["target"]
                                      or event.get("keys") != ["Ctrl+a", "BackSpace"]):
        raise ValueError(f"{name} 清空前焦点或键序不符")
    if step["action"] == "activate" and event.get("gesture") not in ("click", "double-click"):
        raise ValueError(f"{name} 缺少行激活事件")
    if step["action"] == "tab-to":
        tabs = event.get("tabs")
        if not isinstance(tabs, list) or not tabs or tabs[-1] != step["target"]:
            raise ValueError(f"{name} 键盘焦点路径不符")
    if step["action"] == "wait" and (state["page"] != previous["page"] or state["window"] != previous["window"]
                                      or state["seq"] <= previous["seq"]):
        raise ValueError(f"{name} 等待期间页面或窗口改变，或没有更新")
    if "atMs" not in step:
        return
    if timed or "completedNs" in event or "requestNs" in item:
        start, request = event.get("completedNs"), item.get("requestNs")
        if type(start) is not int or type(request) is not int or start <= 0:
            raise ValueError(f"{name} 缺少原始时点")
        if step["action"] == "click":
            marks = [event.get(k) for k in ("pressSentNs", "pressCompletedNs", "pressObservedNs", "releaseSentNs")]
            if (not all(type(t) is int and t > 0 for t in marks) or sorted(marks) != marks
                    or marks[-1] > start or marks[-1] - marks[1] < 40_000_000
                    or not event["beforeSeq"] < event.get("pressSeq", -1) <= state["seq"]):
                raise ValueError(f"{name} 按下或释放时点不符")
        delta = request - start
        if (not 0 <= delta - step["atMs"] * 1_000_000 <= FRAME_NS
                or item["responseMs"] != round(delta / 1e6, 3)):
            raise ValueError(f"{name} 错过采样时点或计时不符")
    elif not step["atMs"] <= item["responseMs"] <= round(step["atMs"] + 1000/60, 3):
        # 旧版仅保存三位小数的毫秒值。
        raise ValueError(f"{name} 错过采样时点")


def audit(output, report=None):
    from .worker import reached, scenario_for, unambiguous_button
    manifest = validate.load_manifest()
    if report is None:
        report = validate.read_json(output / "result.json")
        if report.get("complete") is not True:
            raise ValueError("此轮没有完整结束")
    if report.get("timingVersion", 1) != 1:
        raise ValueError("不支持的计时版本")
    options = validate.read_json(output / "request.json")
    if report["options"] != options or report.get("error"):
        raise ValueError("请求和实际结果不一致")
    build = report["build"]
    if "catalogSource" in options:
        from .catalog import manifest as catalog_manifest
        expected = catalog_manifest(options)
        if any(build.get(k) != v for k, v in expected.items()):
            raise ValueError("个人主题源文件或解析结果与请求不符")
        from themebridge.gtk_state import name
        theme = name(options["style"], options["accent"], options["scheme"] == "prefer-dark")
        if report["environment"]["theme"] != theme:
            raise ValueError("个人主题的实际环境与请求不符")
    elif {"catalogSource", "catalogSelection"}.intersection(build):
        raise ValueError("缺少个人主题请求")
    if "navigation" in options:
        from ...navigation_profile import runtime, runtime_layout, encode
        form = encode(runtime_layout(options))
        if report["build"].get("settingsLayout") != sha256(form.encode()).hexdigest():
            raise ValueError("实际表单布局与请求不符")
        if report["build"].get("navigation") != runtime(options)[1]:
            raise ValueError("实际导航参数与请求不符")
    elif {"navigation", "settingsLayout", "navigationLoader"}.intersection(build):
        raise ValueError("缺少导航参数请求")
    scenario = scenario_for(manifest, options)
    data = validate.read_json(output / "data.json")
    if data != validate.read_json(validate.ROOT / "data.json"):
        raise ValueError("回放初值与清单不符")
    steps = [{"id": "ready", "expect": scenario["before"], "sample": []}, *scenario["steps"]]
    if len(steps) != len(report["steps"]):
        raise ValueError("缺少步骤或多出步骤")
    history, frames = {}, {}
    for index, (step, item) in enumerate(zip(steps, report["steps"])):
        name = step["id"]
        if not set(manifest["evidence"]) <= item.keys():
            raise ValueError(f"{name} 缺少证据字段")
        state = item["state"]
        validate.validate_state(state, manifest)
        if (item["run"] != report["run"] or item["build"] != report["build"] or item["step"] != name
                or item["scenario"] != options["scenario"] or item["page"] != state.get("page")
                or any(item[k] != options[k] or item[k] != state[k] for k in ("framework", "layout"))
                or state.get("pid", report["pid"]) != report["pid"]
                or not reached(step, state, history, data["window"])):
            raise ValueError(f"{name} 状态或身份不符")
        if index:
            previous = history[steps[index-1]["id"]]
            verify_input(step, item, previous, "timingVersion" in report)
            if (step["action"] == "click" and "atMs" not in step
                    and not unambiguous_button(previous, step["target"], manifest)):
                raise ValueError(f"{name} 点击位置无法区分按钮或弹层")
            if options["scenario"] in PAGES:
                check_action(step, item["input"], report["steps"][index-1], frames, data["window"])
        load = verify_load(options, report["environment"]["theme"], state, {ROOT / p for p in item["load"]["mapped"]})
        if load != item["load"]:
            raise ValueError(f"{name} 加载证据不符")
        path = output / f"{index:02}-{name}.png"
        if path.name != item["screenshot"] or not path.is_file() or sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError(f"{name} 图像缺失或已变更")
        image = cairo.ImageSurface.create_from_png(str(path))
        window = state["window"]
        size = [round(window[k]*options["scale"]) for k in ("width", "height")]
        if window["scale"] != options["scale"] or item["sizePx"] != size or size != [image.get_width(), image.get_height()]:
            raise ValueError(f"{name} 图像尺寸不符")
        frames[name] = item
        history[name] = state
    if options.get("navigationProbe"):
        from .navigation import verify
        verify(report, output)
    return report
