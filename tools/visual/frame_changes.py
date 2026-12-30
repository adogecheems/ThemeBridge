# SPDX-License-Identifier: GPL-3.0-or-later
"""对已按原流程核验的单案补查相邻帧，只读原图。画面变化不能证明每个控件均已重绘。"""
from hashlib import sha256
from io import BytesIO
from math import ceil, floor
from pathlib import Path

import cairo


# 场景内每个动作有唯一标识。只登记预期可见结果明确的步骤，新增步骤同图时留给人工。
_REQUIRED = {
    "columns": {"select", "drag", "sort", "reverse", "none", "clear"},
    "panels": {"small", "open-drawer", "close-drawer", "reopen", "category", "search", "details",
               "history", "return", "wide", "select", "drag", "collapse", "expand", "menu", "close"},
    "device-actions": {"expand", "disable", "enable", "send", "fold"},
    "form-draft": {"open", "keyboard", "down", "tab", "toggle", "mode", "general", "network", "left",
                   "clear", "invalid", "fix", "retain", "apply", "reopen", "change", "cancel", "unchanged", "escape"},
    "form-fields": {"open", "connections", "increase", "volume", "louder", "browse", "close", "cancel",
                    "rollback", "dismiss"},
    "form-protocol": {"open", "protocol", "last", "select", "apply", "saved", "dismiss"},
    "dialogs": {"linked", "color", "cancel-color", "font", "cancel-font", "menu", "close"},
    "menus": {"menu", "child", "parent", "dismiss", "reopen", "info", "close", "tooltip", "leave"},
    "calendar": {"select", "date"},
}
_MATRIX = {"handoff": ("search-focus", "filter"), "settings": ("modify", "apply"),
           "edit-draft": ("focus", "write")}


def _image(path, step):
    name = step.get("screenshot")
    if not isinstance(name, str) or not name or Path(name).name != name or name in (".", ".."):
        return None, "原图文件名无效"
    try:
        raw = (path / name).read_bytes()
        if sha256(raw).hexdigest() != step.get("sha256"):
            return None, "原图摘要缺失或不符"
        image = cairo.ImageSurface.create_from_png(BytesIO(raw))
    except (OSError, ValueError, cairo.Error) as exc:
        return None, f"原图无法读取或解码（{exc}）"
    size = [image.get_width(), image.get_height()]
    if size != step.get("sizePx"):
        return None, "原图尺寸与记录不符"
    return image, None


def _pixels(image, rect=None):
    # 比较解码后的四字节像素，忽略压缩、分块、时间戳等编码差异。
    data = image.get_data()
    if rect is None:
        return sha256(data).digest()
    left, top, right, bottom = rect
    stride = image.get_stride()
    digest = sha256()
    for y in range(top, bottom):
        digest.update(data[y * stride + left * 4:y * stride + right * 4])
    return digest.digest()


def _region(before, after, key):
    """列表取两帧可见交集，新提示取出现后的可见部分。边缘只计完整像素。"""
    if not before.get("xid") or before["xid"] != after.get("xid") or before["sizePx"] != after["sizePx"]:
        return None
    left, top = 0, 0
    right, bottom = before["sizePx"]
    for frame in ((before, after) if key == "list" else (after,)):
        state = frame["state"]
        obj = state["objects"].get(key)
        if not obj:
            return None
        scale = state["window"]["scale"]
        for x, y, w, h in (obj["rect"], obj.get("clip", obj["rect"])):
            left, top = max(left, ceil(x * scale)), max(top, ceil(y * scale))
            right, bottom = min(right, floor((x + w) * scale)), min(bottom, floor((y + h) * scale))
    if left < right and top < bottom:
        return [left, top, right, bottom]
    return None


def _aligned(before, after, prev, curr, key, rtl):
    """以控件内容起点对齐后取可见交集。宽度变化时排除单边新增的区域。"""
    if before.get("xid") != after.get("xid"):
        return None
    a, b = _region(before, before, key), _region(after, after, key)
    if not a or not b:
        return None

    def origin(frame):
        state = frame["state"]
        x, y, width, _ = state["objects"][key]["rect"]
        scale = state["window"]["scale"]
        return round((x + width if rtl else x) * scale), round(y * scale)

    x, y = origin(before)
    u, v = origin(after)
    dx, dy = u - x, v - y
    old = [max(a[0], b[0] - dx), max(a[1], b[1] - dy), min(a[2], b[2] - dx), min(a[3], b[3] - dy)]
    if old[0] >= old[2] or old[1] >= old[3]:
        return None
    new = [old[0] + dx, old[1] + dy, old[2] + dx, old[3] + dy]
    return dict(object=key, beforeEdgesPx=old, edgesPx=new, moved=a != b,
                same=_pixels(prev, old) == _pixels(curr, new))


def _filter_check(before, after, prev, curr, rtl):
    # handoff 搜索 sync 后第二条记录由 t02 变为 t03。光标闪烁不能替代列表重绘。
    region = _aligned(before, after, prev, curr, "list", rtl)
    if not region:
        return None, "missing", "无法比较筛选前后列表的可见区域"
    search = _aligned(before, after, prev, curr, "search", rtl)
    region["search"] = search
    if region["same"]:
        return region, "difference", "筛选后应隐藏原第二行，但列表区域像素完全相同"
    if not search:
        return region, "missing", "无法比较筛选前后搜索框的可见区域"
    if search["same"]:
        return region, "review", "列表已变化，但搜索框内容未见变化，需核对搜索文字"
    return region, None, None


def _visible_rows(state, edges):
    # 清空后可先出现 list 容器，稍后才有可点击的记录。只看本帧，不借用最终落盘状态。
    scale = state["window"]["scale"]
    count = 0
    for name, row in state["objects"].items():
        if not name.startswith("row.t") or not name[5:].isdigit():
            continue
        left, top, right, bottom = (n / scale for n in edges)
        for x, y, w, h in (row["rect"], row.get("clip", row["rect"])):
            left, top = max(x, left), max(y, top)
            right, bottom = min(x + w, right), min(y + h, bottom)
        x, y = row.get("hit", ((left + right) / 2, (top + bottom) / 2))
        if left <= x < right and top <= y < bottom:
            count += 1
    return count


def _local_check(options, before, after, prev, curr):
    scenario = options.get("scenario")
    if scenario == "handoff" and (before["step"], after["step"]) == _MATRIX["handoff"]:
        return _filter_check(before, after, prev, curr, options.get("rtl", False))
    if scenario == "columns" and after["step"] in ("sort", "reverse", "none", "clear"):
        key = "list"
    elif scenario == "form-draft" and after["step"] == "invalid":
        key = "invalid"
    else:
        return None, None, None
    edges = _region(before, after, key)
    if edges is None:
        return None, "missing", f"无法在同一窗口内核对 {key} 的可见区域"
    region = dict(object=key, edgesPx=edges, same=_pixels(prev, edges) == _pixels(curr, edges))
    if key == "list":
        if after["step"] == "clear":
            region["visibleRows"] = _visible_rows(after["state"], _region(after, after, key))
            if not region["visibleRows"]:
                return region, "difference", "清空筛选后本帧没有可见记录"
        if region["same"]:
            return region, "difference", "排序或筛选后列表区域像素完全相同"
    elif region["same"]:
        return region, "review", "新错误提示的记录位置像素没有变化，需对照实际提示位置"
    return region, None, None


def _already_small(options, frames):
    if options.get("layout") != "classic" or not options.get("sizes") or len(frames) != 3:
        return False
    start, small, wide = frames
    if wide.get("step") != "window-wide":
        return False
    xid = start.get("xid")
    original = start["state"]
    for frame in frames:
        state, window = frame["state"], frame["state"]["window"]
        if (not xid or frame.get("xid") != xid or window.get("xid") != xid
                or state.get("page") != "preferences" or not state.get("active")
                or window["scale"] != original["window"]["scale"]):
            return False
        size = [window["width"], window["height"]]
        if frame["sizePx"] != [round(d * window["scale"]) for d in size]:
            return False
        if frame is not start:
            event = frame["input"]
            if (event.get("action") != "resize" or not event.get("dispatched")
                    or event.get("beforeXid") != xid or event.get("size") != size):
                return False
    return (all(original[k] == small["state"][k] for k in ("window", "focus", "values", "objects"))
            and small["input"]["size"][0] < wide["input"]["size"][0])


def _rule(options, frames, required, allowed):
    before, after = frames[:2]
    pair = before["step"], after["step"]
    scenario = options.get("scenario")
    if (pair in required or _MATRIX.get(scenario) == pair
            or pair[1] in _REQUIRED.get(scenario, ())):
        return "required", "此操作应产生可见变化"
    if pair in allowed:
        return "allowed", "调用方已明确允许该步骤画面不变"
    if scenario == "calendar" and pair == ("select", "type"):
        if (after["input"].get("target") == "readonly"
                and "readonly" in before["state"]["objects"]["readonly"]["states"]
                and before["state"]["values"]["readonlyText"] == after["state"]["values"]["readonlyText"]):
            return "allowed", "只读框拒绝文字输入，原文保持不变"
    if scenario == "settings" and pair == ("ready", "window-small") and _already_small(options, frames):
        return "allowed", "独立首选项窗口原已是请求尺寸，随后同窗已展开"
    if scenario == "device-pair" and pair == ("window-wide", "phone"):
        if before["state"]["values"].get("device") == after["state"]["values"].get("device") == "phone":
            return "review", "原先已选中手机，需核实点击命中与选中反馈"
    return "review", "没有明确的画面变化判据"


def review_changes(path: Path, report: dict, *, required=(), allowed=()):
    """核验已完成原审的结果。附加规则为相邻步骤标识对，允许项不能覆盖必变项。

    状态 difference 表示必变画面相同或清空后无可见行，missing 表示证据缺失，review 表示待人工复核。
    pass 仅说明没有发现此类同图问题。原审的状态、命中、加载与页面检查仍然必要。
    """
    path = Path(path)
    steps = report.get("steps")
    if not report.get("complete") or not steps or report.get("error"):
        return dict(status="missing", reason="原始回放未完整结束或没有原始帧", pairs=[])
    required, allowed = set(required), set(allowed)
    pairs = []
    prev, prev_error = _image(path, steps[0])
    previous_digest = _pixels(prev) if prev is not None else None
    if len(steps) == 1:
        return dict(status="missing" if prev_error else "pass", reason=prev_error or "单帧无相邻操作", pairs=[])
    for index, after in enumerate(steps[1:]):
        before = steps[index]
        curr, curr_error = _image(path, after)
        rule, reason = _rule(report["options"], steps[index:index + 3], required, allowed)
        same = None
        region = None
        current_digest = _pixels(curr) if curr is not None else None
        if prev_error or curr_error:
            status = "missing"
            reason = "，".join(f"{frame['step']} {error}" for frame, error in
                              ((before, prev_error), (after, curr_error)) if error)
        else:
            same = before["sizePx"] == after["sizePx"] and previous_digest == current_digest
            if not same:
                status, reason = "pass", "已观察到画面变化"
            else:
                status = {"required": "difference", "allowed": "pass", "review": "review"}[rule]
                reason += "，两帧像素相同"
            region, local_status, note = _local_check(report["options"], before, after, prev, curr)
            if local_status and status != "difference":
                status, reason = local_status, note
        pairs.append(dict(before=before["step"], after=after["step"], rule=rule, status=status, same=same,
                          region=region, images=[before.get("screenshot"), after.get("screenshot")], reason=reason))
        prev, prev_error, previous_digest = curr, curr_error, current_digest
    statuses = {pair["status"] for pair in pairs}
    return dict(status=next(s for s in ("difference", "missing", "review", "pass") if s in statuses), pairs=pairs)
