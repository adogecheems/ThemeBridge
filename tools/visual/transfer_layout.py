# SPDX-License-Identifier: GPL-3.0-or-later
"""独立复核双布局 columns 原始回放，比较表头高度、首行命中区和相邻行间距。"""
import argparse
import json
from math import isclose
from pathlib import Path

from themebridge.visual import NATIVE_METRICS
from .workspace import matrix
from .workspace.spec.validate import read_json


def geometry(steps):
    """初始、选中、拖动后均取同一对记录。排序后单独核对列宽和表头。"""
    frames = {step["step"]: step["state"]["objects"] for step in steps}
    height = NATIVE_METRICS["controlHeight"]
    names = ("ready", "select", "drag", "sort", "reverse", "clear")
    headers = [frames[key]["sortName"]["rect"] for key in names]
    widths = [rect[2] for rect in headers]
    heights = [rect[3] for rect in headers]
    rows, strides = [], []
    for key in names[:3]:
        first = frames[key]["row.t01"]["rect"]
        second = frames[key]["row.t02"]["rect"]
        rows.append(first[3])
        strides.append(second[1] - first[1])
    # 一些视图只上报单元格内容区。单独记录未被该读数覆盖的间隔，不把空隙推作已命中。
    gaps = [stride - row for stride, row in zip(strides, rows)]
    return dict(headerHeights=heights, columnWidths=widths, rowHeights=rows, pitches=strides,
                pitchOutsideCell=gaps,
                headerAligned=all(isclose(h, height) for h in heights),
                rowAligned=all(isclose(h, height) for h in rows),
                pitchAligned=all(isclose(d, height) for d in strides),
                resized=all(isclose(w, widths[0] - 52) for w in widths[2:]))


def column_order(steps, layout):
    """首帧和清空过滤后都从实际可见表头取数，拒绝缺失字段。"""
    expected = ["名称", "进度", "状态"] if layout == "modern" else ["名称", "大小", "进度", "状态"]
    titles = [step["state"]["values"].get("transferColumns") for step in (steps[0], steps[-1])]
    return dict(columns=titles, columnsAligned=all(row == expected for row in titles))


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
        rows[key] = dict(path=str(attempts[-1]), frames=len(steps),
                         **column_order(steps, case["layout"]), **geometry(steps))
    return dict(commit=stamp["commit"], height=NATIVE_METRICS["controlHeight"], records=rows,
                totals={field: sum(r[field] for r in rows.values())
                        for field in ("frames", "columnsAligned", "headerAligned", "rowAligned", "pitchAligned", "resized")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    data = inspect(parser.parse_args().root.resolve())
    print(json.dumps(data, ensure_ascii=False, indent=2))
    raise SystemExit(0 if all(value == len(data["records"]) for field, value in data["totals"].items()
                              if field != "frames") else 1)
