# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离 Xvfb 下让真实 GTK 设置页接收键鼠输入，保存原图及原始分配。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
ENGINE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from tools.visual.workspace.replay.session import private_desktop


def verify(actual, expected, detail):
    if actual != expected:
        raise AssertionError(f"{detail} 实测 {actual}，预期 {expected}")


def read(path, display, condition):
    end = time.monotonic() + 8
    state = {}
    while time.monotonic() < end:
        time.sleep(.04)
        if path.exists():
            state = json.loads(path.read_text())
            verify(state["status"], "ready", "宿主启动")
            if display.sync(state["window"]) and state["active"] and condition(state):
                return state
    raise TimeoutError(f"{path} 未到达目标状态，焦点为 {state.get('focus')}")


def colors(folder, name, display, obj, fill, focus=None):
    x, y, width, height = map(int, obj["rect"])
    points = [(x + 8, y + 10)]
    for edge in (0, 1):
        points.extend([(x + edge, y + height // 2), (x + width - 1 - edge, y + height // 2),
                       (x + width // 2, y + edge), (x + width // 2, y + height - 1 - edge)])
    expected = [fill] + [focus or fill] * 8
    for _ in range(25):
        time.sleep(.04)
        frame = display.capture_frame()
        pixels = frame.get_data()
        measured = []
        for xx, yy in points:
            offset = yy * frame.get_stride() + xx * 4
            measured.append("#" + bytes(pixels[offset:offset + 3])[::-1].hex())
        if measured == expected:
            break
    frame.write_to_png(str(folder / (name + ".png")))
    verify(measured, expected, name)


def edges(folder, path, display, contract):
    """首个外部像素和相邻内部像素各做一次真实悬停与点击。"""
    readings = []
    for prefix, axis in (("nav", "horizontal"), ("stacked", "vertical")):
        general = prefix + ".general"
        network = prefix + ".network"
        states = contract[axis]["states"]
        state = read(path, display, lambda s: general in s["objects"])
        obj = state["objects"][general]
        x, y, w, h = obj["rect"]
        cx, cy = x + w / 2, y + h / 2
        for edge, px, py, dx, dy in (("left", x, cy, -1, 0), ("right", x + w - 1, cy, 1, 0),
                                     ("top", cx, y, 0, -1), ("bottom", cx, y + h - 1, 0, 1)):
            for inside in (True, False):
                name = f"{prefix}-{edge}-" + ("in" if inside else "out")
                if state["values"]["section"] == "general":
                    display.move_to(state["objects"][network], state["window"])
                    display.mouse(1, True)
                    display.mouse(1, False)
                    state = read(path, display, lambda s: s["values"]["section"] == "network")
                hit = [px, py] if inside else [px + dx, py + dy]
                point = display.move_to({"hit": hit}, state["window"])
                paint = "hover" if inside else "normal"
                colors(folder, name, display, obj, states[paint]["fill"])
                state = read(path, display, lambda s: ("hover" in s["objects"][general]["states"]) == inside)
                display.mouse(1, True)
                display.mouse(1, False)
                expected = "general" if inside else "network"
                paint = "selected+hover" if inside else "normal"
                colors(folder, name + "-release", display, obj, states[paint]["fill"])
                state = read(path, display, lambda s: s["values"]["section"] == expected)
                verify(state["objects"][general]["rect"], obj["rect"], name + " 真实分配")
                readings.append(dict(name=name, point=point, rect=obj["rect"],
                                     flags=state["objects"][general]["states"], selection=expected))
                (folder / "edges.json").write_text(json.dumps(readings, ensure_ascii=False, indent=2))


def exercise(process, folder, contract, interaction, settings=None):
    from tools.visual.workspace.replay.display import Display
    display = Display(process, 1)
    path = folder / "state.json"

    def snapshot(target):
        return read(path, display, lambda state: target in state["objects"])

    def move(obj):
        display.move_to(obj, state["window"])

    def click():
        display.mouse(1, True)
        display.mouse(1, False)

    try:
        state = snapshot("nav.general")
        time.sleep(.18)
        state = snapshot("nav.general")
        rows = state["objects"]
        if settings:
            display.capture_frame().write_to_png(str(folder / "form.png"))
            (folder / "form.json").write_text(json.dumps(state, ensure_ascii=False, indent=2))
            metrics = settings["controlHeight"]
            for key in ("browse", "apply", "cancel"):
                verify(rows[key]["rect"][3], metrics, key + " 高度")
            buttons = sorted(rows[key]["rect"] for key in ("apply", "cancel"))
            a, b = buttons
            verify(b[0] - a[0] - a[2], settings["buttonSpacing"], "按钮间距")
            centers = [rows[key]["rect"][1] + rows[key]["rect"][3] / 2
                       for key in ("protocol", "connections")]
            verify(centers[1] - centers[0], settings["actionHeight"], "设置行中心距")
            if settings["version"] == 2:
                outer = settings["actionPadding"]
                width, height = state["window"]["width"], state["window"]["height"]
                verify(a[1], height - metrics - outer, "页脚按钮纵向外距")
                verify(b[0] + b[2], width - outer, "页脚按钮横向外距")
                item = contract["horizontal"]["values"]
                verify(rows["nav.general"]["rect"][1], settings["barHeight"] + item["margin"] + item["inset"],
                       "页头和首项外距")
                for name, field in (("protocol", "comboWidth"), ("connections", "spinWidth")):
                    x, _, w, h = rows[name]["rect"]
                    verify([x + w, w, h], [width - outer, settings[field], metrics], name + " 尾侧分配")
                verify(rows["notify"]["rect"][1],
                       rows["stacked.general"]["rect"][1] + rows["stacked.general"]["rect"][3]
                       + sum(contract["vertical"]["values"][key] for key in ("margin", "inset"))
                       + settings["groupTitleHeight"], "分组标题占位")
            move(rows["manual"])
            click()
            read(path, display, lambda s: s["values"].get("draftMode", s["values"].get("mode")) == "manual")
            display.resize(540, 720)
            narrow = read(path, display, lambda s: s["window"]["width"] == 540 and "apply" in s["objects"])
            (folder / "narrow.json").write_text(json.dumps(narrow, ensure_ascii=False, indent=2))
            display.capture_frame().write_to_png(str(folder / "narrow.png"))
            for key in ("apply", "cancel", "nav.general", "nav.network"):
                obj = narrow["objects"][key]
                verify(obj.get("clip", obj["rect"]), obj["rect"], "窄窗可见性 " + key)
            move(narrow["objects"]["apply"])
            click()
            read(path, display, lambda s: s["page"] != "preferences")
        elif interaction:
            target = rows["nav.network"]
            states = contract["horizontal"]["states"]
            colors(folder, "normal", display, target, states["normal"]["fill"])
            move(target)
            colors(folder, "hover", display, target, states["hover"]["fill"])
            display.mouse(1, True)
            colors(folder, "pressed", display, target, states["pressed"]["fill"])
            move(rows["browse"])
            colors(folder, "leave", display, target, states["normal"]["fill"])
            display.mouse(1, False)
            verify(snapshot("nav.network")["values"]["section"], "general", "移出释放")
            move(target)
            click()
            colors(folder, "selected-hover", display, target, states["selected+hover"]["fill"])
            move(rows["browse"])
            display.key("Up")
            display.key("Down")
            state = read(path, display, lambda s: s["focus"] == "nav.network"
                         and s["values"]["section"] == "network")
            focus = states["selected+focus"]
            colors(folder, "keyboard", display, target, focus["fill"], focus["focus"])
            move(target)
            colors(folder, "pointer", display, target, states["selected+hover"]["fill"])
            move(state["objects"]["browse"])
            click()
            dialog = snapshot("pathDialog")
            display.capture_frame().write_to_png(str(folder / "chooser.png"))
            display.key("Escape")
            restored = read(path, display, lambda s: s["focus"] == "browse" and "pathDialog" not in s["objects"])
            for key in ("path", "draftPath"):
                if key in state["values"]:
                    verify(restored["values"][key], state["values"][key], "关闭路径对话框")
            verify(dialog["objects"]["pathDialog"]["type"], "GtkFileChooserDialog", "文件选择器")
            edges(folder, path, display, contract)
        else:
            display.capture_frame().write_to_png(str(folder / "layout.png"))
        return {k: rows[k] for k in ("nav.general", "nav.network", "stacked.general", "stacked.network", "browse")}
    finally:
        display.close()


def clicks(window, button):
    from types import SimpleNamespace
    from gi.repository import GLib
    from tools.visual.workspace.replay.display import Display

    def pump():
        end = time.monotonic() + .12
        while time.monotonic() < end:
            GLib.MainContext.default().iteration(False)
            time.sleep(.005)

    display = Display(SimpleNamespace(pid=os.getpid()), 1)
    count = []
    button.connect("clicked", lambda *_: count.append(button.get_active()))
    try:
        window.set_decorated(False)
        window.present()
        pump()
        area = window.get_surface()
        info = {"width": area.get_width(), "height": area.get_height(), "scale": 1}
        verify(display.sync(info), True, "独立按钮窗口")
        pump()
        ok, bounds = button.compute_bounds(window)
        verify(ok, True, "目标按钮分配")
        x, y, w, h = [getattr(bounds, "get_" + k)() for k in ("x", "y", "width", "height")]
        center = {"hit": [x + w / 2, y + h / 2]}
        display.move_to(center, info)
        pump()
        display.mouse(3, True)
        display.mouse(3, False)
        pump()
        verify(count, [], "次键不提交")
        display.mouse(1, True)
        pump()
        display.move_to({"hit": [x + w, y + h / 2]}, info)
        pump()
        display.mouse(1, False)
        pump()
        verify(count, [], "移到右边界释放不提交")
        display.move_to(center, info)
        pump()
        display.mouse(1, True)
        display.mouse(1, False)
        pump()
        verify(count, [True], "中心按一下只激活一次")
        return dict(secondary=0, dragOut=0, primary=len(count))
    finally:
        display.close()


def probes(api, payload, settings=None):
    """让失配候选与普通控件在同一窗口中保留原有属性。"""
    import gi
    import warnings
    gi.require_version("Gtk", api + ".0")
    gi.require_version("Gdk", api + ".0")
    from gtk_navigation import GTK4, Gtk, H, V, attach
    Gtk.init() if GTK4 else Gtk.init([])
    root = Gtk.Box(orientation=V)
    window = Gtk.Window()

    def add(box, widget):
        if GTK4 and isinstance(box, Gtk.Box):
            box.append(widget)
        elif GTK4:
            box.set_child(widget)
        else:
            box.add(widget)

    def group(axis, style=None):
        widget = Gtk.Box(orientation=axis, spacing=23)
        if style:
            if GTK4:
                widget.add_css_class(style)
            else:
                widget.get_style_context().add_class(style)
        add(root, widget)
        return widget

    def toggle(parent, axis):
        item = Gtk.ToggleButton()
        pair = Gtk.Box(orientation=axis, spacing=17)
        add(pair, Gtk.Image())
        add(pair, Gtk.Label(label="参数"))
        add(item, pair)
        add(parent, item)
        return pair

    add(window, root)
    ordinary = toggle(group(V), H)
    toolbar = toggle(group(H, "linked"), V)
    unrelated = Gtk.Frame()
    add(unrelated, Gtk.Label(label="说明"))
    add(root, unrelated)
    sidebar = group(V, "navigation-sidebar")
    expected = toggle(sidebar, H)
    deformed = group(V, "sidebar")
    intact = toggle(deformed, H)
    add(deformed, Gtk.ToggleButton(label="自定义条目"))
    with warnings.catch_warnings(record=True) as messages:
        warnings.simplefilter("always")
        invalid = json.loads(payload)
        del invalid["vertical"]["states"]["hover"]["fill"]
        verify(attach(window, invalid), False, "缺少状态字段")
        verify(expected.get_spacing(), 17, "缺字段时未局部接管")
        verify(attach(window, json.loads(payload), {"version": 1}), False, "缺少设置尺寸")
        if settings and "paint" in json.loads(settings):
            for key, invalid in (("stroke", 0), ("radius", True), ("window", "#fff; color: red"),
                                 ("cardRadius", 257), ("text", None), ("unrecognized", 0)):
                data = json.loads(settings)
                data["paint"][key] = invalid
                verify(attach(window, json.loads(payload), data), False, f"无效绘制字段 {key}")
                verify(expected.get_spacing(), 17, "绘制规则不完整时未局部接管")
        verify(attach(window, json.loads(payload)), True, "公开接入")
    diagnostics = [str(entry.message) for entry in messages]
    for text in ("fill", "actionHeight", "保留原生分组"):
        verify(any(text in entry for entry in diagnostics), True, text + " 诊断")
    verify(expected.get_spacing(), 8, "受管图文间距")
    for child in (ordinary, toolbar, intact):
        verify(child.get_spacing(), 17, "非目标或失配控件")
    verify(deformed.get_spacing(), 23, "失配组行距")
    if GTK4:
        diagnostics.append(clicks(window, expected.get_parent()))
    window.destroy()
    return diagnostics


def live(options):
    api = "3" if options.framework == "gtk3" else "4"
    config = Path(os.environ["XDG_CONFIG_HOME"]) / f"gtk-{api}.0"
    config.mkdir(exist_ok=True)
    (config / "settings.ini").write_text("[Settings]\ngtk-font-name=Adwaita Sans 11\ngtk-enable-animations=false\n")
    (options.output / "fallback.json").write_text(
        json.dumps(probes(api, options.standard.read_text(),
                          options.settings.read_text() if options.settings else None),
                   ensure_ascii=False, indent=2))
    workspace = options.workspace
    command = [workspace / f"gtk{api}/run", "--framework", options.framework, "--layout", "modern",
               "--page", "preferences", "--data", workspace / "spec/data.json"]
    cases = {}
    for variant in ("standard", "wide", "metrics", "host", "settings"):
        if variant == "settings" and not options.settings:
            continue
        folder = options.output / variant
        folder.mkdir()
        contract = json.loads(options.standard.read_text())
        if variant == "wide":
            contract["horizontal"]["values"]["gap"] = 12
        if variant == "metrics":
            contract["horizontal"]["values"].update(iconSize=20, paddingX=18, rowGap=5, minHeight=40)
        if variant == "host":
            (config / "gtk.css").write_text(
                ".linked button, .sidebar button, .navigation-sidebar button, scrolledwindow box > button "
                "{ min-height: 61px; padding: 9px 24px; margin: 3px; }\n"
                ".linked, .sidebar, .navigation-sidebar { padding: 12px; }\n")
        if variant == "settings":
            (config / "gtk.css").unlink()
        env = dict(os.environ, PYTHONPATH=str(ENGINE), THEMEBRIDGE_GTK_API=api,
                   THEMEBRIDGE_NAVIGATION=json.dumps(contract))
        settings = None
        if variant == "settings":
            env["THEMEBRIDGE_SETTINGS_LAYOUT"] = options.settings.read_text()
            settings = json.loads(env["THEMEBRIDGE_SETTINGS_LAYOUT"])
        with subprocess.Popen([*command, "--state", folder / "state.json"], env=env) as process:
            try:
                cases[variant] = exercise(process, folder, contract, variant == "standard", settings)
            finally:
                process.terminate()
    (options.output / "controls.json").write_text(json.dumps(cases, ensure_ascii=False, indent=2))
    baseline = cases["standard"]
    for name in ("nav.general", "nav.network", "stacked.general", "stacked.network"):
        for field in ("rect", "icon", "text", "baseline"):
            verify(cases["host"][name][field], baseline[name][field], f"宿主干扰 {name}.{field}")
    if baseline["browse"]["rect"][3] == cases["host"]["browse"]["rect"][3]:
        raise AssertionError("普通按钮未受宿主干扰")
    for variant, gap in (("standard", 8), ("wide", 12)):
        items = cases[variant]
        first = items["nav.general"]
        x, y, w, h = first["rect"]
        verify(h, 36, "行高")
        verify(items["nav.network"]["rect"][1] - y - h, 2, "行距")
        verify(first["icon"], [x + 14, y + 10, 16, 16], "图标分配")
        verify(first["text"][0], x + 30 + gap, "图文间隔")
        verify(first["baseline"], baseline["nav.general"]["baseline"], "基线")
        stacked = items["stacked.general"]
        verify(stacked["text"][1] - stacked["icon"][1], 24, "纵排间隔")
    changed = cases["metrics"]
    x, y, _, h = changed["nav.general"]["rect"]
    verify(changed["nav.general"]["icon"], [x + 18, y + 10, 20, 20], "自定义图标")
    verify(changed["nav.network"]["rect"][1] - y - h, 5, "自定义行距")
    verify(h, 40, "自定义行高")
    extra = "，表单尺寸和窄窗应用通过" if options.settings else ""
    print(options.framework, "导航布局、键鼠、宿主干扰和文件选择器复测通过" + extra)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("framework", choices=("gtk3", "gtk4", "libadwaita"))
    parser.add_argument("standard", type=Path, help="已求值的标准导航 JSON")
    parser.add_argument("output", type=Path)
    parser.add_argument("--settings", type=Path, help="附加设置行和页脚的布局 JSON")
    parser.add_argument("--workspace", type=Path, default=ROOT / "tools/visual/workspace")
    args = parser.parse_args()
    if os.environ.get("TB_ISOLATED_NAVIGATION") == str(Path.home()):
        live(args)
        return
    if not args.output.resolve().is_relative_to((ROOT / "build").resolve()):
        parser.error("请在工作树的 build 下指定新目录")
    args.output.mkdir(parents=True)
    with private_desktop() as (env, prefix):
        env.update(GSETTINGS_BACKEND="memory", TB_ISOLATED_NAVIGATION=env["HOME"])
        subprocess.run([*prefix, sys.executable, *sys.argv], check=True, env=env, timeout=65)


if __name__ == "__main__":
    main()
