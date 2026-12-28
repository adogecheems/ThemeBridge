# SPDX-License-Identifier: GPL-3.0-or-later
"""在阅读清单中交替使用 Tab 和鼠标，记录按钮四边焦点线及消退时间。"""
import argparse
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import cairo
from gi.repository import Gio

from themebridge import core
from themebridge.engines import GTK3_MODULE
from . import check, reading, x11
from .cases import VARIANTS


def ring(before, after, scale):
    """只看底部操作区相对鼠标初次点击的变化，适配字号及高对比度下的内外圈。"""
    width = before.get_width()
    first = before.get_data().cast("I")
    last = after.get_data().cast("I")

    def different(i):
        a, b = first[i], last[i]
        return a != b and any(abs(((a >> n) & 255) - ((b >> n) & 255)) > 1 for n in (0, 8, 16))

    changed = {(x, y) for y in range(340 * scale, 404 * scale)
               for x in range(85 * scale, 332 * scale)
               if different(y * width + x)}
    if not changed:
        return None
    xs, ys = zip(*changed)
    left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
    if right - left < 40 * scale or bottom - top < 22 * scale:
        raise ValueError("按钮焦点线过小")
    # 两个方向各查对边，排除只有文字变色、整块悬停或残留半个描边的情况。
    cx, cy = (left + right) // 2, (top + bottom) // 2
    # GTK 3 的系统高对比度主题使用虚线，中心点可能正好落在间隙。
    for x in (left, right):
        if not any((x + i, cy + j) in changed for i in range(-scale, scale + 1)
                   for j in range(-5 * scale, 5 * scale)):
            raise ValueError("按钮左右焦点线不完整")
    for y in (top, bottom):
        if not any((cx + j, y + i) in changed for i in range(-scale, scale + 1)
                   for j in range(-5 * scale, 5 * scale)):
            raise ValueError("按钮上下焦点线不完整")
    if len(changed) > (right - left) * (bottom - top) // 2:
        raise ValueError("按钮底色尚未恢复")
    return "重置" if cx < 220 * scale else "主按钮"


def collect(win, dest, key, contrast):
    if key == "gtk3":
        modules = Path(f"/proc/{win.process.pid}/maps").read_text()
        if (str(core.BUNDLE / GTK3_MODULE) in modules) == contrast:
            raise RuntimeError("GTK 3 模块加载状态与当前高对比度偏好不符")
    size = (340, 416)
    win.resize(*size)
    win.capture(dest / f"{key}-initial.png", size)
    win.click(173, 375)
    before = win.capture(dest / f"{key}-mouse.png", size)
    samples = {}
    start = time.monotonic()
    win.tab()

    def sample(name, delay, expected):
        time.sleep(max(0, start + delay - time.monotonic()))
        image = win.capture(dest / f"{key}-{name}.png", size)
        stamp = round((time.monotonic() - start) * 1000)
        actual = ring(before, image, win.scale)
        samples[name] = {"ms": stamp, "focus": actual}
        if actual not in expected:
            raise ValueError(f"{name}，第 {stamp} 毫秒焦点线为 {actual or '无'}，与预期不符")
        return actual

    sample("tab", 0, ("主按钮",))
    time.sleep(.12)
    win.click(173, 375)
    sample("early", .5, ("重置",))
    # 原生从最近一次键盘导航计时，重复点击不重新开始计时。
    time.sleep(max(0, start + 1.4 - time.monotonic()))
    win.click(173, 375)
    sample("again", 1.9, ("重置",))
    # 高对比度下 GTK 3 预览不使用 ThemeBridge 模块，保留系统主题自己的焦点策略。
    fallback = contrast and key == "gtk3"
    for ms in (2400, 2700, 3000, 3300, 3600):
        if not sample(str(ms), ms / 1000, (None, "重置")):
            break
    sample("late", 3.95, (None, "重置") if fallback else (None,))
    win.tab()
    sample("back", 0, ("主按钮",))
    # 焦点已经在重置按钮上时，同一次点击可能不会触发新的焦点事件。
    win.tab(backward=True)
    sample("backtab", 0, ("重置",))
    time.sleep(3.9)
    win.click(173, 375)
    sample("same", 0, (None, "重置") if fallback else (None,))
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=VARIANTS, default="standard")
    parser.add_argument("--accent", choices=core.ACCENTS, default="pink")
    parser.add_argument("--scheme", choices=["light", "dark"], default="light")
    parser.add_argument("--scale", type=int, choices=[1, 2], default=1)
    parser.add_argument("--font", nargs="+", type=int, choices=[11, 14], default=[11, 14])
    parser.add_argument("--high-contrast", action="store_true")
    parser.add_argument("--framework", nargs="+", choices=core.FRAMEWORKS, default=list(core.FRAMEWORKS))
    args = parser.parse_args()
    output = args.output.resolve()
    check.prepare_output(Path.home(), output)
    connection = x11.connect()
    errors, results = [], {}
    try:
        os.environ.update(QT_QPA_PLATFORM="xcb", XDG_CURRENT_DESKTOP="GNOME",
                          GDK_SCALE=str(args.scale), QT_FONT_DPI=str(96 * args.scale))
        desktop = core.Desktop()
        desktop.ui.set_string("color-scheme", "prefer-" + args.scheme)
        desktop.ui.set_string("accent-color", args.accent)
        desktop.ui.set_boolean("enable-animations", False)
        desktop.a11y.set_boolean("high-contrast", args.high_contrast)
        for font, key in dict.fromkeys(product(args.font, ("adw", *args.framework))):
            dest = output / f"{font}pt"
            dest.mkdir(exist_ok=True)
            desktop.ui.set_string("font-name", f"Adwaita Sans {font}")
            Gio.Settings.sync()
            label = f"{font}pt/{key}"
            try:
                with reading.window(connection, key, args.case, args.accent, args.scheme == "dark", args.scale) as win:
                    results[label] = collect(win, dest, key, args.high_contrast)
                print(f"{label} 通过", flush=True)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, cairo.Error) as exc:
                errors.append(f"{label} 采集失败，{exc}")
                print(errors[-1], file=sys.stderr)
    finally:
        connection[0].XCloseDisplay(connection[1])
    data = dict(parameters=vars(args), results=results, errors=errors)
    (output / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
