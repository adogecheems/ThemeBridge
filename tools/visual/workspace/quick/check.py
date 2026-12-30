# SPDX-License-Identifier: GPL-3.0-or-later
"""在独立的 Xvfb 内对真实 Qt Quick 窗口发送样例清单规定的输入。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time

from themebridge import core, preview, qt_adapter
from themebridge.engines import REGISTRY
from ... import x11
from ..scroll import scroll_history, wait_scroll
from ..spec import validate

HERE = Path(__file__).parent
BUNDLE = Path("build/bundle").resolve()
DATA = HERE.parent / "spec/data.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--framework", choices=["quick", "kirigami"], default="quick")
    parser.add_argument("--layout", choices=["modern", "classic"], default="modern")
    parser.add_argument("--scenario", default="handoff")
    parser.add_argument("--scale", type=int, choices=(1, 2), default=1)
    parser.add_argument("--style", default="standard")
    parser.add_argument("--rtl", action="store_true")
    parser.add_argument("--extra", action="store_true", help="清单通过后复核本页手动操作")
    parser.add_argument("--dark", action="store_true")
    parser.add_argument("--high-contrast", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    home = Path.home().resolve()
    if (home.parent != Path("build/workspace/quick").resolve() or not home.name.startswith(".test-")
            or os.getenv("XDG_DATA_HOME") != str(home / "data")
            or os.getenv("XDG_CONFIG_HOME") != str(home / "config")
            or not (home / "session.conf").is_file()):
        raise RuntimeError("必须使用 quick/check 在隔离环境中运行")
    connection = x11.connect()
    if args.scale == 2:
        config = subprocess.check_output(["xrandr", "--current"], text=True, env=dict(os.environ, LANG="C"))
        if "screen connected 1280x1024" in config:
            subprocess.run(["xrandr", "--newmode", "large", "380", "2600", "2650", "2700",
                            "2800", "1800", "1801", "1802", "1840"], check=True)
            subprocess.run(["xrandr", "--addmode", "screen", "large"], check=True)
            subprocess.run(["xrandr", "--output", "screen", "--mode", "large"], check=True)
    if not args.output.resolve().is_relative_to(Path("build").resolve()):
        raise ValueError("证据请放在 build/ 下")
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = validate.load_manifest()
    env = qt_adapter.environment(BUNDLE, REGISTRY[args.framework], os.environ)
    env["QT_SCALE_FACTOR"] = str(args.scale)
    env["QT_FORCE_STDERR_LOGGING"] = "1"
    env["THEMEBRIDGE_PREVIEW_FONT"] = "1"
    env["XDG_DATA_DIRS"] = str(BUNDLE) + ":/usr/share"
    if args.rtl:
        env["THEMEBRIDGE_WORKSPACE_RTL"] = "1"
    name = core.theme_name("blue", args.dark, args.style)
    scheme = "prefer-dark" if args.dark else "prefer-light"
    preview.write_preview_selection(Path(env["XDG_DATA_HOME"]), args.style)
    keyfile = Path(env["XDG_CONFIG_HOME"]) / "glib-2.0/settings/keyfile"
    keyfile.parent.mkdir(parents=True)
    keyfile.write_text(f"[org/gnome/desktop/interface]\ngtk-theme='{name}'\nfont-name='Adwaita Sans 11'\n"
                       f"accent-color='blue'\ncolor-scheme='{scheme}'\n"
                       f"[org/gnome/desktop/a11y/interface]\nhigh-contrast={str(args.high_contrast).lower()}\n")
    scenario = manifest["scenarios"][args.scenario]
    state = args.output / "state.json"
    if state.exists():
        raise ValueError("请使用新的输出目录")
    with subprocess.Popen([HERE / "run", "--framework", args.framework, "--layout", args.layout,
                           "--page", scenario["start"], "--data", DATA, "--state", state], env=env) as proc:
        history = {}
        try:
            window = x11.Window(connection, proc, args.scale)

            def read():
                if not state.exists():
                    return None
                current = validate.read_json(state)
                validate.validate_state(current, manifest)
                if current["status"] == "error":
                    raise RuntimeError(current["message"])
                info = current["window"]
                if info["xid"] != window.xid:
                    window.xid = info["xid"]
                    if window.property(window.xid, b"_NET_WM_PID") != [proc.pid]:
                        raise RuntimeError("窗口进程不匹配")
                    window.x.XSetInputFocus(window.display, window.xid, 1, 0)
                    window.x.XSync(window.display, False)
                return current

            def key(code, down=None):
                value = window.x.XKeysymToKeycode(window.display, code)
                for pressed in ([down] if down is not None else [True, False]):
                    window.input.XTestFakeKeyEvent(window.display, value, pressed, 0)
                    window.x.XSync(window.display, False)

            def button(num, down=None):
                for pressed in ([down] if down is not None else [True, False]):
                    window.input.XTestFakeButtonEvent(window.display, num, pressed, 0)
                    window.x.XSync(window.display, False)
                    if down is None and pressed:
                        time.sleep(.04)
                return time.monotonic()

            def wait(expect, sample=(), delay=.10, *, condition=None):
                stable = since = None

                def match():
                    nonlocal stable, since
                    now = read()
                    if (not now or not validate.matches(now, expect, history, sample)
                            or condition is not None and not condition(now)):
                        stable = since = None
                        return None
                    if stable != now["seq"]:
                        stable, since = now["seq"], time.monotonic()
                    if time.monotonic() - since >= delay:
                        return now
                return window.wait(match, timeout=10)

            def record(name, now, screenshot=True):
                size = now["window"]
                if screenshot:
                    window.capture(args.output / (name + ".png"), (size["width"], size["height"]))
                (args.output / (name + ".json")).write_text(json.dumps(now, ensure_ascii=False))

            current = wait(scenario["before"])
            record("start", current)
            print(current["load"], flush=True)
            load = current["load"]
            if load["direction"] != ("rtl" if args.rtl else "ltr") or load["highContrast"] != args.high_contrast:
                raise RuntimeError("未采用指定的布局方向或高对比度设置")
            maps = Path(f"/proc/{proc.pid}/maps").read_text()
            for library in REGISTRY[args.framework].files:
                if library.endswith(".so") and str((BUNDLE / library).resolve()) not in maps:
                    raise RuntimeError(f"未加载 {library}")
            if (current["pid"] != proc.pid or load["requestedTheme"] != args.style
                    or not load["quickLoaded"] or load["style"] != "ThemeBridgeQt"
                    or args.framework == "kirigami" and not load["kirigamiLoaded"]
                    or load["styleId"] != ("standard" if args.high_contrast else args.style)
                    or load["fallbackReason"] != ("high-contrast" if args.high_contrast else "")
                    or load["drawingFallbackReason"]):
                raise RuntimeError("引擎检查失败")
            for step in scenario["steps"]:
                action = step["action"]
                target = step.get("target")
                print(step["id"], flush=True)
                current = read()
                if action == "resize":
                    window.resize(*validate.read_json(DATA)["window"][step["size"]])
                elif action == "tab-to":
                    # 负载高时，下一次快照可能晚于两次按键。先等真实焦点移动，避免越过导航项。
                    def focus_changed():
                        now = read()
                        if now and now["active"] and now["focus"] not in (None, current["focus"]):
                            return now

                    for _ in range(25):
                        window.tab()
                        current = window.wait(focus_changed, timeout=6)
                        if current["focus"] == target:
                            break
                elif action in ("key", "type"):
                    if target and current["focus"] != target:
                        raise RuntimeError("输入目标没有焦点")
                    if action == "key":
                        key({"Tab": 0xff09, "space": 32}[step["key"]])
                    else:
                        for char in step["text"]:
                            key(ord(char))
                elif action != "wait":
                    x, y = current["objects"][target]["hit"]
                    window.move(round(x + current["window"]["x"]), round(y + current["window"]["y"]))
                    time.sleep(.035)
                    if action == "scroll":
                        for _ in range(step["ticks"]):
                            button(5)
                    elif action == "ctrl-click":
                        key(0xffe3, True)
                        button(1)
                        key(0xffe3, False)
                    elif action in ("click", "right-click", "double-click"):
                        sent = button(3 if action == "right-click" else 1)
                        if action == "double-click":
                            button(1)
                    elif action in ("press", "release-at"):
                        sent = button(1, action == "press")
                        if action == "release-at":
                            window.wait(lambda: True if "pressed" not in read()["objects"]["action"]["states"]
                                        else None, timeout=3)
                    elif action != "hover":
                        raise RuntimeError(action)
                if "atMs" in step:
                    deadline = sent + step["atMs"] / 1000
                    time.sleep(max(0, deadline - time.monotonic()))
                    current = read()
                    if time.monotonic() - deadline > 1 / 60:
                        raise RuntimeError(f"已错过 {step['id']} 的取样时间")
                    if not validate.matches(current, step["expect"], history, step["sample"]):
                        raise RuntimeError(f"未在指定时点观察到 {step['id']}")
                elif action == "scroll":
                    current = wait_scroll(window, read, step, history, timeout=10)
                else:
                    current = wait(step["expect"], step["sample"])
                history[step["id"]] = current
                record(step["id"], current, screenshot=step["id"] in {
                    "multi", "keyboard", "pointer", "narrow", "context", "choose", "expand", "vertical", "zoom", "prompt"})
                time.sleep(.06)
            if args.extra:
                from .interactions import probe
                probe(args.scenario, args.layout, read, record, window, button, key, wait)
        except Exception:
            if proc.poll() is None and state.exists():
                last = read()
                print(scroll_history(history, last))
                print(last["focus"], last["values"], list(last["objects"])[:20])
                record("failure", last)
            raise
        finally:
            proc.terminate()


if __name__ == "__main__":
    main()
