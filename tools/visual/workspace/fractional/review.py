# SPDX-License-Identifier: GPL-3.0-or-later
"""先核对实测客户区与事件，再核对像素、业务结果和框架加载。"""
from hashlib import sha256
from math import ceil, floor
from pathlib import Path

import cairo

from ..replay.display import hit_point
from ..replay.launch import verify_load
from ..replay.session import ROOT
from ..spec import validate

OUTPUT = [2160, 1440]
SCALES = (1.25, 1.5)
ACTIONS = ("workspace", "ready", "pointer", "keyboard", "touch")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def validate_environment(env, host):
    home = Path(env["HOME"])
    require(home.parent == Path("/tmp") and home.name.startswith("tb-workspace-")
            and env.get("XDG_RUNTIME_DIR") == str(home / "run") and host == "tb-scale"
            and env.get("GSETTINGS_BACKEND") == "keyfile" and env.get("DBUS_SYSTEM_BUS_ADDRESS") == "disabled:"
            and env.get("XDG_SESSION_TYPE") == "wayland" and env.get("DBUS_SESSION_BUS_ADDRESS")
            and not any(env.get(k) for k in ("DISPLAY", "WAYLAND_DISPLAY", "WAYLAND_SOCKET")),
            "分数缩放只允许在专属隔离桌面运行")


def origin(window, actual):
    """GTK 含客户端边框，Qt 窗口的客户区不含装饰。仅使用公开的实测尺寸消除歧义。"""
    width, height = window["width"], window["height"]
    margins = window.get("frameMargins", [0, 0, 0, 0])
    left, top, right, bottom = margins
    require(min(margins) >= 0, "窗口边框无效")
    origins = set()
    for key in ("buffer", "frame", "content"):
        x, y, w, h = actual[key]
        if abs(w - width - left - right) <= 1 and abs(h - height - top - bottom) <= 1:
            origins.add((x + left, y + top))
    require(len(origins) == 1, f"不能确认客户区原点，{window} {actual}")
    return list(origins.pop())


def projected(step, name, screen):
    window = step["state"]["window"]
    obj = step["state"]["objects"][name]
    x, y = hit_point(obj, window)
    dx, dy = origin(window, step["surface"])
    point = [dx + x, dy + y]
    scale = screen["scale"]
    pixels = [round(v * scale) for v in point]
    require(all(0 <= c < limit for c, limit in zip(pixels, OUTPUT)), "目标命中点不在物理显示中")
    return dict(target=name, local=[x, y], stage=point, pixels=pixels)


def check_screen(screen, scale):
    require(screen["api"] == 51 and screen["owner"] == screen["compositor"] > 1
            and screen["monitor"] == "Meta-0", "合成器归属异常")
    require(scale in SCALES and screen["scale"] == scale and screen["output"] == OUTPUT
            and screen["logical"] == [0, 0, *[v / scale for v in OUTPUT]], "输出倍率与计划不符")


def check_step(step, pid, options, manifest):
    state, surface = step["state"], step["surface"]
    validate.validate_state(state, manifest)
    page = "transfers" if step["name"] == "workspace" else "preferences"
    require(state["status"] == "ready" and state["page"] == page and state["active"] is True,
            "目标页面尚未激活")
    require((state["framework"], state["layout"]) == (options["framework"], options["layout"]),
            "框架或布局不符")
    require(state["pid"] == surface["pid"] == pid > 1 and surface["client"] == "wayland"
            and state["window"].get("xid") == 0, "未聚焦同一原生 Wayland 进程")
    require(step["origin"] == origin(state["window"], surface), "窗口客户区已变化")


def check_action(action, current, previous, screen):
    state = current["state"]
    if action == "workspace":
        require(state["page"] == "transfers" and current["event"] is None, "初始工作区不符")
        return
    before = previous["state"]
    event = current["event"]
    require(event["action"] == action and state["seq"] > before["seq"] and event["sent"]
            and event["before"] == before["seq"], "没有取得本次输入后的状态更新")
    if action == "ready":
        require(before["page"] == "transfers" and state["page"] == "preferences"
                and event.get("point") == projected(previous, "preferences", screen)
                and state["values"]["section"] == "general", "没有从工作区进入正确设置页")
    elif action == "keyboard":
        require(state["focus"] == "notify" and before["focus"] == "nav.network" and event.get("key") == "Tab"
                and state["values"]["section"] == "network", "实际键盘焦点或分组不符")
    else:
        target, source, dest = (("nav.network", "general", "network") if action == "pointer"
                                else ("stacked.general", "network", "general"))
        require(event.get("point") == projected(previous, target, screen)
                and before["values"]["section"] == source and state["values"]["section"] == dest,
                "导航命中点或分组不符")
        require("selected" in state["objects"][target]["states"] and state["focus"] == target,
                "目标导航未选中或未获得焦点")


def geometry(step):
    result = {}
    for name, axis in (("nav.network", 0), ("stacked.general", 1)):
        control = step["state"]["objects"][name]
        icon, text = control["icon"], control["text"]
        require(min(*icon[2:], *text[2:]) > 0, "图标或文字未分配空间")
        result[name] = dict(rect=control["rect"], icon=icon, text=text, baseline=control.get("baseline"),
                            gap=text[axis] - icon[axis] - icon[axis + 2])
    return result


def changed(before, after, step, scale):
    """只比较收到输入的实际控件，排除其他位置的光标闪烁和窗口变化。"""
    event = step["event"]
    name = event["point"]["target"]
    x, y, w, h = step["state"]["objects"][name]["rect"]
    dx, dy = step["origin"]
    left, top = floor((dx + x) * scale), floor((dy + y) * scale)
    right, bottom = ceil((dx + x + w) * scale), ceil((dy + y + h) * scale)
    require(0 <= left < right <= after.get_width() and 0 <= top < bottom <= after.get_height(),
            "目标控件未完整出现在输出中")
    a, b = before.get_data(), after.get_data()
    stride = after.get_stride()
    require(stride == before.get_stride(), "两帧行距不一致")
    return any(a[i + 4 * left:i + 4 * right] != b[i + 4 * left:i + 4 * right]
               for i in range(top * stride, bottom * stride, stride))


def audit(folder, options, expected):
    report = validate.read_json(folder / "result.json")
    require(report["options"] == options and report["complete"] is True and report["build"] == expected,
            "构建、参数或采集状态与原计划不符")
    from themebridge import core
    expected_theme = core.theme_name(options["accent"], options["scheme"] == "prefer-dark", options["style"])
    require(report["environment"]["theme"] == expected_theme, "预览主题与计划不符")
    check_screen(report["screen"], options["scale"])
    manifest = validate.load_manifest()
    require([step["name"] for step in report["steps"]] == list(ACTIONS), "缺少键鼠或触摸操作")
    previous = last_image = None
    for step in report["steps"]:
        check_step(step, report["pid"], options, manifest)
        check_action(step["name"], step, previous, report["screen"])
        mapped = {ROOT / name for name in step["load"]["mapped"]}
        load = verify_load(options, report["environment"]["theme"], step["state"], mapped)
        require(load == step["load"], "样式或插件证据不符")
        image = folder / (step["name"] + ".png")
        require(not image.is_symlink() and sha256(image.read_bytes()).hexdigest() == step["sha256"], "原图已变化")
        surface = cairo.ImageSurface.create_from_png(str(image))
        require([surface.get_width(), surface.get_height()] == OUTPUT, "原图物理尺寸不符")
        if step["name"] in ("pointer", "touch"):
            require(changed(last_image, surface, step, options["scale"]), "切换导航后目标区域没有变化")
        previous, last_image = step, surface
    return report
