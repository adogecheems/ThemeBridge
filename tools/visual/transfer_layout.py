# SPDX-License-Identifier: GPL-3.0-or-later
"""独立复核双布局表格。使用 --workspace 复查七端同版列操作、分栏、工具栏和选区。"""
import argparse
import json
from math import ceil, floor, isclose, isfinite
from pathlib import Path

from themebridge.visual import NATIVE_METRICS
from .workspace import matrix
from .workspace.spec.validate import read_json


def geometry(steps, *, grid=False):
    """初始、选中、拖动后均取同一对记录。排序后单独核对列宽和表头。"""
    frames = {step["step"]: step["state"]["objects"] for step in steps}
    height = NATIVE_METRICS["controlHeight"]
    names = ("ready", "select", "drag", "sort", "reverse", "clear")
    headers = [frames[key]["sortName"]["rect"] for key in names]
    widths = [rect[2] for rect in headers]
    heights = [rect[3] for rect in headers]
    rows, cells, strides, probes = [], [], [], []
    for key in names[:3]:
        first, second = (frames[key][role] for role in ("row.t01", "row.t02"))
        cells.append(first["rect"][3])
        strides.append(second["rect"][1] - first["rect"][1])
        if not grid:
            rows.append(cells[-1])
            continue
        # 单元格框、整行分配及实际命中来自不同接口，不能用步距代替整行分配。
        pair = [item.get("gridRow", {}) for item in (first, second)]
        rows.append(pair[0].get("height"))
        probes.append(dict(
            rows=pair,
            aligned=all(row.get("top") == item["rect"][1] and row.get("height") == height
                        and item["rect"][3] == height - 1
                        for row, item in zip(pair, (first, second))),
            hit=all(type(row.get("index")) is int and row["index"] >= 0
                    and row.get("first") == row.get("last") == row["index"] for row in pair)
            and pair[0]["index"] != pair[1]["index"] and pair[0].get("next") == pair[1]["index"]))
    gaps = [stride - cell for stride, cell in zip(strides, cells)]
    return dict(headerHeights=heights, columnWidths=widths, rowHeights=rows, pitches=strides,
                cellHeights=cells, pitchOutsideCell=gaps, gridProbes=probes,
                headerAligned=all(isclose(h, height) for h in heights),
                rowAligned=all(p["aligned"] for p in probes) and all(isclose(h, height) for h in rows),
                rowHitsAligned=all(p["hit"] for p in probes) if grid else None,
                pitchAligned=all(isclose(d, height) for d in strides),
                resized=all(isclose(w, widths[0] - 52) for w in widths[2:]))


def column_order(steps, layout):
    """首帧和清空过滤后都从实际可见表头取数，拒绝缺失字段。"""
    expected = ["名称", "进度", "状态"] if layout == "modern" else ["名称", "大小", "进度", "状态"]
    titles = [step["state"]["values"].get("transferColumns") for step in (steps[0], steps[-1])]
    return dict(columns=titles, columnsAligned=all(row == expected for row in titles))


def _frames(steps):
    return {step["step"]: step["state"] for step in steps}


def _rect(state, role):
    item = state["objects"][role]
    x, y, w, h = item["rect"]
    if not all(isfinite(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
        raise ValueError(f"{role} 的实际分配无效")
    return x, y, w, h


def _inside(state, area, child):
    x, y, w, h = _rect(state, area)
    left, top, width, height = _rect(state, child)
    return (x <= left and y <= top and left + width <= x + w and top + height <= y + h)


def _visible_rows(state):
    return {role for role in state["objects"] if role.startswith("row.")}


def column_check(steps):
    states = _frames(steps)
    selection = {key: states[key]["values"]["selected"] for key in ("select", "drag", "sort", "reverse", "none", "clear")}
    empty, clear = states["none"], states["clear"]
    return dict(selection=selection, selectionRestored=all(ids == ["t01"] for ids in selection.values()),
                filterCleared=empty["values"]["filter"] == "zzz" and not _visible_rows(empty)
                and clear["values"]["filter"] == "" and bool(_visible_rows(clear)),
                visibleAfterClear=sorted(_visible_rows(clear)))


def handoff_check(steps):
    frames = _frames(steps)
    keys = ("scroll", "cancel", "narrow", "restore")
    values = {key: frames[key]["values"] for key in keys}
    positions = {key: values[key]["scroll"] for key in keys}
    # 原始滚动量可在窄窗中因视口上限暂变，复原时同时核对相同项目在列表内的实际纵坐标。
    def anchors(state):
        top = _rect(state, "list")[1]
        return {role: _rect(state, role)[1] - top for role in _visible_rows(state)}

    start, restored = anchors(frames["scroll"]), anchors(frames["restore"])
    common = sorted(start.keys() & restored.keys())
    return dict(scroll=positions, commonRows=common,
                scrollRestored=positions["scroll"] > 0 and positions["scroll"] == positions["cancel"] == positions["restore"],
                contentRestored=bool(common) and all(isclose(start[k], restored[k], abs_tol=1e-6) for k in common),
                multiselectKept=all(s["selected"] == ["t01", "t03"] for s in values.values()),
                filterKept=all(s["filter"] == "sync" for s in values.values()),
                narrowReturned=values["narrow"]["narrow"] is True and values["restore"]["narrow"] is False)


def panel_check(steps, layout):
    frames = _frames(steps)
    first, small, wide = (frames[k] for k in ("ready", "small", "wide"))
    bar = "toolbar" if layout == "classic" else "header"
    heights = {k: _rect(frames[k], bar)[3] for k in ("ready", "small", "wide")}
    report = dict(barHeights=heights, barAligned=all(isclose(h, NATIVE_METRICS["barHeight"]) for h in heights.values()),
                  restoredSize=all(first["window"][key] == wide["window"][key] for key in ("width", "height")),
                  sidebarRestored=_rect(first, "sidebar")[2] == _rect(wide, "sidebar")[2],
                  detailsVisible=_rect(wide, "details")[3] > 0,
                  historyKept=wide["values"]["detail"] == "history" and wide["values"]["selected"] == ["t01"])
    if layout == "modern":
        before, after = frames["search"], frames["return"]
        report.update(drawerClosed=all("drawer" not in frames[k]["objects"] for k in ("close-drawer", "category", "wide")),
                      narrowListReturned="list" in after["objects"] and "back" not in after["objects"],
                      queryKept=after["values"]["filter"] == wide["values"]["filter"] == "sync",
                      categoryKept=all("row.t02" not in s["objects"] and "row.t03" in s["objects"] for s in (after, wide)),
                      narrowAnchorRestored=isclose(_rect(after, "row.t01")[1] - _rect(after, "list")[1],
                                                   _rect(before, "row.t01")[1] - _rect(before, "list")[1],
                                                   abs_tol=1e-6))
        return report

    history, drag = frames["history"], frames["drag"]
    gesture = next(step for step in steps if step["step"] == "drag")["input"]["pathPx"]
    requested = (gesture[-1][1] - gesture[0][1]) / history["window"]["scale"]
    deltas = {name: _rect(drag, name)[index] - _rect(history, name)[index]
              for name, index in (("splitter", 1), ("list", 3), ("details", 3))}
    report.update(requested=requested, actual=deltas,
                  followsPointer=isclose(requested, -48) and all(
                      isclose(deltas[k], requested, abs_tol=1e-6) for k in ("splitter", "list"))
                  and isclose(deltas["details"], -requested, abs_tol=1e-6),
                  splitRestored=all(isclose(_rect(wide, k)[i], _rect(drag, k)[i], abs_tol=1e-6)
                                    for k, i in (("splitter", 1), ("details", 3), ("list", 3))),
                  sidebarToggled="sidebar" not in frames["collapse"]["objects"]
                  and "sidebar" in frames["expand"]["objects"] and "sidebar" not in small["objects"],
                  overflowReached="menu" in frames["menu"]["objects"] and "menu" not in frames["close"]["objects"],
                  barControlsVisible=all(_inside(s, "toolbar", child) for s in (first, small, wide)
                                         for child in ("overflow", "preferences")),
                  selectionKept=all(s["values"].get("selected") == ["t01"] for k, s in frames.items() if k != "ready"),
                  barSeparate=all(_rect(s, "menubar")[1] + _rect(s, "menubar")[3] <= _rect(s, "toolbar")[1]
                                  for s in (first, small, wide)))
    return report


def scan_grid(folder, steps):
    """只对传统网格的真实原图取色。命中区另由原生指针测试判定。"""
    import cairo
    samples = []
    for step in steps[:3]:
        state = step["state"]
        x, y, width, height = _rect(state, "row.t01")
        pitch = _rect(state, "row.t02")[1] - y
        gap = pitch - height
        if not isclose(gap, 1):
            return dict(gap=gap, lineConfirmed=False, samples=samples)
        scale = state["window"]["scale"]
        image = cairo.ImageSurface.create_from_png(str(folder / step["screenshot"]))
        left, right = ceil((x + 2) * scale), floor((x + width - 2) * scale)
        first = round((y + height) * scale)
        if not (0 <= left < right <= image.get_width() and 0 < first < first + scale < image.get_height()):
            raise ValueError("行间分隔的取样区超出原图")
        pixels = memoryview(image.get_data()).cast("B")
        stride = image.get_stride()

        def line(offset):
            begin = offset * stride + left * 4
            end = offset * stride + right * 4
            return [bytes(pixels[i:i + 4]) for i in range(begin, end, 4)]

        top, bottom = line(first - 1), line(first + scale)
        for row in range(first, first + scale):
            band = line(row)
            contrast = sum(c != a and c != b for a, c, b in zip(top, band, bottom)) / len(band)
            samples.append(dict(frame=step["screenshot"], physicalY=row, start=left, stop=right,
                                contrast=contrast))
    return dict(gap=1, lineConfirmed=all(s["contrast"] >= .9 for s in samples), samples=samples)


def inspect_workspace(root):
    """从同一候选包的 matrix 和 journeys 复查基本环境中的传输操作。"""
    from .workspace import joint

    stamp = joint.check(root, joint.plan(), resume=False)
    records = {}
    for scenario in ("columns", "panels", "handoff", "transfer-actions"):
        group = "journeys" if scenario in ("columns", "panels") else "matrix"
        folder = root / group
        expected = matrix.get_plan({"scenario": scenario, "sizes": group == "matrix"})["cases"]
        for key, case in expected.items():
            attempts = matrix.attempt_paths(folder, key)
            if not attempts:
                raise ValueError(f"缺少真实记录 {key}")
            path = attempts[-1]
            frames = matrix.verify_case(path, case, stamp)["steps"]
            layout = case["layout"]
            if scenario == "columns":
                result = {**column_geometry(path, frames, case), **column_check(frames)}
            elif scenario == "panels":
                result = panel_check(frames, layout)
            elif scenario == "handoff":
                result = handoff_check(frames)
            else:
                states = _frames(frames)
                result = dict(categoryRestored=states["move"]["values"]["category"] == "work"
                              and states["undo"]["values"]["category"] == "personal",
                              selectedAfterUndo=states["undo"]["values"]["selected"] == ["t01"])
            records[key] = dict(path=str(path), attempts=len(attempts), frames=len(frames), **result)
    failures = {key: [k for k, value in row.items() if value is False] for key, row in records.items()}
    return dict(commit=stamp["commit"], records=records,
                failures={key: issues for key, issues in failures.items() if issues})


def column_geometry(path, steps, case):
    layout = case["layout"]
    grid = layout == "classic" and case["framework"] in ("qt5", "qt6")
    result = {**column_order(steps, layout), **geometry(steps, grid=grid)}
    if grid:
        result["grid"] = scan_grid(path, steps)
        result["gridLineConfirmed"] = result["grid"]["lineConfirmed"]
    return result


def inspect(root):
    plan = matrix.read_plan(root)
    if plan["cases"] != matrix.get_plan({"scenario": "columns"})["cases"]:
        raise ValueError("需要柔和浅色、默认字号、1 倍的完整七端双布局 columns 计划")
    stamp = read_json(root / "build.json")
    rows = {}
    for key, case in plan["cases"].items():
        attempts = matrix.attempt_paths(root, key)
        if not attempts:
            raise ValueError(f"尚未执行 {key}")
        report = matrix.verify_case(attempts[-1], case, stamp)
        steps = report["steps"]
        rows[key] = dict(path=str(attempts[-1]), frames=len(steps), **column_geometry(attempts[-1], steps, case))
    return dict(commit=stamp["commit"], height=NATIVE_METRICS["controlHeight"], records=rows,
                totals={field: sum(r[field] for r in rows.values())
                        for field in ("frames", "columnsAligned", "headerAligned", "rowAligned", "pitchAligned", "resized")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--workspace", action="store_true", help="复查同一联合包的七端双布局表格、分栏及往返")
    args = parser.parse_args()
    data = (inspect_workspace if args.workspace else inspect)(args.root.resolve())
    print(json.dumps(data, ensure_ascii=False, indent=2))
    if args.workspace:
        raise SystemExit(1 if data["failures"] else 0)
    raise SystemExit(int(any(value is False for row in data["records"].values() for value in row.values())))
