# SPDX-License-Identifier: GPL-3.0-or-later
"""独立复查原始证据，缺少操作、步骤或图像都不计为完成。"""
from hashlib import sha256

import cairo

from ..spec import validate
from .launch import verify_load
from .session import ROOT


def audit(output, report=None):
    from .worker import reached, scenario_for
    manifest = validate.load_manifest()
    if report is None:
        report = validate.read_json(output / "result.json")
        if report.get("complete") is not True:
            raise ValueError("此轮没有完整结束")
    options = validate.read_json(output / "request.json")
    if report["options"] != options or report.get("error"):
        raise ValueError("请求和实际结果不一致")
    if "navigation" in options:
        from ...navigation_profile import runtime, settings_layout, encode
        form = encode(settings_layout(**options["navigation"]))
        if report["build"].get("settingsLayout") != sha256(form.encode()).hexdigest():
            raise ValueError("实际表单布局与请求不符")
        if report["build"].get("navigation") != runtime(options)[1]:
            raise ValueError("实际导航参数与请求不符")
    elif {"navigation", "settingsLayout"}.intersection(report.get("build", {})):
        raise ValueError("缺少导航参数请求")
    scenario = scenario_for(manifest, options)
    data = validate.read_json(output / "data.json")
    if data != validate.read_json(validate.ROOT / "data.json"):
        raise ValueError("回放初值与清单不符")
    steps = [{"id": "ready", "expect": scenario["before"], "sample": []}, *scenario["steps"]]
    if len(steps) != len(report["steps"]):
        raise ValueError("缺少步骤或多出步骤")
    history = {}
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
            event = item["input"]
            if (event.get("dispatched") is not True or event.get("action") != step["action"] or event.get("target") != step.get("target")
                    or not history[steps[index-1]["id"]]["seq"] <= event["beforeSeq"] <= state["seq"]):
                raise ValueError(f"{name} 输入记录不符")
            if "atMs" in step and not -.01 <= item["responseMs"] - step["atMs"] <= 1000/60 + .01:
                raise ValueError(f"{name} 错过采样时点")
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
        history[name] = state
    if options.get("navigationProbe"):
        from .navigation import verify
        verify(report, output)
    return report
