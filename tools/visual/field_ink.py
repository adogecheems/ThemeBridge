# SPDX-License-Identifier: GPL-3.0-or-later
"""复查浅色设置页在同一次收窄、展开时的保存路径字形。"""
import argparse
import json
from pathlib import Path

from .compare import read_image
from .workspace.replay.audit import audit
from .workspace.spec.validate import require


def masks(image, rect, scale):
    """排除边线，按物理像素保留三档字形。以右边缘对齐，便于定位首字缺笔。"""
    x, y, w, h = rect
    left, top, right, bottom = (round(n*scale) for n in (x+4, y+4, x+w-4, y+h-4))
    width, height = image.get_width(), image.get_height()
    require(w > 8 and h > 8 and x >= 0 and y >= 0 and (x+w)*scale <= width and (y+h)*scale <= height,
            "路径框超出窗口")
    pixels = image.get_data().cast("I")
    stride = image.get_stride() // 4
    levels = {100: set(), 135: set(), 165: set()}
    for row in range(top, bottom):
        for col in range(left, right):
            value = pixels[row*stride+col]
            grey = (299*(value >> 16 & 255) + 587*(value >> 8 & 255) + 114*(value & 255) + 500) // 1000
            for threshold, points in levels.items():
                if grey < threshold:
                    points.add((col, row))
    result = {}
    for threshold, points in levels.items():
        require(points, "未读到路径文字")
        xs, ys = zip(*points)
        end, start = max(xs)+1, min(ys)
        require(min(xs) > left and end < right and start > top and max(ys)+1 < bottom,
                "路径墨迹触及取样边界")
        result[threshold] = {(u-end, v-start) for u, v in points}
    return result


def difference(small, wide):
    return {t: dict(smallWidth=-min(x for x, _ in small[t]), wideWidth=-min(x for x, _ in wide[t]),
                    missing=len(wide[t]-small[t]), extra=len(small[t]-wide[t])) for t in wide}


def inspect(folder):
    report = audit(folder)
    options = report["options"]
    require(options["scenario"] == "settings" and options.get("sizes") and not options["high_contrast"]
            and options["scheme"] == "default", "需要浅色设置页的收窄与展开回放")
    frames = {item["step"]: item for item in report["steps"]}
    areas, values, ink = [], [], []
    for key in ("window-small", "window-wide"):
        step = frames[key]
        state = step["state"]
        field = state["objects"]["path"]
        require(state["active"] and state["focus"] != "path" and field["states"] == ["normal"]
                and field["rect"] == field.get("clip", field["rect"]), key, "路径框被裁切或状态不同")
        areas.append(field["rect"])
        values.append(state["values"]["draftPath"])
        image = read_image(folder/step["screenshot"], 1, step["sizePx"])
        ink.append(masks(image, field["rect"], options["scale"]))
    require(values[0] and values[0] == values[1], "保存路径已改变或为空")
    require(areas[0][2] < areas[1][2] and areas[0][3] == areas[1][3], "路径框未展开或高度已变")
    return dict(run=report["run"], framework=options["framework"], layout=options["layout"],
                rects=areas, thresholds=difference(*ink))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    try:
        result = inspect(args.folder)
    except (KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"无法复核路径文字，{error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if any(row["missing"] or row["extra"] for row in result["thresholds"].values()):
        parser.exit(2, "收窄前后的字形有差异，请核查原图。\n")


if __name__ == "__main__":
    main()
