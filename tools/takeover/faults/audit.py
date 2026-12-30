# SPDX-License-Identifier: GPL-3.0-or-later
"""从普通应用的原始窗口、配置和 CLI 记录重算结论。"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import re

import cairo

from ..applications import command, expected_css, feedback, identify_app, read_frame
from ..contract import HOME, digest
from . import CASES, MANUAL

USER_CSS = "/* 保留用户原有样式 */\n"
USER_PATH = f"{HOME}/other-qt"
CSS_FILE = "config/gtk-4.0/gtk.css"
USER_CONF = "config/environment.d/zz-original.conf"
TARGET = "ThemeBridge-soft-pink"
MISSING = {"kirigami", "gtk3"}


def read(path):
    return json.loads(path.with_suffix(".json").read_text())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checksum(text):
    return sha256(text.encode()).hexdigest()


def check_cli(record, before, *, refused=False, readonly=False):
    require(record["before"] == before, "执行前配置与上一阶段不一致")
    require(record["code"] == (1 if refused else 0), "命令退出状态不符")
    if readonly or refused:
        require(record["after"] == before, "只读操作或拒绝后配置已变化")
    return record["after"]


def validate_plan(plan, fault=None):
    require(plan["operation"] == "apply" and plan["style"] == "soft" and plan["target"] == TARGET
            and plan["needs_confirmation"] is False, "预检请求超出预设范围")
    actions = set()
    for item in plan["issues"]:
        if (fault == "qt-path" and item["framework"] in ("qt5", "qt6", "kirigami")
                and item["keys"] == ["QT_PLUGIN_PATH"]
                and (item["source"], item["action"]) in (("session", "prepend"), ("login", "late"))):
            if item["framework"] == "qt6":
                actions.add(item["action"])
        elif (fault == "kirigami" and item == dict(framework="kirigami", keys=[],
                                                  source="component", action="absent")):
            actions.add("absent")
        else:
            raise ValueError("出现未预设的冲突，停止应用")
    expected = {"qt-path": {"prepend", "late"}, "kirigami": {"absent"}}
    require(actions == expected.get(fault, set()), "未识别路径冲突或缺失扩展")
    if fault == "qt-path":
        require(plan["login_changed"] is True, "未给出路径顺序修复")


def check_apply(step, before, fault=None, *, require_scope=False):
    blocked = fault in ("gtk3", "gtk4-replaced")
    check_cli(step["plan"], before, refused=blocked, readonly=True)
    after = check_cli(step["result"], before, refused=blocked)
    plan = step["plan"]["body"]
    result = step["result"]["body"]
    if blocked:
        cause = "gtk3/libthemebridge-gtk3.so" if fault == "gtk3" else "导入"
        for body in (plan, result):
            require(body["status"] == "error" and cause in body["message"], "故障没有明确报错")
        return after
    validate_plan(plan, fault)
    require(result["status"] == "configured" and all(plan[k] == result[k] for k in (
        "operation", "style", "target", "login_changed")), "提交结果与预检不符")
    if require_scope or "issues" in result or "configured_frameworks" in result:
        # 测试副本包含七端，只有显式移走可选平台插件时允许缩小范围。
        expected = {"gtk3", "gtk4", "libadwaita", "qt5", "qt6", "quick", "kirigami"}
        if fault == "kirigami":
            expected.remove("kirigami")
        actual = result.get("configured_frameworks")
        hint = result.get("next_step")
        require(result.get("issues") == plan["issues"] and isinstance(actual, list)
                and len(actual) == len(expected) and set(actual) == expected,
                "应用结果遗漏预检问题或错误标明配置范围")
        require(isinstance(hint, str) and bool(hint.strip()) and (fault != "kirigami"
                or "Kirigami" in hint and "未安装" in hint), "应用结果未说明下一步或扩展缺失")
    return after


def diagnosis(case, stage, data):
    active = stage not in ("before", "after")
    fault = stage in ("fault", "partial")
    rows = data["frameworks"]
    row = rows[CASES[case][0]]
    expected = ("configured", "configured") if active else ("unknown", "unknown")
    if fault:
        expected = {"qt-path": ("configured", "conflict"),
                    "kirigami": ("unknown", "unknown")}.get(case, ("conflict", "unknown"))
    require(data["style"] == ("soft" if active else None) and not data["high_contrast"],
            "诊断对象与场景不符")
    require((row["config"]["status"], row["entries"]["terminal"]["status"]) == expected,
            f"{case} {stage} 未正确识别配置或入口")
    if fault and case in ("kirigami", "gtk4-import", "gtk4-replaced"):
        other = "quick" if case == "kirigami" else "gtk4"
        require(rows[other]["config"]["status"] == "configured", "未区分仍可用的框架")
    for current in rows.values():
        for key, entry in current["entries"].items():
            allowed = {"unknown", "configured", "conflict", "pending"} if key == "terminal" else {"unknown"}
            require(entry["status"] in allowed, "独立诊断越过入口或实际窗口证据")


def check_switch(stage, dest, item, state):
    themed = stage not in ("before", "after")
    module = themed and stage != "fault"
    require(item["command"][-2:] == ["-m", "tools.takeover.faults.switch"]
            and bool(item["module"]) == module, "开关入口或模块归属不符")
    if module:
        require(item["module"]["digest"] == state["resources"]["gtk3"]
                and item["module"]["path"] == state["generated"]["GTK3_MODULES"],
                "开关实际映射与部署不符")
    for event in ("ready", "press", "release"):
        obs = item[event]
        require(obs["event"] == event and obs["xid"] == item["xid"] and obs["center"] == [160, 90]
                and obs["theme"] == state["gtk"].strip("'") and obs["marked"] is themed
                and obs["pressed"] is (module and event == "press"), "GTK 3 实窗模块反馈与标记不符")
    crops = []
    for frame in ("main", "active"):
        image = cairo.ImageSurface.create_from_png(str(dest / (frame + ".png")))
        require((image.get_width(), image.get_height()) == (320, 180), "开关截图尺寸不符")
        # 仅比较真实开关中心区域。其他位置的变化不能证明按住反馈。
        pixels = image.get_data().cast("I")
        stride = image.get_stride() // 4
        crops.append([pixels[y * stride + x] & 0xffffff for y in range(80, 100) for x in range(140, 180)])
    if themed:
        require((crops[0] != crops[1]) is module, "按住区域实测变化与事件模块不符")


def check_app(case, stage, dest, item, build):
    app = CASES[case][1]
    phase = stage if stage in ("before", "after") else "soft"
    require(item["app"] == app and item["entry"] == "terminal" and item["build"] == build
            and item["phase"] == phase and item["command"] == command(app, "terminal", "clean")
            and item["instance"][1] > item["startedAfter"], "入口、实例、构建或目标应用不匹配")
    dest = dest / f"{phase}-{app}-terminal-hold"
    main, active = [read_frame(dest / (key + ".png"), app) for key in ("main", "active")]
    actual = identify_app(app, main)
    worked = feedback(app, main, active)
    require(main == item["main"] and active == item["active"] and item["observed"] == actual
            and item["feedback"] is worked, "实窗复算不符")
    if phase != "soft":
        require(item["status"] == "baseline" and not item["plugins"]["managed"], "原入口仍加载受管插件")
    elif stage in ("normal", "recovered"):
        require(item["status"] == "effective" and actual == "soft" and worked, "无法核实受管实窗")
        require(item["requested"] == "soft" and item["configured"] is True, "无实窗部署关联")
        if app == "nautilus":
            require(item["css"] == expected_css("soft") and item["busInstance"] == item["instance"],
                    "样式读取或总线归属不符")
    else:
        require(item["status"] in ("unknown", "conflict", "pending"), "故障被误认作生效")
        if case.startswith("gtk4"):
            require(actual == "enhanced" and worked and item["busInstance"] == item["instance"],
                    "未复现样式覆盖")
    return dest


def plugins(case, stage, item, normal, state):
    managed = set()
    other = False
    if stage not in ("before", "after"):
        managed.add("qt6")
        if case == "kirigami":
            managed.add("quick")
            if stage not in ("fault", "partial"):
                managed.add("kirigami")
        elif stage == "fault":
            other = True
            managed.clear()
    mapped = item["mapped"]
    require(item["plugins"] == dict(managed=sorted(managed), old=[]) and
            {k for k, v in mapped.items() if v} == managed | ({"other"} if other else set()),
            "受管插件与实际映射不符")
    for key in managed:
        require(mapped[key] == normal["mapped"][key] and len(mapped[key]["identity"]) == 3,
                "插件身份或内容与对照不符")
    if other:
        original = normal["mapped"]["qt6"]
        shadow = mapped["other"]
        require(shadow["digest"] == state["shadow"] == original["digest"]
                and shadow["identity"] != original["identity"]
                and shadow["path"] == USER_PATH + "/styles/" + Path(original["path"]).name,
                "未证明同名独立插件抢先")
    if "kirigami" in managed:
        require(mapped["kirigami"]["digest"] == state["resources"]["kirigami"], "平台插件内容不符")


def injected(case, normal, fault):
    expected = deepcopy(normal)
    restored_css = USER_CSS
    if case in MISSING:
        expected["resources"][case] = None
    elif case == "qt-path":
        expected["generated"]["QT_PLUGIN_PATH"] = USER_PATH
        expected["other"] = f"QT_PLUGIN_PATH={USER_PATH}\n"
        expected["files"][USER_CONF] = checksum(expected["other"])
        expected["shadow"] = fault["shadow"]
    else:
        css = normal["css"]
        rule = css.splitlines(keepends=True)[1].replace("/ThemeBridge-soft-blue/", "/ThemeBridge-blue/")
        require(rule.startswith('@import url("file:') and "/ThemeBridge-blue/" in rule, "无法还原原有导入")
        if case == "gtk4-import":
            expected["css"] += rule
            restored_css += rule
        else:
            expected["css"] = css.replace("/ThemeBridge-soft-blue/", "/ThemeBridge-blue/")
        expected["files"][CSS_FILE] = checksum(expected["css"])
    require(expected == fault, "注入未命中目标或改动了其他设置")
    return restored_css


def restored(case, before, fault, recovered, after, css):
    expected = deepcopy(before)
    expected["css"] = css
    expected["files"][CSS_FILE] = checksum(css)
    if case == "qt-path":
        require(recovered["other"] == fault["other"] and recovered["shadow"] == fault["shadow"]
                and recovered["generated"]["QT_PLUGIN_PATH"].split(":")[-1] == USER_PATH,
                "重试未保留第三方路径或其文件")
        expected.update(other=fault["other"], shadow=fault["shadow"])
        expected["files"][USER_CONF] = fault["files"][USER_CONF]
        expected["generated"]["QT_PLUGIN_PATH"] = USER_PATH
    if case == "gtk4-import":
        require("paused-profile" in recovered["css"] and USER_CSS in recovered["css"],
                "未保留用户样式并暂停额外导入")
    require(after == expected, "恢复后配置与用户文件不符")


def check_case(folder, build, require_scope):
    case = folder.name
    done = read(folder / "complete")
    require(done["case"] == case and done["build"] == build and done["session"], "构建已变化或采集不完整")
    stages = ["before", "normal", "fault", *(["partial"] if case == "kirigami" else []), "recovered", "after"]
    states = {}
    windows = {}
    for stage in stages:
        dest = folder / stage
        result = read(dest / "diagnosis")
        states[stage] = check_cli(result, result["before"], readonly=True)
        diagnosis(case, stage, result["body"])
        windows[stage] = read(dest / "window")
    before, normal, fault, recovered, after = [states[s] for s in ("before", "normal", "fault", "recovered", "after")]
    require(before["css"] == USER_CSS and before["gtk"] == "'Adwaita'" and not before["entries"]
            and not before["generated"] and all(before["resources"].values()), "无故障初始账户不完整")
    for state in (normal, fault, recovered):
        require(state["gtk"] == repr(TARGET) and state["entries"] == [TARGET] and USER_CSS in state["css"]
                and state["files"][CSS_FILE] == checksum(state["css"]), "用户样式损坏或受管主题不符")
    require(check_apply(read(folder / "apply"), before, require_scope=require_scope) == normal,
            "缺少首次应用结果")
    css = injected(case, normal, fault)
    current = check_apply(read(folder / "retry"), fault, case, require_scope=require_scope)
    if case == "kirigami":
        require(current == states["partial"] and not current["resources"][case], "未复验缺失时的重试")
    if case == "gtk4-replaced":
        check_cli(read(folder / "refused"), current, refused=True)
    if case in MANUAL:
        repair = read(folder / "repair")
        require(repair["before"] == current and repair["after"] == normal, "缺少人工还原测试副本记录")
        current = check_apply(read(folder / "reapply"), normal, require_scope=require_scope)
    require(current == recovered and check_cli(read(folder / "restore"), current) == after, "恢复步骤不连续")
    restored(case, before, fault, recovered, after, css)
    seen = set()
    for stage, item in windows.items():
        state = states[stage]
        identity = tuple(item["instance"])
        require(identity not in seen and len(identity) == 2 and all(n > 0 for n in identity)
                and item["xid"] > 0 and item["exited"] is True, "窗口缺失、复用或实例退出未确认")
        seen.add(identity)
        require(item["environment"] == {k: v for k, v in state["generated"].items() if v},
                "普通入口继承与实际实例不符")
        dest = folder / stage
        if case == "gtk3":
            check_switch(stage, dest, item, state)
        else:
            dest = check_app(case, stage, dest, item, build)
            if case in ("kirigami", "qt-path"):
                plugins(case, stage, item, windows["normal"], state)
        require(item["hashes"] == {name: digest(dest / (name + ".png")) for name in ("main", "active")},
                "截图缺失或摘要与记录不符")
    if case == "gtk4-import":
        require(windows["after"]["observed"] == "enhanced" and windows["after"]["feedback"],
                "恢复后未采用用户追加的染色规则")
    elif case != "gtk3":
        require(windows["before"]["main"] == windows["after"]["main"], "恢复后实窗未回到原色")
    action = "由测试台还原文件后重试" if case in MANUAL else "产品重新应用修复"
    return f"{case}　{action}，已核对 {len(seen)} 个独立窗口和恢复结果"


def audit(folder, *, require_scope=False):
    request = read(folder / "request")
    cases = request["cases"]
    require(request["version"] == 1 and re.fullmatch("[0-9a-f]{64}", request["build"])
            and cases and len(cases) == len(set(cases)) and set(cases) <= CASES.keys(), "场景计划不完整")
    strict = require_scope or request.get("requireScope", False)
    return [check_case(folder / case, request["build"], strict) for case in cases]
