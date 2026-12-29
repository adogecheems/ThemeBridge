# SPDX-License-Identifier: GPL-3.0-or-later
"""仅在 check 启动的隔离 Xvfb 上，通过真实键鼠检查本端的启动及业务状态。"""
import argparse
import os
from pathlib import Path
import subprocess
import time

from themebridge import preview, qt_adapter
from themebridge.engines import REGISTRY
from tools.visual import x11
from tools.visual.check import settings
from tools.visual.workspace.spec import validate
from tools.visual.workspace.widgets.checks import verify_extra

HERE = Path(__file__).resolve().parent
BUNDLE = HERE.parents[3] / "build/bundle"
DATA = validate.ROOT / "data.json"
PLAN = validate.load_manifest()


class Driver(x11.Window):
    def __init__(self, connection, process, scale, path):
        self.path = path
        super().__init__(connection, process, scale)

    def find(self):
        # 独立设置窗口可能与主窗同时映射，只激活样例当前报告的窗口。
        state = self.read()
        if state:
            xid = state["window"]["xid"]
            if self.property(xid, b"_NET_WM_PID") == [self.process.pid] and self.attributes(xid).map_state == 2:
                return xid

    def read(self):
        if not self.path.exists():
            return
        state = validate.read_json(self.path)
        validate.validate_state(state, PLAN)
        if state["status"] != "ready" or state["pid"] != self.process.pid:
            raise ValueError(state)
        return state

    def until(self, test, desc):
        def poll():
            state = self.read()
            if state and test(state):
                return state
        try:
            return self.wait(poll, timeout=4)
        except RuntimeError as error:
            state = self.read() or {}
            raise RuntimeError(f"{desc} 超时，焦点 {state.get('focus')}，"
                               f"窗口 {state.get('window')}，活动 {state.get('active')}，"
                               f"值 {state.get('values')}，对象 {list(state.get('objects', {}))}") from error

    def key(self, name, pressed=None):
        code = self.x.XKeysymToKeycode(self.display, self.x.XStringToKeysym(name.encode()))
        if not code:
            raise ValueError(name)
        for down in ((True, False) if pressed is None else (pressed,)):
            self.input.XTestFakeKeyEvent(self.display, code, down, 0)
        self.x.XSync(self.display, False)

    def point(self, state, target):
        window = state["window"]
        attrs = self.attributes(window["xid"])
        if attrs.map_state != 2:
            raise RuntimeError("窗口未映射")
        x, y = state["objects"][target]["hit"]
        return attrs.x + round(x * self.scale), attrs.y + round(y * self.scale)

    def move_to(self, state, target):
        x, y = self.point(state, target)
        self.input.XTestFakeMotionEvent(self.display, 0, x, y, 0)
        self.x.XSync(self.display, False)
        time.sleep(.025)

    def click_button(self, button):
        for pressed in (True, False):
            self.input.XTestFakeButtonEvent(self.display, button, pressed, 0)
        self.x.XSync(self.display, False)

    def send(self, state, step):
        op = step["action"]
        target = step.get("target")
        if op == "wait":
            return
        if op == "tab-to":
            for _ in range(25):
                previous = self.read()
                self.tab()
                # 等前一个焦点事件到达，避免高倍率慢帧下连续发送两次 Tab。
                deadline = time.monotonic() + .5
                while time.monotonic() < deadline:
                    time.sleep(.025)
                    current = self.read()
                    if current["seq"] > previous["seq"] and current["focus"] != previous["focus"]:
                        break
                if current["focus"] == target:
                    time.sleep(.12)
                    if self.read()["focus"] == target:
                        return
            raise RuntimeError(f"键盘无法到达 {target}")
        if op == "resize":
            self.resize(*validate.read_json(DATA)["window"][step["size"]])
            return
        if op in ("key", "type"):
            if target and state["focus"] != target:
                raise RuntimeError(f"{target} 尚未聚焦")
            for key in step["text"] if op == "type" else [step["key"]]:
                self.key(key)
            return
        if target == "load":
            button = state["objects"].get(target)
            if not button or button["rect"] != button["clip"]:
                raise RuntimeError("操作通知出现后，加载按钮被裁切")
        self.move_to(state, target)
        if op == "hover":
            return
        if op in ("press", "release-at"):
            self.button(op == "press")
            return
        if op == "scroll":
            for _ in range(abs(step["ticks"])):
                self.click_button(5 if step["ticks"] > 0 else 4)
            return
        if op == "ctrl-click":
            self.key("Control_L", True)
        self.click_button(3 if op == "right-click" else 1)
        if op == "double-click":
            time.sleep(.06)
            self.click_button(1)
        if op == "ctrl-click":
            self.key("Control_L", False)

    def run_steps(self, scenario, style, framework, layout, capture, rtl, bundle):
        state = self.until(lambda s: validate.matches(s, scenario["before"]), "启动")
        if state["framework"] != framework or state["layout"] != layout or state["window"]["scale"] != self.scale:
            raise RuntimeError(state["window"])
        mapped = Path(f"/proc/{self.process.pid}/maps").read_text()
        plugin = bundle / REGISTRY[framework].files[0]
        load = state["load"]
        if (str(plugin) not in mapped or load.get("direction") != ("rtl" if rtl else "ltr")
                or load.get("styleId") != style or load.get("requestedTheme") != style
                or load.get("fallbackReason") or load.get("drawingFallbackReason")):
            raise RuntimeError(load)
        history = {}
        for step in scenario["steps"]:
            state = self.read()
            try:
                self.send(state, step)
                time.sleep(step.get("atMs", 70) / 1000)
                result = self.until(lambda s: validate.matches(s, step["expect"], history, step["sample"]),
                                    step["id"])
                if step["action"] == "scroll":
                    # 逐个滚轮事件均会更新偏移，待列表静止后再记录跨页比较值。
                    deadline = time.monotonic() + 3
                    while time.monotonic() < deadline:
                        time.sleep(.15)
                        after = self.read()
                        if after["values"]["scroll"] == result["values"]["scroll"]:
                            break
                        result = after
                    else:
                        raise RuntimeError("滚动未停止")
                history[step["id"]] = result
                if capture:
                    dest = self.path.parent / (step["id"] + ".png")
                    subprocess.run(["import", "-window", str(result["window"]["xid"]),
                                    "-define", "png:compression-level=1", dest], check=True, timeout=15)
                    validate.write_state(dest.with_suffix(".json"), result)
            except Exception:
                print("失败步骤", step["id"], flush=True)
                raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--framework", choices=["qt5", "qt6"])
    parser.add_argument("--layout", choices=["modern", "classic"])
    parser.add_argument("--scenario", choices=PLAN["scenarios"])
    parser.add_argument("--style", choices=["standard", "soft", "enhanced"], default="standard")
    parser.add_argument("--scale", type=int, choices=[1, 2], default=1)
    parser.add_argument("--dark", action="store_true")
    parser.add_argument("--rtl", action="store_true")
    parser.add_argument("--extra", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--bundle", type=Path, default=BUNDLE)
    args = parser.parse_args()
    bundle = args.bundle.resolve(strict=True)
    home = Path.home()
    if home.parent != BUNDLE.parent or not home.name.startswith(".widgets-"):
        raise RuntimeError("请通过 widgets/check 创建隔离测试用户")
    connection = x11.connect()
    # 部分 Xvfb 将根窗口扩大了，但指针仍被限制在初始的 1280×1024 输出。
    if args.scale > 1:
        screen = subprocess.check_output(["xrandr", "--current"], text=True)
        if "screen connected " in screen and "screen connected 2600x1800" not in screen:
            subprocess.run("xrandr --newmode large 380 2600 2650 2700 2800 1800 1801 1802 1840".split(), check=True)
            subprocess.run(["xrandr", "--addmode", "screen", "large"], check=True)
            subprocess.run(["xrandr", "--output", "screen", "--mode", "large"], check=True)
    settings(home, "blue", args.dark, "Default", False)
    preview.write_preview_selection(home / "data", args.style)
    root = args.output or home / "capture"
    root.mkdir(parents=True)
    for framework in [args.framework] if args.framework else ["qt5", "qt6"]:
        env = qt_adapter.environment(bundle, REGISTRY[framework], os.environ)
        env["QT_SCALE_FACTOR"] = str(args.scale)
        env["THEMEBRIDGE_WORKSPACE_RTL"] = str(int(args.rtl))
        for layout in [args.layout] if args.layout else ["modern", "classic"]:
            for name in [args.scenario] if args.scenario else PLAN["scenarios"]:
                print(framework, layout, name, flush=True)
                scenario = PLAN["scenarios"][name]
                path = root / framework / layout / name / "state.json"
                path.parent.mkdir(parents=True)
                command = [HERE / "run", "--framework", framework, "--layout", layout,
                           "--page", scenario["start"], "--data", DATA, "--state", path]
                with subprocess.Popen(command, env=env) as process:
                    try:
                        win = Driver(connection, process, args.scale, path)
                        win.run_steps(scenario, args.style, framework, layout, args.output, args.rtl, bundle)
                        if args.extra:
                            verify_extra(win, name, layout)
                    finally:
                        process.terminate()


if __name__ == "__main__":
    main()
