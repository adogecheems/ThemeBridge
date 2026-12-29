# SPDX-License-Identifier: GPL-3.0-or-later
"""在独立显示与会话总线运行 Nautilus，验证实际浏览区、选区和窄窗。"""
import argparse
from contextlib import nullcontext
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import time

from themebridge import core
from .cases import Case, VARIANTS
from .check import deployment, prepare_output, settings
from .consistency import delta
from .layer_layout import mix
from .x11 import Window, connect

WIDE = (1090, 738)
NARROW = (540, 512)


def key(window, *names):
    codes = [window.x.XKeysymToKeycode(window.display, window.x.XStringToKeysym(n.encode()))
             for n in names]
    if not all(codes):
        raise RuntimeError(f"无法发送按键 {names}")
    for down, keys in ((True, codes), (False, reversed(codes))):
        for code in keys:
            window.input.XTestFakeKeyEvent(window.display, code, down, 0)
    window.x.XSync(window.display, False)
    time.sleep(.10)


def take(connection, folder, scale, dest):
    with (dest / "nautilus.log").open("w") as log, subprocess.Popen(
            ["nautilus", folder], stdout=log, stderr=subprocess.STDOUT) as process:
        try:
            window = Window(connection, process, scale)
            window.resize(*WIDE)
            # 取右侧列表中间的空白，避开名称、文件大小、日期与选区焦点线。
            def pixel(image, x, y):
                offset = (y * image.get_stride() // 4 + x) * scale
                return image.get_data().cast("I")[offset] & 0xffffff

            def loaded(at):
                return at(265, 124) != at(450, 124) and at(265, 228) != at(450, 228)

            initial = window.capture(dest / "list.png", WIDE, ready=loaded)
            key(window, "Home")
            key(window, "Shift_L", "Down")
            window.move(450, 227)

            def selected(at):
                return (at(450, 120) == at(450, 172) != at(450, 225)
                        and at(450, 225) != at(450, 570) != at(450, 120))

            multi = window.capture(dest / "multi.png", WIDE, ready=selected)
            window.move(2, 2)
            key(window, "Control_L", "f")
            for letter in "plan":
                key(window, letter)
            window.resize(*NARROW)
            # 等侧栏消失且文件图标移到左边。缩放过渡中也会有相邻两帧不变。
            # 固定目录中命中三条，第四行必须已清空，避免误收旧的多选画面。
            def found(at):
                base = at(310, 410)
                return (at(45, 410) == at(45, 275) == at(310, 172) == base
                        and at(45, 172) != base and at(45, 225) != base
                        and at(310, 116) != base)

            search = window.capture(dest / "search.png", NARROW, ready=found)
            return dict(sidebar=pixel(initial, 38, 466), browse=pixel(initial, 450, 570),
                        selected=pixel(multi, 450, 120), hover=pixel(multi, 450, 225),
                        narrow=pixel(search, 310, 410))
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()


def check(native, colors, style, accent, dark):
    """将新版截图与同机未加载主题的底色逐项比较，防止旧的灰色选区误过关。"""
    expected = dict(native)
    if style != "standard":
        browse, sidebar, selected = {"soft": (2, 5, 17), "enhanced": (6, 18, 30)}[style]
        for name, weight in (("browse", browse), ("narrow", browse), ("sidebar", sidebar)):
            expected[name] = mix(native[name], accent, weight)
        # 底色单独验收。选区和悬停叠在已经量化的像素上，不能把两步混色合并。
        expected["selected"] = mix(colors["browse"], accent, selected)
        # 柔和使用原生中性悬停，染色使用强调色。
        if style == "soft":
            # 浅色前景的原生不透明度为 80%。
            expected["hover"] = mix(colors["browse"], 0xffffff if dark else 0x000006,
                                    7 if dark else 7 * .8)
        else:
            expected["hover"] = mix(colors["browse"], accent, 12)
    return [f"{name} 实测 #{colors[name]:06x}，预期 #{value:06x}"
            for name, value in expected.items() if delta(colors[name], value) > 1]


def sample_folder(home):
    folder = home / "城市档案"
    folder.mkdir()
    for name in ("01 现场调研", "02 海岸步道", "03 夜景照明", "04 访谈笔记"):
        (folder / name).mkdir()
    for name in ("plan-walk.txt", "plan-lights.md", "plan-summary.csv"):
        (folder / name).write_text("城市设计\n")
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--accent", nargs="+", choices=core.ACCENTS, default=["pink"])
    parser.add_argument("--scheme", nargs="+", choices=("light", "dark"), default=["light", "dark"])
    parser.add_argument("--scale", type=int, choices=(1, 2), nargs="+", default=[1])
    args = parser.parse_args()
    home, root = Path.home(), args.output.resolve()
    prepare_output(home, root)
    connection = connect()
    os.environ.update(DBUS_SYSTEM_BUS_ADDRESS=os.environ["DBUS_SESSION_BUS_ADDRESS"],
                      LANG="zh_CN.UTF-8", XDG_SESSION_TYPE="x11", XDG_CURRENT_DESKTOP="GNOME", GIO_USE_VFS="local",
                      GIO_USE_NETWORK_MONITOR="base", ADW_DISABLE_PORTAL="1")
    folder = sample_folder(home)
    results, errors = {}, []
    for accent, scheme, scale in product(args.accent, args.scheme, args.scale):
        os.environ["GDK_SCALE"] = str(scale)
        dark = scheme == "dark"
        fill = int(core.ACCENTS[accent]["fill"][1:], 16)
        for style in ("native", *VARIANTS):
            case = Path(accent, scheme, f"{scale}x", style)
            dest = root / case
            dest.mkdir(parents=True)
            if style == "native":
                settings(home, accent, dark, "Default", False)
                context = nullcontext()
            else:
                context = deployment(home, Case(style, style), accent, dark)
            with context:
                for schema, name, value in (("org.gnome.desktop.interface", "cursor-blink", "false"),
                                            ("org.gnome.nautilus.preferences", "default-folder-viewer", "list-view")):
                    subprocess.run(["gsettings", "set", schema, name, value], check=True)
                colors = take(connection, folder, scale, dest)
            if style == "native":
                native = colors
            else:
                errors.extend(f"{case} {msg}" for msg in check(native, colors, style, fill, dark))
            results[str(case)] = {k: f"#{v:06x}" for k, v in colors.items()}
            print(case, results[str(case)], flush=True)
    (root / "results.json").write_text(json.dumps(dict(colors=results, errors=errors), ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    main()
