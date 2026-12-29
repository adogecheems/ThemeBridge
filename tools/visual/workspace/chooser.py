# SPDX-License-Identifier: GPL-3.0-or-later
"""文件选择器的实测区域。仅观察当前对话框，不设置控件属性。"""


def gtk_parts(dialog, gtk, descend, describe):
    """两代 GTK 都从已映射的目录侧栏和接受、取消响应按钮出发。"""
    parts = {}
    side = next((w for w in descend(dialog) if w.__gtype__.name == "GtkPlacesSidebar"
                 and w.get_mapped()), None)
    if side and (item := describe(side)):
        parts["sidebar"] = item
        row = next((w for w in descend(side) if isinstance(w, gtk.ListBoxRow) and w.get_visible()), None)
        if row and row.get_mapped():
            if row.get_allocated_width() <= 1 and row.get_allocated_height() <= 1:
                parts["firstRow"] = dict(pending=True, reason="首行已映射，尚未分配有效空间")
            elif item := describe(row):
                item["geometrySource"] = "GtkImage + Pango" if gtk.get_major_version() == 3 else "GtkImage + GtkLabel"
                parts["firstRow"] = item

    cancel = dialog.get_widget_for_response(gtk.ResponseType.CANCEL)
    accept = dialog.get_widget_for_response(gtk.ResponseType.ACCEPT)
    if not cancel or not accept:
        return parts
    buttons = [describe(w) for w in (cancel, accept)]
    if not all(buttons):
        return parts
    group = cancel.get_parent()
    while group and group != dialog and not accept.is_ancestor(group):
        group = group.get_parent()
    if group and group != dialog and (item := describe(group)):
        parent = group
        while parent and parent != dialog:
            if isinstance(parent, gtk.HeaderBar):
                item["headerBar"] = True
                break
            parent = parent.get_parent()
        item["actions"] = [button["rect"] for button in buttons]
        parts["buttons"] = item
    return parts


def _overlap(*rectangles):
    from .measure.geometry import edges

    left, top, right, bottom = zip(*(edges(rect) for rect in rectangles))
    if max(left) >= min(right) or max(top) >= min(bottom):
        raise ValueError("部位超出可见区域")


def _margins(rect, outer, name):
    from .measure import layout_metrics

    metrics = layout_metrics({"rect": rect}, outer)
    return {name + key[5:]: value for key, value in metrics.items() if key.startswith("outer.")}


def _button_group(result, part, dialog, cancel):
    from .measure.geometry import edges

    actions = part.get("actions")
    if not isinstance(actions, list) or len(actions) < 2:
        raise ValueError("未读到成组的操作按钮")
    centers = []
    for rect in actions:
        _overlap(rect, part["rect"], dialog)
        x, y, w, h = rect
        centers.append((x + w / 2, y + h / 2))
    if cancel and cancel.get("rect") not in actions:
        raise ValueError("按钮组未包含当前取消按钮")
    xs, ys = zip(*centers)
    if max(xs) == min(xs) and max(ys) == min(ys):
        raise ValueError("操作按钮重叠，无法判断排列")
    left, top, right, bottom = zip(*(edges(rect) for rect in actions))
    union = [min(left), min(top), max(right) - min(left), max(bottom) - min(top)]
    # 容器可能带有伸展的空白区，另记实际操作按钮并集到对话框的距离。
    result["metrics"].update(_margins(union, dialog, "actions"))
    x, y, w, h = dialog
    horizontal = max(xs) - min(xs) >= max(ys) - min(ys)
    if horizontal:
        position = "top" if min(ys) + max(ys) < 2 * y + h else "bottom"
    else:
        position = "left" if min(xs) + max(xs) < 2 * x + w else "right"
    result["position"] = position
    if part.get("headerBar"):
        result["headerBar"] = True
        result["reason"] = "框架使用标题栏操作，按实际标题栏位置记录"
    else:
        result["reason"] = {"top": "顶部横排", "bottom": "底部横排",
                            "left": "左侧纵排", "right": "右侧纵排"}[position]


def review(dialog):
    """从 choose 步的状态独立读取布局，不以目标值或取消按钮反推其余区域。"""
    from .measure import layout_metrics

    objects = dialog.get("objects") or {}
    values = dialog.get("values") or {}
    parts = values.get("chooserParts")
    parts = parts if isinstance(parts, dict) else {}
    window = dialog.get("window") or {}
    canvas = [0, 0, window.get("width"), window.get("height")]
    frame = (objects.get("chooser") or {}).get("rect")
    direction = (dialog.get("load") or {}).get("direction", "ltr")
    cancel = objects.get("chooserCancel")
    records = {}
    row, side = parts.get("firstRow"), parts.get("sidebar")
    items = (("chooserSidebar", side), ("chooserFirstRow", row), ("chooserRowContent", row),
             ("chooserButtons", parts.get("buttons")), ("chooserCancelEdges", cancel))
    for name, part in items:
        try:
            if not frame or values.get("choosing") is False:
                raise ValueError("未映射文件选择器")
            if not isinstance(part, dict) or not part.get("rect"):
                message = part.get("reason") if isinstance(part, dict) else None
                raise ValueError(message or "未观测到可见部位")
            rect = part["rect"]
            visible = part.get("clip", rect)
            _overlap(rect, visible, frame, canvas)
            geometry = {"rect": rect, "clip": visible}
            if name == "chooserRowContent":
                if not part.get("icon") or not part.get("text"):
                    raise ValueError("首行缺少可验证的图标或文字分配")
                for key in ("icon", "text"):
                    _overlap(part[key], rect, visible, frame, canvas)
                    geometry[key] = part[key]
                if "baseline" in part:
                    geometry["baseline"] = part["baseline"]
            metrics = layout_metrics(geometry, frame, direction=direction)
            metrics.update(_margins(rect, canvas, "window"))
            if name in ("chooserFirstRow", "chooserRowContent"):
                if not isinstance(side, dict) or not side.get("rect"):
                    raise ValueError("缺少所属侧栏")
                _overlap(rect, visible, frame, canvas, side["rect"], side.get("clip", side["rect"]))
                metrics.update(_margins(rect, side["rect"], "sidebar"))
            source = part.get("geometrySource") if name == "chooserRowContent" else None
            result = dict(status="observed", metrics=metrics, reason="已读取实际分配",
                          source=source or part.get("type", "控件").split("_QMLTYPE_", 1)[0])
            if name == "chooserRowContent":
                result["reason"] = "图标和文字的布局范围，未提取着色像素"
            if name == "chooserButtons":
                _button_group(result, part, frame, cancel)
            records[name] = result
        except (ValueError, TypeError, AttributeError) as error:
            records[name] = dict(status="missing", metrics={}, reason=str(error))
    return records
