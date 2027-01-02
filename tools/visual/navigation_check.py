# SPDX-License-Identifier: GPL-3.0-or-later
"""回放两个设置导航变体，用原图和控件框分别核对四边、图文间隔与命中。"""
import argparse
import itertools
import json
import math
from pathlib import Path
import sys

import cairo

from themebridge.navigation_runtime import settings_for_font
from themebridge.visual import FORM_MARK

from .navigation_profile import read_theme, runtime, runtime_layout, selection_color
from .workspace.replay.audit import audit
from .workspace.replay.display import FRAME_NS
from .workspace.replay.session import FRONTENDS, ROOT, run_case, write

LAYOUTS = ("modern", "classic")
VARIANTS = ("standard", "wide")
ANCHORS = ("protocol", "connections", "apply", "cancel")
FORM = (*ANCHORS, "notify", "auto", "manual", "volume", "path", "browse", "group", "footer")
THEME = ROOT / "tests/fixtures/settings.tbtheme"


def plan(scale, dark, high_contrast, rtl, large_text, pixel_probe=False, trace=False, personal=None):
    common = dict(accent="blue", style="soft", scale=scale, native=False, animations=False,
                  navigationProbe="pixels" if pixel_probe else True,
                  high_contrast=high_contrast, rtl=rtl, large_text=large_text,
                  scheme="prefer-dark" if dark else "default", scenario="settings", page=None)
    if trace:
        common.update(navigationProbe="pixels", navigationTrace=True)
    theme = read_theme(THEME)
    if personal == "expanded":
        from themebridge.catalog import load_catalog
        from themebridge.definition import resolve_theme
        theme["variants"] = resolve_theme(theme, load_catalog(ROOT).tokens, explicit_controls=True)
    elif personal == "renamed":
        theme.update(id="settings-copy", name="设置页副本")
    elif personal not in (None, "sparse"):
        raise ValueError("未知个人主题写法")
    cases = {}
    for variant, framework, layout in itertools.product(VARIANTS, FRONTENDS, LAYOUTS):
        options = dict(common, framework=framework, layout=layout)
        source = dict(theme=theme, variant=variant)
        if personal:
            options.update(style=f'user-{theme["id"]}-{variant}', catalogSource=source)
        else:
            options["navigation"] = source
        cases[f"{variant}/{framework}/{layout}"] = options
    return cases


def case_folder(root, key, options):
    variant, framework, layout = key.split("/")
    flags = [k.replace("_", "-") for k in ("high_contrast", "large_text", "rtl") if options[k]]
    condition = "-".join([options["style"], options["accent"], options["scheme"],
                          f'{options["scale"]}x', *flags])
    return root / variant / "cases" / framework / layout / "settings" / condition / "run-1"


def point(image, x, y):
    if not (0 <= x < image.get_width() and 0 <= y < image.get_height()):
        raise ValueError(f"取色点超出窗口 {x}, {y}")
    start = image.get_stride() * y + 4 * x
    pixel = int.from_bytes(image.get_data()[start:start+4], sys.byteorder)
    return f"#{pixel & 0xffffff:06x}"


def edges(image, rect, scale, width):
    """按物理像素逐层检查线外缘、线内与紧邻边线的填充。"""
    x, y, w, h = [round(v * scale) for v in rect]
    cx, cy = x + w // 2, y + h // 2
    if min(w, h) <= 2 * width * scale:
        raise ValueError("可用区域不足以核对焦点线")
    return [[point(image, *xy) for xy in ((x+i, cy), (x+w-1-i, cy), (cx, y+i), (cx, y+h-1-i))]
            for i in range(width * scale + 1)]


def matches(actual, expected):
    return all(abs(int(actual[i:i+2], 16) - int(expected[i:i+2], 16)) <= 1 for i in (1, 3, 5))


def ink(image, rect, scale, paint, part="text", *, coverage=False):
    """仅测本样例的纯色文字和符号图标。墨迹边界独立于行框，不能据此推算基线。"""
    x, y, w, h = [round(value * scale) for value in rect]
    if x < 0 or y < 0 or x + w > image.get_width() or y + h > image.get_height():
        raise ValueError(f"图文框超出窗口 {rect}")

    # 原图为 Cairo 的本机字节序。忽略与填充色接近的抗锯齿边缘。
    def channels(value):
        return tuple(int(value[i:i+2], 16) for i in (1, 3, 5))

    fg, bg = channels(paint.get(part, paint["text"])), channels(paint["fill"])
    threshold = max(abs(a-b) for a, b in zip(fg, bg))
    if not threshold:
        raise ValueError("选中项图文与填充色相同")
    data, stride = image.get_data(), image.get_stride()
    left, top, right, bottom, solid, total = w, h, -1, -1, 0, 0
    for j in range(h):
        start = (y + j) * stride + x * 4
        for i in range(w):
            offset = start + i * 4
            pixel = int.from_bytes(data[offset:offset+4], sys.byteorder)
            rgb = (pixel >> 16 & 255, pixel >> 8 & 255, pixel & 255)
            distance = max(abs(a-b) for a, b in zip(rgb, bg))
            if coverage:
                total += min(threshold, distance)
            if 2 * distance < threshold:
                continue
            left, top, right, bottom = min(i, left), min(j, top), max(i, right), max(j, bottom)
            if all(abs(a-b) <= 1 for a, b in zip(rgb, fg)):
                solid += 1
    bounds = [left, top, right-left+1, bottom-top+1] if right >= 0 else None
    result = dict(boundsPx=bounds, foregroundPixels=solid)
    if coverage:
        # 计入抗锯齿边缘，换算为逻辑像素面积。供同字形复核，不能反推字体字重。
        result["coverage"] = round(total / (threshold * scale * scale), 2)
    return result


def geometry(row, other, stacked, rtl):
    x, y, w, h = row["rect"]
    ox, oy, ow, _ = other["rect"]
    ix, iy, iw, ih = row["icon"]
    tx, ty, tw, th = row["text"]
    if stacked:
        gap = ty - iy - ih
        row_gap = x - ox - ow if rtl else ox - x - w
    else:
        gap = ix - tx - tw if rtl else tx - ix - iw
        row_gap = oy - y - h
    return dict(rect=row["rect"], icon=row["icon"], text=row["text"],
                baseline=row.get("baseline"), gap=gap, rowGap=row_gap,
                relativeBaseline=(row["baseline"] - y if "baseline" in row else None),
                clip=row.get("clip"), hit=row.get("hit"))


def group_bounds(group, title_height, *, separate=False):
    """独立标题和列表必须实际衔接。缺测或移位时保留原始差异。"""
    body = group["rect"]
    if group.get("type") != "GtkListBox":
        if separate:
            raise ValueError("独立标题分组未找到原生列表")
        return body
    title = group.get("headingRect")
    if not title:
        raise ValueError("列表分组缺少标题实测边界")
    if group.get("headingClip", title) != title:
        raise ValueError("列表分组标题被裁切")
    x, y, width, height = title
    if height != title_height or [x, y + height, width] != body[:3]:
        raise ValueError(f"标题 {title} 与列表 {body} 的实测宽度、衔接或标题高度不符")
    return [x, y, width, height + body[3]]


def surface_probes(image, boxes, navigation, layout, scale, rtl):
    """以实测外框定位非文字区域。分组边界逐层读取，颜色取自当前变体。"""
    result = {}
    paint = layout["paint"]

    def record(name, x, y, role):
        px, py = math.floor(x * scale), math.floor(y * scale)
        result[name] = dict(pointPx=[px, py], actual=point(image, px, py), expected=paint[role])

    nx, ny, nw, nh = navigation
    x, y, width, height = boxes["group"]
    title = layout["groupTitleHeight"]
    if height <= title:
        raise ValueError("分组内容区不可见")
    record("sidebar", nx + nw / 2, y + title / 2, "window")
    record("title", x + width / 2, y + title / 2, "window")
    card = [x, y + title, width, height - title]
    for i, colors in enumerate(edges(image, card, scale, paint["stroke"])):
        color = paint["border" if i < paint["stroke"] * scale else "card"]
        for edge, actual in zip(("left", "right", "top", "bottom"), colors):
            result[f"card.{edge}.{i}"] = dict(actual=actual, expected=color)
    left, top, w, h = boxes["footer"]
    line = left + w * (0.75 if rtl else 0.25)
    record("footer", line, top + h / 2, "card")
    for i in range(paint["stroke"] * scale + 1):
        record(f"footer.top.{i}", line, top + i / scale,
               "border" if i < paint["stroke"] * scale else "card")
    for name in ("browse", "cancel", "apply", "path", "connections", "protocol"):
        left, top, w, h = boxes[name]
        # 顶沿下方避开圆角、文字、输入光标和步进按钮分隔线。
        record(name, left + w / 3, top + paint["stroke"] + 3, "accent" if name == "apply" else "button")
    return result


def selection_probes(image, boxes, layout, scale, rtl, fill):
    """在勾号上侧、单选环和滑轨起始段取样，避开轮廓、文字和滑块。"""
    probes = {}
    side = layout["indicatorSize"]
    for name in ("notify", "auto", "volume"):
        x, y, w, h = boxes[name]
        if name == "volume":
            # 此页的初值为 60%，在轨道前四分之一内取两点。
            offsets = ((w / 5, 0), (w / 4, 0))
        else:
            pad = layout["actionPadding"] if name == "notify" else 0
            offsets = [(pad + side * u, -side * 0.325) for u in (0.45, 0.55)]
        for index, (dx, dy) in enumerate(offsets):
            px = math.ceil((x + w - dx) * scale) - 1 if rtl else math.floor((x + dx) * scale)
            py = math.floor((y + h / 2 + dy) * scale)
            probes[f"{name}.selected.{index}"] = dict(pointPx=[px, py], actual=point(image, px, py),
                                                       expected=fill)
    return probes


def check_mark(image, box, layout, scale, rtl, fill):
    """按主题中心线检查勾号。镜像布局只移动指示器，不能反转笔画。"""
    x, y, width, height = box
    side, pad = layout["indicatorSize"], layout["actionPadding"]
    unit = side / FORM_MARK["size"]
    left = (x + width - pad - side if rtl else x + pad) * scale
    top = (y + (height - side) / 2) * scale
    radius = FORM_MARK["stroke"] * unit / 2
    path = [(u * unit, v * unit) for u, v in FORM_MARK["tick"]]

    def distance(u, v, a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        rx, ry = u - a[0], v - a[1]
        t = min(1, max(0, (rx * dx + ry * dy) / (dx * dx + dy * dy)))
        return math.hypot(rx - t * dx, ry - t * dy)

    def contrast(color):
        return max(abs(int(color[i:i+2], 16) - int(fill[i:i+2], 16)) for i in (1, 3, 5))

    strength = contrast(layout["paint"]["onAccent"])
    if not strength:
        raise ValueError("复选框勾号与填充色相同")
    # 只检查指示器内区。若中心到轮廓的距离大于半条像素对角线，
    # 该像素整体在轮廓同一侧，不能用边缘抗锯齿解释缺笔或额外的笔画。
    margin = math.sqrt(0.5) / scale
    missing, extra = [], []
    total = 0
    for py in range(math.ceil(top + 3 * unit * scale), math.floor(top + (side - 3 * unit) * scale)):
        for px in range(math.ceil(left + 2 * unit * scale), math.floor(left + (side - 2 * unit) * scale)):
            u, v = (px + .5 - left) / scale, (py + .5 - top) / scale
            offset = min(distance(u, v, a, b) for a, b in zip(path, path[1:])) - radius
            amount = min(strength, contrast(point(image, px, py)))
            total += amount
            if offset < -margin and amount * 2 < strength:
                missing.append([px, py])
            if offset > margin and amount * 2 >= strength:
                extra.append([px, py])
    return dict(coverage=round(total / (strength * scale ** 2), 2), missing=missing, extra=extra)


def track_probes(image, box, scale, rtl, fill, paint):
    """在滑块两侧沿垂线读出四个逻辑像素及上下相邻的卡片底色。"""
    x, y, w, h = box
    top = round((y + h / 2 - 2) * scale)
    height = round(4 * scale)
    probes = {}
    for segment, ratio, color in (("filled", 0.25, fill), ("trough", 0.75, paint["border"])):
        px = math.ceil((x + w * (1 - ratio)) * scale) - 1 if rtl else math.floor((x + w * ratio) * scale)
        for offset in range(-1, height + 1):
            py = top + offset
            expected = color if 0 <= offset < height else paint["card"]
            probes[f"volume.{segment}.{offset}"] = dict(pointPx=[px, py], actual=point(image, px, py),
                                                         expected=expected)
    return probes


def stepper_probes(image, box, layout, scale, rtl):
    """从数值框的尾边向内数两段，核对两条线及各自紧邻的底色。"""
    x, y, w, h = (round(n * scale) for n in box)
    paint = layout["paint"]
    width = layout["spinStepWidth"] * scale
    stroke = paint["stroke"] * scale
    if width <= stroke + 1 or w <= width * 2 or h < 4 * (stroke + 1):
        raise ValueError("数值框没有独立的步进区或可核对的分隔线")
    readings = {}
    for part, index in (("up", 1), ("down", 2)):
        for edge, py in (("top", y + h // 4), ("bottom", y + h - 1 - h // 4)):
            for offset in range(-1, stroke + 1):
                distance = index * width - 1 - offset
                px = x + distance if rtl else x + w - 1 - distance
                expected = paint["border" if 0 <= offset < stroke else "button"]
                readings[f"connections.{part}.{edge}.{offset}"] = dict(
                    pointPx=[px, py], actual=point(image, px, py), expected=expected)
    return readings


def control_edge_probes(image, name, box, paint, scale):
    """高对比度控件的描边须从外框起算，不能在宿主边框内再画一圈。"""
    x, y, w, h = (round(n * scale) for n in box)
    stroke = paint["stroke"] * scale
    if min(w, h) <= 3 * (stroke + 1):
        raise ValueError(f"{name} 没有足够的空间核对描边")
    result = {}
    # 上下沿避开步进区分隔线。相邻的内外两层用来排除描边加粗或向外扩张。
    for i in range(-1, stroke + 1):
        role = "card" if i < 0 else "button" if i == stroke else "border"
        points = ((x + i, y + h // 2), (x + w - 1 - i, y + h // 2),
                  (x + w // 3, y + i), (x + w // 3, y + h - 1 - i))
        for side, (px, py) in zip(("left", "right", "top", "bottom"), points):
            result[f"{name}.edge.{side}.{i}"] = dict(
                pointPx=[px, py], actual=point(image, px, py), expected=paint[role])
    return result


def handle_probes(image, box, layout, scale, rtl):
    """高对比度轨道与手柄填充色相反。避开圆弧的抗锯齿，检查手柄中心和两侧。"""
    x, y, w, h = box
    size = layout["indicatorSize"]
    # 固定工作区的音量起点是 60%，中心可移动范围扣除手柄和两端各 2 像素的留白。
    travel = w - size - 4
    if travel < size or h < size:
        raise ValueError("音量滑块没有足够的显示空间")
    center = x + w / 2 + (-0.1 if rtl else 0.1) * travel
    result = {}
    for label, dx, dy in (("center", 0, 0), ("left", -1, 0), ("right", 1, 0),
                          ("top", 0, -1), ("bottom", 0, 1)):
        px = math.floor((center + dx * size / 4) * scale)
        py = math.floor((y + h / 2 + dy * size / 4) * scale)
        result[f"volume.handle.{label}"] = dict(pointPx=[px, py], actual=point(image, px, py),
                                               expected=layout["paint"]["onAccent"])
    return result


def footer_margins(boxes):
    """分别测量两个按钮的上下净距，不能仅由页脚和按钮的高度推断居中。"""
    _, top, _, height = boxes["footer"]
    margins = {}
    for key in ("apply", "cancel"):
        _, y, _, h = boxes[key]
        margins[key] = [y - top, top + height - y - h]
    return margins


def heading_ink(image, layout, scale):
    """核对现代设置页中央的标题墨迹。两侧窗口按钮由整窗检查另验。"""
    w = image.get_width() / scale
    height = layout["barHeight"]
    left = int(w / 4)
    paint = layout["paint"]
    box = [left, 0, w - 2 * left, height]
    result = ink(image, box, scale, dict(text=paint["text"], fill=paint["window"]))
    if result["boundsPx"] is not None:
        x, y, width, h = result["boundsPx"]
        x += left * scale
        result["boundsPx"] = [x, y, width, h]
        result["offset"] = (x + width / 2) / scale - w / 2
    return result


def form_text_ink(image, boxes, form, scale, rtl):
    """从实测表单框读取标题、操作与选中值，排除描边和下拉箭头。"""
    paint = form["paint"]
    results = {}
    for key in ("group", "protocol", "browse", "cancel", "apply"):
        x, y, width, height = boxes[key]
        if key == "group":
            # 加宽导航可能移动整组。始终从文字起始侧量相同跨度。
            span = min(width, 2 * form["comboWidth"])
            rect = [x + width - span if rtl else x, y, span, form["groupTitleHeight"]]
            fill = "window"
        else:
            inset = max(paint["stroke"] + 1, form["buttonSpacing"])
            tail = 2 * form["buttonPadding"] if key == "protocol" else inset
            rect = [x + (tail if rtl else inset), y + inset, width - inset - tail, height - 2 * inset]
            fill = "accent" if key == "apply" else "button"
        if min(rect[2:]) <= 0:
            raise ValueError(f"{key} 缺少可见文字区域 {rect}")
        colors = dict(text=paint["onAccent" if key == "apply" else "text"], fill=paint[fill])
        results[key] = ink(image, rect, scale, colors, coverage=True)
    return results


def form_heights(form):
    """固定样例逐项核实实际控件框，避免行距相同却有控件高低不齐。"""
    fields = ("protocol", "connections", "apply", "cancel", "auto", "manual", "volume", "path", "browse")
    return dict(dict.fromkeys(fields, form["controlHeight"]), notify=form["actionHeight"],
                footer=form["controlHeight"] + 2 * form["actionPadding"])


def measure(folder, report):
    options = report["options"]
    scale = options["scale"]
    compiled = json.loads(runtime(options)[0])
    items = {s["step"]: s for s in report["steps"]}
    errors, readings = [], {}

    def check(ok, message):
        if not ok:
            errors.append(message)

    for name, prefix, orientation in (("horizontal", "nav", "horizontal"),
                                      ("vertical", "stacked", "vertical"),
                                      ("network", "stacked", "vertical")):
        step = items[name]
        pointer = name == "network"
        key = prefix + (".network" if pointer else ".general")
        state = step["state"]
        objects = state["objects"]
        row = objects[key]
        values = compiled[orientation]["values"]
        paint = compiled[orientation]["states"]["selected+hover" if pointer else "selected+focus"]
        check("selected" in row["states"], name + " 选区未命中")
        check(state["active"], name + " 窗口失活")
        if pointer:
            check("hover" in row["states"], name + " 指针未进入")
            p = step["input"]["pointPx"]
            origin = step["originPx"]
            x, y, w, h = row["rect"]
            check(all(start * scale <= pixel - off < (start + length) * scale
                      for pixel, off, start, length in zip(p, origin, (x, y), (w, h))),
                  name + " 点击坐标未落入记录的导航项")
            sample = {"clickPx": p, "rect": row["rect"]}
        else:
            check(state["focus"] == key, name + " 键盘焦点错误")
            sample = geometry(row, objects[prefix + ".network"], orientation == "vertical", options["rtl"])
            for field in ("gap", "rowGap"):
                check(sample[field] == values[field], f"{name} {field} {sample[field]}，预期 {values[field]}")
            check(row["icon"][2:] == [values["iconSize"]] * 2, name + " 图标尺寸偏差")
            check(row["rect"][3] >= values["minHeight"], name + " 小于最小高度")
            x, y, w, h = row["rect"]
            ix, iy, iw, ih = row["icon"]
            if orientation == "horizontal":
                start = x + w - ix - iw if options["rtl"] else ix - x
                check(start == values["paddingX"], f"图标内距 {start}，预期 {values['paddingX']}")
                check(iy - y == (h - ih) // 2, "水平导航图标未居中")
            else:
                check(ix - x == (w - iw) // 2, "纵向导航图标未居中")
            for part in ("text", "icon"):
                x, y, w, h = row["rect"]
                a, b, c, d = row[part]
                check(c > 0 and d > 0 and x <= a <= a+c <= x+w and y <= b <= b+d <= y+h,
                      f"{name} {part} 越过选区")
        image = cairo.ImageSurface.create_from_png(str(folder / step["screenshot"]))
        for part in ("text", "icon"):
            detail = ink(image, row[part], scale, paint, part)
            sample[part + "Ink"] = detail
            check(detail["foregroundPixels"] > 0, f"{name} {part} 未检测到前景色 {paint.get(part, paint['text'])}")
        width = values["focusWidth"]
        sample["edges"] = edges(image, row["rect"], scale, width)
        for index, pixels in enumerate(sample["edges"]):
            expected = paint["fill" if pointer or index == width * scale else "focus"]
            check(all(matches(pixel, expected) for pixel in pixels),
                  f"{name} 第 {index} 层四边 {pixels}，预期 {expected}")
        if row.get("clip", row["rect"]) != row["rect"]:
            errors.append(name + " 导航项部分被裁切")
        readings[name] = sample
    if options.get("navigationProbe") == "pixels":
        readings["hitDifferences"] = hit_differences(report["navigationHits"], compiled)
        errors.extend(readings["hitDifferences"])
    # 预览输入保持原始主题下限。独立按约定的 96 dpi 复算，不能把预期高度传给被测后端。
    points = 16 if options["large_text"] else 11
    check(report["environment"].get("font") == f"Adwaita Sans {points}", "实窗字号与计划不符")
    form = settings_for_font(runtime_layout(options), points * 96 / 72)
    fields = items["network"]["state"]["objects"]
    # 旧样例按分区换页，优先在已切入网络页的同一帧核对两行和按钮。
    boxes = {name: fields[name]["rect"] for name in ANCHORS}
    a, b = boxes["protocol"], boxes["connections"]
    pitch = b[1] + b[3] / 2 - a[1] - a[3] / 2
    check(pitch == form["actionHeight"], f"单行控件中心距 {pitch}，预期 {form['actionHeight']}")
    left, right = sorted((boxes["apply"], boxes["cancel"]))
    space = right[0] - left[0] - left[2]
    check(space == form["buttonSpacing"], f"底部按钮净距 {space}，预期 {form['buttonSpacing']}")
    # 宽度可随内容区自然伸缩，因此四个定位点用于单字段对照，全表用于同一变体的跨框架对照。
    all_boxes = {name: fields.get(name, {}).get("rect") for name in FORM}
    expected_heights = form_heights(form)
    for name, box in all_boxes.items():
        check(box is not None, f"{name} 表单控件没有可见读数")
        if box is not None and name in expected_heights:
            expected = expected_heights[name]
            check(box[3] == expected, f"{name} 高度 {box[3]}，预期 {expected}")
        if name in fields and fields[name].get("clip", box) != box:
            errors.append(f"{name} 表单控件被裁切")
    group = fields.get("group", {})
    if all_boxes["group"] is not None:
        try:
            all_boxes["group"] = group_bounds(group, form["groupTitleHeight"],
                                              separate=FRONTENDS[options["framework"]] == "gtk4")
        except ValueError as error:
            errors.append(str(error))
    readings["form"] = dict(boxes=boxes, allBoxes=all_boxes, pitch=pitch, buttonSpacing=space,
                            groupParts={k: group[k] for k in ("type", "rect", "headingRect", "headingClip")
                                        if k in group})
    if all_boxes["footer"]:
        margins = readings["form"]["margins"] = footer_margins(all_boxes)
        for key, value in margins.items():
            check(value == [form["actionPadding"]] * 2,
                  f"{key} 上下外距 {value}，预期各 {form['actionPadding']}")
    if all(all_boxes.values()) and "paint" in form:
        captions = readings["formText"] = form_text_ink(image, all_boxes, form, scale, options["rtl"])
        for name, caption in captions.items():
            check(caption["boundsPx"] is not None, f"{name} 文字区域无可见墨迹")
        readings["surfaces"] = surface_probes(image, all_boxes, fields["nav.general"]["rect"],
                                               form, scale, options["rtl"])
        for name in ("notify", "auto"):
            check("selected" in fields[name]["states"], f"{name} 未选中，不能核实选中颜色")
        check(items["network"]["state"]["values"].get("draftVolume") == 60, "滑块初值错误")
        fill = selection_color(options, form)
        mark = readings["checkMark"] = check_mark(image, all_boxes["notify"], form, scale, options["rtl"], fill)
        check(not mark["missing"] and not mark["extra"],
              f'复选框勾号缺失 {len(mark["missing"])} 个像素，轮廓外多 {len(mark["extra"])} 个像素')
        readings["surfaces"].update(selection_probes(image, all_boxes, form, scale, options["rtl"], fill))
        readings["surfaces"].update(track_probes(image, all_boxes["volume"], scale, options["rtl"],
                                                 fill, form["paint"]))
        if "spinStepWidth" in form:
            readings["surfaces"].update(stepper_probes(image, all_boxes["connections"], form, scale, options["rtl"]))
        if options["high_contrast"]:
            for name in ("path", "protocol", "connections", "browse", "cancel"):
                readings["surfaces"].update(control_edge_probes(image, name, all_boxes[name], form["paint"], scale))
            readings["surfaces"].update(handle_probes(image, all_boxes["volume"], form, scale, options["rtl"]))
        if options["layout"] == "modern":
            heading = readings["heading"] = heading_ink(image, form, scale)
            check(heading["boundsPx"] is not None, "顶栏中央缺少标题")
            if heading["boundsPx"] is not None:
                check(abs(heading["offset"]) <= 1, f"标题墨迹中心偏移 {heading['offset']} 逻辑像素")
                check(heading["boundsPx"][2] < image.get_width() // 2, "标题墨迹越出取样区")
                check(heading["foregroundPixels"] > 0, "标题未检测到指定的前景色")
        for name, sample in readings["surfaces"].items():
            check(matches(sample["actual"], sample["expected"]),
                  f"{name} 实窗颜色 {sample['actual']}，预期 {sample['expected']}")
    return dict(measurements=readings, differences=errors, frames=len(report["steps"]),
                hitEvents=len(report.get("navigationHits", ())))


def hit_differences(events, compiled):
    """同时保留控件上报值和可见反馈，任一不符都不能通过。"""
    errors = []
    for i, event in enumerate(events):
        inside = i % 2 == 0
        row = compiled["horizontal" if event["key"].startswith("nav.") else "vertical"]
        fill = row["states"]["hover" if inside else "normal"]["fill"]
        label = f'{event["key"]} {event["edge"]} {"内" if inside else "外"}'
        if "targetMs" in event and event["captureNs"] - event["targetMs"] * 1_000_000 > FRAME_NS:
            errors.append(f"{label} 命中采集迟于目标时点超过一帧")
        if event["hover"] != inside or event["seq"] <= event["before"]:
            errors.append(f"{label} 快照未确认悬停变化")
        if not all(matches(color, fill) for color in event["colors"]):
            errors.append(f'{label} 实窗颜色 {event["colors"]}，预期 {fill}')
    return errors


def compare(a, b):
    """宽间隔只增加横排图文间隔。容器自然宽可增长，另记整项尺寸。"""
    errors = []
    for orientation in ("horizontal", "vertical"):
        first, second = (sample["measurements"][orientation] for sample in (a, b))
        if second["gap"] - first["gap"] != (4 if orientation == "horizontal" else 0):
            errors.append(orientation + " 间隔变化不符")
        if (first["rowGap"] != second["rowGap"] or first["rect"][3] != second["rect"][3]
                or first["relativeBaseline"] != second["relativeBaseline"]
                or first["icon"][2:] != second["icon"][2:] or first["edges"] != second["edges"]):
            errors.append(orientation + " 其他参数受影响")
        for field in ("textInk", "iconInk"):
            if first[field] != second[field]:
                errors.append(orientation + " 图文颜色或墨迹范围受影响 " + field)
        if orientation == "vertical" and first["rect"][2] != second["rect"][2]:
            errors.append("纵排宽度受影响")
    if a["measurements"]["form"]["boxes"] != b["measurements"]["form"]["boxes"]:
        errors.append("仅改变横排间隔时表单控件的位置或尺寸改变")
    if a["measurements"].get("heading") != b["measurements"].get("heading"):
        errors.append("仅改变横排间隔时顶栏标题墨迹改变")
    if a["measurements"].get("formText") != b["measurements"].get("formText"):
        errors.append("仅改变横排间隔时表单文字墨迹改变")
    if a["measurements"].get("checkMark") != b["measurements"].get("checkMark"):
        errors.append("仅改变横排间隔时复选框勾号改变")
    for field in ("pitch", "buttonSpacing"):
        if a["measurements"]["form"][field] != b["measurements"]["form"][field]:
            errors.append("单独修改图文间隔影响表单 " + field)
    return errors


def review(root, cases):
    results, failed, pairs = {}, {}, {}
    common, builds = {}, {}
    for key, options in cases.items():
        folder = case_folder(root, key, options)
        try:
            report = audit(folder)
            if report["options"] != options:
                raise ValueError("采集条件与计划不符")
            build = report["build"]
            framework = options["framework"]
            for field in ("bundle", "spec"):
                if common.setdefault(field, build[field]) != build[field]:
                    raise ValueError(f"跨窗口 {field} 不同")
            # 两个变体共用一份源文件，每个选择快照已在逐案复核时单独校验。
            identity = {k: v for k, v in build.items() if k not in ("navigation", "catalogSelection")}
            if builds.setdefault(framework, identity) != identity:
                raise ValueError("同框架样例、加载器或二进制已变化")
            results[key] = measure(folder, report)
        except (OSError, KeyError, ValueError, TypeError, RuntimeError, cairo.Error) as error:
            failed[key] = str(error)
    for framework, layout in itertools.product(FRONTENDS, LAYOUTS):
        key = f"{framework}/{layout}"
        a, b = (results.get(f"{name}/{key}") for name in VARIANTS)
        pairs[key] = compare(a, b) if a and b else ["变体对照不完整"]
    # 单端满足主题约束也可能在另一端出现固定偏差。保留全部原始读数，不能以平均值抵消。
    comparisons, baselines = {}, {}
    for variant, layout in itertools.product(VARIANTS, LAYOUTS):
        by_framework = {f: results[f"{variant}/{f}/{layout}"]["measurements"] for f in FRONTENDS
                        if f"{variant}/{f}/{layout}" in results}
        if len(by_framework) != len(FRONTENDS):
            comparisons[f"{variant}/{layout}"] = ["缺少框架"]
            continue
        fields = {}
        for name in ("horizontal", "vertical"):
            raw = {key: rows[name]["relativeBaseline"] for key, rows in by_framework.items()}
            scale = cases[f"{variant}/gtk3/{layout}"]["scale"]
            baselines[f"{variant}/{layout}/{name}"] = dict(
                unavailable=[key for key, value in raw.items() if value is None],
                logical={key: n for key, n in raw.items() if n is not None},
                physical={key: math.floor(n * scale + .5) for key, n in raw.items() if n is not None})
            for framework, rows in by_framework.items():
                r = rows[name]
                x, y, w, h = r["rect"]
                values = dict(origin=[x, y], size=[w, h], baseline=r["relativeBaseline"],
                              icon=[r["icon"][0]-x, r["icon"][1]-y],
                              iconInkPx=r["iconInk"]["boundsPx"], textInkPx=r["textInk"]["boundsPx"],
                              text=[r["text"][0]-x, r["text"][1]-y])
                for field, value in values.items():
                    fields.setdefault(f"{name}.{field}", {})[framework] = value
        for framework, rows in by_framework.items():
            # 固定内容和字号下，字重不同的两行文字也可能具有相同的墨迹边界。
            for name in ("horizontal", "vertical", "network"):
                fields.setdefault(name + ".textPixels", {})[framework] = rows[name]["textInk"]["foregroundPixels"]
            for part, box in rows["form"]["allBoxes"].items():
                fields.setdefault("form." + part, {})[framework] = box
        comparisons[f"{variant}/{layout}"] = {
            k: v for k, v in fields.items()
            if None in v.values() or any(x != v["gtk3"] for x in v.values())
        }
    breakdown = {
        group: sum(not isinstance(items, dict) or any(k.startswith(prefix) for k in items)
                   for items in comparisons.values())
        for group, prefix in (("navigation", ("horizontal.", "vertical.", "network.")),
                              ("anchors", tuple("form." + key for key in ANCHORS)),
                              ("form", "form."))
    }
    differences = sum(bool(r["differences"]) for r in results.values())
    pair_errors = sum(map(bool, pairs.values()))
    return dict(cases=results, failures=failed, pairs=pairs, builds=builds, crossFramework=comparisons,
                baselines=baselines, crossDifferences=breakdown,
                counts=dict(planned=len(cases), measured=len(results), failed=len(failed),
                            frames=sum(r["frames"] for r in results.values()),
                            hitEvents=sum(r["hitEvents"] for r in results.values()),
                            differences=differences, pairErrors=pair_errors,
                            crossFramework=sum(map(bool, comparisons.values()))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="当前工作树 build/ 下的新目录")
    parser.add_argument("--audit", action="store_true", help="只复核，沿用原计划")
    parser.add_argument("--scale", type=int, choices=(1, 2), default=1)
    parser.add_argument("--personal", choices=("sparse", "expanded", "renamed"),
                        help="通过个人主题导入验证精简写法、写全继承值或改名副本")
    parser.add_argument("--trace", action="store_true", help="按 24、64、120、240 毫秒记录悬停原图及快照")
    parser.add_argument("--pixel-probe", action="store_true", help="逐点保留原图，对照状态与悬停色")
    for key in ("dark", "high-contrast", "rtl", "large-text"):
        parser.add_argument("--" + key, action="store_true")
    args = vars(parser.parse_args())
    root = args.pop("output").resolve()
    if not root.is_relative_to((ROOT / "build").resolve()) or root == (ROOT / "build").resolve():
        parser.error("请在 build/ 下指定独立目录")
    if args.pop("audit"):
        request = json.loads((root / "plan.json").read_text())
        cases = plan(**request["conditions"])
        if cases != request["cases"]:
            parser.error("计划不完整或输入已改变")
    else:
        cases = plan(**args)
        root.mkdir(parents=True)
        write(root / "plan.json", dict(conditions=args, cases=cases))
        for key, options in cases.items():
            try:
                run_case(options, case_folder(root, key, options))
                print(key, "操作完成", flush=True)
            except (OSError, ValueError, RuntimeError) as exc:
                print(key, exc, file=sys.stderr, flush=True)
    summary = review(root, cases)
    write(root / "measurements.json", summary)
    print("导航专项", summary["counts"])
    return int(any(summary["counts"][key] for key in ("failed", "differences", "pairErrors", "crossFramework")))


if __name__ == "__main__":
    sys.exit(main())
