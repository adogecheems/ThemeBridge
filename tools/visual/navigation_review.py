# SPDX-License-Identifier: GPL-3.0-or-later
"""独立核对原生侧栏的操作、几何、原图和离线绘制结果。"""
import argparse
from copy import deepcopy
import json
from math import pi
from pathlib import Path
import subprocess
import sys

import cairo

ROOT = Path(__file__).resolve().parents[2]
# 依据操作次序独立给定选中行和反馈，不能用被测状态反推预期。
SEQUENCE = {
    "selected": (0, "selected"), "hover": (0, "selected+hover"),
    "pressed": (0, "selected+pressed"), "release": (0, "selected+hover"),
    "away": (0, "selected"), "down": (1, "selected+focus"), "up": (0, "selected+focus"),
    "pointer": (0, "selected+hover+focus"), "mouse-down": (0, "selected+pressed+focus"),
    "mouse-up": (0, "selected+hover+focus"), "other": (1, "selected+focus"),
    "back": (0, "selected+focus"), "plain": (0, "selected+focus"),
    "host8": (0, "selected+focus"), "host24": (0, "selected+focus"),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def inspect_theme(fixture, state, orientation="horizontal", *, text_width=55, width=240):
    command = [sys.executable, "-I", "-S", "-B", ROOT / "tools/check_theme_definition.py",
               "--navigation", orientation, "--state", state, "--advances", str(text_width), "--width", str(width)]
    with (ROOT / "tests/fixtures" / fixture).open("rb") as source:
        return json.loads(subprocess.check_output(command, env={}, stdin=source))


def pixel(surface, x, y):
    offset = y * surface.get_stride() + x * 4
    n = int.from_bytes(surface.get_data()[offset:offset + 4], sys.byteorder)
    return f"#{n & 0xffffff:06x}"


def check_focus(surface, box, color, width):
    """逐边读取完整线宽和内外各一个像素，避开圆角与图文。"""
    x, y, w, h = box
    for edge, a, b, dx, dy in (
            ("左", x, y + h // 2, 1, 0), ("右", x + w - 1, y + h // 2, -1, 0),
            ("上", x + 3 * w // 4, y, 0, 1), ("下", x + 3 * w // 4, y + h - 1, 0, -1)):
        stripe = [pixel(surface, a + dx * i, b + dy * i) for i in range(-1, width + 1)]
        require(stripe[0] != color and stripe[-1] != color and stripe[1:-1] == [color] * width,
                f"焦点{edge}边没有沿整项绘制或线宽不符，实际取色 {stripe}")


def verify_native(folder):
    native = json.loads((folder / "native.json").read_text())
    require(native["versions"] == {"libadwaita": "1.10.0", "gtk": "4.24.2"}, "参照版本不符")
    require(native["size"] == [240, 184] and native["font"] == "Adwaita Sans 11", "参照窗口或字体不符")
    require(list(native["frames"]) == list(SEQUENCE), "缺少或错置原生操作")
    expected = {state: inspect_theme("sidebar.tbtheme", state)["measured"]
                for state in sorted({state for _, state in SEQUENCE.values()})}
    checks = {}
    for name, (index, state) in SEQUENCE.items():
        rows = native["frames"][name]
        require([r["title"] for r in rows] == ["General", "Network", "About"], name + " 行身份错误")
        row = rows[index]
        for flag, wanted in (("selected", True), ("active", "pressed" in state),
                             ("hover", "hover" in state or "pressed" in state),
                             ("focus", "focus" in state)):
            require([i for i, r in enumerate(rows) if r[flag]] == ([index] if wanted else []),
                    f"{name} 的 {flag} 未到达预期行")
        plan = expected[state]
        colors = plan["frames"][0]["values"]
        picture = cairo.ImageSurface.create_from_png(str(folder / f"{name}.png"))
        require([picture.get_width(), picture.get_height()] == native["size"], name + " 原图大小错误")
        for i, r in enumerate(rows):
            if name in ("plain", "host8", "host24"):
                target = [6, 6 + i * 38, 228, 36]
                icon_x, label_x = 14, {"plain": 30, "host8": 38, "host24": 54}[name]
            else:
                frames = plan["layout"]["rects"]
                target = frames["item"].copy()
                target[1] += i * (target[3] + plan["values"]["rowGap"])
                icon_x, label_x = frames["icon"][0], frames["label"][0]
            require(r["row"] == target and r["image"][0:3:2] == [icon_x, 16]
                    and r["label"][0] == label_x, name + " 行或图文布局不符")
        x, y, w, h = row["row"]
        require(pixel(picture, 156, y + h // 2) == colors["fill"], name + " 行底反馈不符")
        require(pixel(picture, x - 1, y + h // 2) == "#fafafb", name + " 选区外溢")
        if "focus" in state:
            check_focus(picture, row["row"], colors["focus"], plan["values"]["focusWidth"])
        else:
            require(pixel(picture, x, y + h // 2) == colors["fill"], name + " 意外焦点")
        if index == 0 and name not in ("plain", "host8", "host24"):
            line = plan["layout"]["lines"][0]
            require(row["text"] == line["rect"][2:] and
                    abs(row["label"][1] + row["baseline"] - line["baseline"]) <= .5,
                    name + " 文字或基线不符")
        checks[name] = dict(index=index, state=state, fill=colors["fill"],
                            focus=colors["focus"] if "focus" in state else None)
        if name.startswith("host"):
            checks[name].update(labelX=row["label"][0], textWidth=row["text"][0],
                                width=picture.get_width())
    return checks


def rgb(ctx, color):
    ctx.set_source_rgb(*(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)))


def _path(ctx, box, radius, inset=0):
    x, y, w, h = box
    x, y, w, h = x + inset, y + inset, w - 2 * inset, h - 2 * inset
    r = max(0, radius - inset)
    ctx.new_sub_path()
    for a, b, n in ((x+w-r, y+r, -1), (x+w-r, y+h-r, 0),
                    (x+r, y+h-r, 1), (x+r, y+r, 2)):
        ctx.arc(a, b, r, n * pi / 2, (n + 1) * pi / 2)
    ctx.close_path()


def render(plan, output):
    """独立示意画布。只按离线绘制步骤定位图文和焦点。"""
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, 240, 96)
    ctx = cairo.Context(surface)
    rgb(ctx, "#fafafb")
    ctx.paint()
    for step in plan["frames"][0]["paint"]:
        op = step["op"]
        if op == "restore":
            ctx.restore()
            continue
        box = step["rect"]
        if op == "clip":
            ctx.save()
            _path(ctx, box, step["radius"])
            ctx.clip()
            continue
        rgb(ctx, step["color"])
        if op == "fill":
            _path(ctx, box, step["radius"])
            ctx.fill()
        elif op in ("stroke", "focus"):
            _path(ctx, box, step["radius"], step["width"] / 2)
            ctx.set_line_width(step["width"])
            ctx.stroke()
        elif op == "icon":
            x, y, w, h = box
            for dy, dx in ((3, 5), (8, 11), (13, 7)):
                ctx.rectangle(x, y + dy - 1, w, 2)
                ctx.fill()
                ctx.arc(x + dx, y + dy, 2.5, 0, 2 * pi)
                ctx.fill()
        elif op == "label":
            line, = step["lines"]
            ctx.select_font_face("Adwaita Sans")
            ctx.set_font_size(14)
            ctx.move_to(line["rect"][0], line["baseline"])
            ctx.show_text("General")
        else:
            raise ValueError(f"未知绘制步骤 {op}")
    surface.write_to_png(str(output))
    return surface


def compare(output, checks):
    plans = inspect_theme("navigation.tbtheme", "selected+focus")
    vertical = inspect_theme("navigation.tbtheme", "selected+focus", "vertical")["standard"]
    require(vertical["layout"]["rects"]["item"] == [30, 30, 180, 54], "纵向选区偏移")
    for name, plan in [*plans.items(), ("vertical", vertical)]:
        r = plan["layout"]["rects"]
        if name != "vertical":
            require(r["icon"] == [20, 16, 16, 16] and r["item"] == [6, 6, 228, 36],
                    name + " 图标或行框移动")
            require(r["label"][0] == {"standard": 44, "wide": 48}[name], "文字起点错误")
        require(r["hit"] == r["selection"] == r["focus"] == r["item"], "整项边界不一致")
        surface = render(plan, output / (name + ".png"))
        check_focus(surface, r["item"], plan["frames"][0]["values"]["focus"], 2)
    legacy = deepcopy(plans["standard"])
    focus, = (step for step in legacy["frames"][0]["paint"] if step["op"] == "focus")
    focus["rect"] = legacy["layout"]["lines"][0]["rect"]
    bad = render(legacy, output / "text-only.png")
    try:
        check_focus(bad, legacy["layout"]["rects"]["item"], focus["color"], focus["width"])
    except ValueError as exc:
        failure = str(exc)
    else:
        raise ValueError("未能检出仅围文字的错误")
    for host in ("host8", "host24"):
        sample = checks[host]
        actual = inspect_theme("navigation.tbtheme", "selected+focus",
                               width=sample["width"], text_width=sample["textWidth"])["standard"]
        require(actual == plans["standard"], f"{host} 宿主间距改变了主题布局")
        render(actual, output / (host + ".png"))
        require((output / (host + ".png")).read_bytes() == (output / "standard.png").read_bytes(),
                f"{host} 宿主间距改变了示意图")
    return dict(plans=plans | {"vertical": vertical}, negative=failure)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("native", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = verify_native(args.native)
    args.output.mkdir(parents=True, exist_ok=False)
    report = compare(args.output, result)
    report["native"] = result
    (args.output / "review.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(f"原生 {len(result)} 帧、水平与纵向布局通过，检出文字焦点反例")


if __name__ == "__main__":
    main()
