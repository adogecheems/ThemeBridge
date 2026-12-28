# SPDX-License-Identifier: GPL-3.0-or-later
"""逐窗启动管理器的实际阅读清单，对照原生及同变体 libadwaita。"""
import argparse
from contextlib import contextmanager
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import cairo

from themebridge import core, preview
from themebridge.engines import REGISTRY, available_frameworks
from . import check, x11
from .cases import VARIANTS
from .compare import difference
from .reading_layout import deviations, focus_ring, measure
from .report import write_report


STATES = ("normal", "narrow", "hover", "pressed", "first", "last", "disabled", "off", "reset", "focus")


def add_frameworks(parser):
    available = [key for key in available_frameworks(core.BUNDLE) if key in core.FRAMEWORKS]
    parser.add_argument("--framework", nargs="+", choices=core.FRAMEWORKS, default=available,
                        help="指定预览框架，默认仅跳过未安装的可选扩展，始终对照 libadwaita")


def verify_qt_plugins(target, mappings):
    # Kirigami 必须同时加载本次构建的 Quick 样式和平台插件。
    rows = (line.split(maxsplit=5) for line in mappings.splitlines())
    modules = {row[5] for row in rows if len(row) == 6 and "x" in row[1]}
    for plugin in target.paths(core.BUNDLE, ""):
        if plugin.suffix == ".so" and str(plugin.resolve()) not in modules:
            raise RuntimeError(f"未加载指定 Qt 插件 {plugin.name}")


@contextmanager
def window(connection, key, style, accent, dark, scale):
    if key == "adw":
        cmd = [sys.executable, "-m", "tools.visual.reading_reference"]
        if style != "standard":
            cmd.append(core.BUNDLE / "themes" / core.theme_name(accent, dark, style))
        child = subprocess.Popen(cmd, env=dict(os.environ, ADW_DEBUG_ACCENT_COLOR=accent))
    else:
        child = preview.launch(core.BUNDLE, key, accent, dark, style)
    try:
        win = x11.Window(connection, child, scale)
        if key != "adw" and REGISTRY[key].provider == "qt":
            verify_qt_plugins(REGISTRY[key], Path(f"/proc/{child.pid}/maps").read_text())
        yield win
    finally:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
            raise


def collect(connection, dest, key, style, accent, dark, scale, normal_only):
    with window(connection, key, style, accent, dark, scale) as win:
        win.capture(dest / f"{key}-normal.png", (480, 384))
        minimum = win.wait(win.minimum)
        if not normal_only:
            win.resize(340, 416)
            # X 已确认新尺寸时，客户区仍可能只有旧窗口的左上角。
            narrow = win.capture(dest / f"{key}-narrow.png", (340, 416),
                                 ready=lambda at: at(305, 375) != at(4, 4) == at(335, 375))
            def initial(x, y):
                offset = (y * narrow.get_width() + x) * scale * 4
                return bytes(narrow.get_data()[offset:offset + 3])

            selected = initial(240, 127)
            switch_knob = initial(303, 35)

            win.move(164, 127)
            win.capture(dest / f"{key}-hover.png", (340, 416), changed_at=(240, 127))
            win.button(True)
            try:
                win.capture(dest / f"{key}-pressed.png", (340, 416), changed_at=(240, 127))
            finally:
                win.button(False)
            win.move(2, 2)
            time.sleep(.10)
            win.click(160, 82)
            win.capture(dest / f"{key}-first.png", (340, 416), ready=lambda at: at(240, 82) == selected)
            win.click(160, 178)
            win.capture(dest / f"{key}-last.png", (340, 416), ready=lambda at: at(240, 178) == selected)
            win.click(269, 375)
            win.capture(dest / f"{key}-disabled.png", (340, 416), changed_at=(305, 375))
            win.click(290, 35)
            # 按下时轨道已变暗，还要等右侧圆钮移走，才是松开后的关闭态。
            win.capture(dest / f"{key}-off.png", (340, 416), changed_at=(282, 35),
                        ready=lambda at: at(303, 35) != switch_knob)
            win.click(175, 374)
            reset = win.capture(dest / f"{key}-reset.png", (340, 416),
                                ready=lambda at: at(240, 127) == selected)
            left = round(measure(reset, scale)["geometry"]["主按钮"][2])
            win.tab()
            win.capture(dest / f"{key}-focus.png", (340, 416), changed_at=(left - 2, 374))
        return minimum


def compare(root, group, key, state, scale, info, data):
    path = group / f"{key}-{state}.png"
    reference = group / f"adw-{state}.png"
    diff = group / f"{key}-{state}-diff.png"
    image = cairo.ImageSurface.create_from_png(str(root / path))
    native = cairo.ImageSurface.create_from_png(str(root / reference))
    stats = difference(image, native, root / diff, 1)
    problems = []
    if key == "gtk4" and image.get_data() != native.get_data():
        problems.append("同一渲染器下 GTK 4 与 libadwaita 整窗图不一致")
    try:
        layout = measure(image, scale)
        info["frames"][state] = layout
        problems.extend(deviations(data["probes"][str(group / "adw")]["frames"][state], layout))
    except ValueError as error:
        problems.append(str(error))
    if state == "normal":
        expected = data["probes"][str(group / "adw")]["minimum"]
        if any(abs(a - b) > 1 for a, b in zip(expected, info["minimum"])):
            problems.append(f"最小尺寸 {info['minimum']}，参考 {expected}")
    if state == "focus" and state in info["frames"]:
        previous = cairo.ImageSurface.create_from_png(str(root / group / f"{key}-reset.png"))
        bounds = info["frames"][state]["geometry"]["主按钮"]
        if not focus_ring(previous, image, scale, bounds):
            problems.append("Tab 后主按钮外侧焦点线不完整")
    data["comparisons"].append(dict(case=str(group), framework=key, control="reading", state=state,
                                    kind="native" if group.name == "standard" else "variant",
                                    actual=str(path), reference=str(reference), diff=str(diff), tolerance=1,
                                    failed=bool(problems), problems=problems, **stats))
    if problems:
        print(f"{path}  " + "，".join(problems), file=sys.stderr)


def run(args, connection, data):
    os.environ.update(QT_QPA_PLATFORM="xcb", XDG_CURRENT_DESKTOP="GNOME")
    desktop = core.Desktop()
    desktop.ui.set_string("font-name", check.FONT)
    desktop.ui.set_boolean("enable-animations", False)
    states = STATES[:1] if args.normal_only else STATES
    for accent, mode, scale, style in dict.fromkeys(product(args.accent, args.scheme, args.scale, args.case)):
        # 只提供桌面 DPI。直接指定 QT_SCALE_FACTOR 会掩盖 Qt 5 只放大字体的问题。
        os.environ.update(GDK_SCALE=str(scale), QT_FONT_DPI=str(96 * scale))
        desktop.ui.set_string("color-scheme", "prefer-" + mode)
        group = Path(accent) / mode / f"{scale}x" / style
        dest = args.output / group
        dest.mkdir(parents=True)
        print(f"采集阅读清单 {group}", flush=True)
        for key in dict.fromkeys(("adw", *args.framework)):
            try:
                minimum = collect(connection, dest, key, style, accent, mode == "dark", scale, args.normal_only)
                info = dict(minimum=minimum, frames={})
                data["probes"][str(group / key)] = info
                for state in states:
                    if key == "adw":
                        image = cairo.ImageSurface.create_from_png(str(dest / f"adw-{state}.png"))
                        info["frames"][state] = measure(image, scale)
                    else:
                        compare(args.output, group, key, state, scale, info, data)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, cairo.Error) as exc:
                data["errors"].append(f"{group}/{key} 采集失败，{exc}")
                if key == "adw":
                    break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", nargs="+", choices=VARIANTS, default=VARIANTS)
    parser.add_argument("--accent", nargs="+", choices=core.ACCENTS, default=["teal"])
    parser.add_argument("--scheme", nargs="+", choices=["light", "dark"], default=["light", "dark"])
    parser.add_argument("--scale", nargs="+", type=int, choices=[1, 2], default=[1, 2])
    parser.add_argument("--normal-only", action="store_true")
    add_frameworks(parser)
    parser.set_defaults(tolerance=1, native_limit=None)
    args = parser.parse_args()
    args.output = args.output.resolve()
    check.prepare_output(Path.home(), args.output)
    data = check.new_report(args, None)
    connection = x11.connect()
    try:
        run(args, connection, data)
    finally:
        connection[0].XCloseDisplay(connection[1])
    (args.output / "results.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    write_report(args.output, data)
    failed = sum(row["failed"] for row in data["comparisons"])
    for error in data["errors"]:
        print(error, file=sys.stderr)
    print(f"整窗对照共 {len(data['comparisons'])} 组，超限 {failed} 组，错误 {len(data['errors'])} 条。"
          f"报告见 {args.output / 'index.html'}")
    return int(bool(failed or data["errors"]))


if __name__ == "__main__":
    sys.exit(main())
