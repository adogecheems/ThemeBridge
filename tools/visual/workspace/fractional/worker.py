# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离合成器中按真实客户区位置回放首选项。"""
from hashlib import sha256
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import time

from ..replay.launch import configure, verify_load, mapped_files
from ..replay.session import WORKSPACE, FRONTENDS, write
from ..spec import validate
from .review import (ACTIONS, check_action, check_step, check_screen, origin, projected,
                     require, validate_environment)


def send(desktop, action, previous, screen):
    if action == "workspace":
        return None
    event = dict(action=action, before=previous["state"]["seq"])
    if action == "keyboard":
        event["key"] = "Tab"
        yield from desktop.tab()
    else:
        target = {"ready": "preferences", "pointer": "nav.network", "touch": "stacked.general"}[action]
        event["point"] = projected(previous, target, screen)
        if action in ("ready", "pointer"):
            desktop.move(event["point"]["stage"])
            yield 170
            yield from desktop.click()
        else:
            yield from desktop.tap(event["point"]["stage"])
    return dict(event, sent=True)


def snapshot(desktop, folder, report, proc, manifest, name, event, previous):
    options = report["options"]
    path = folder / "state.json"
    deadline = time.monotonic() + (25 if name in ("workspace", "ready") else 12)
    last_error = "未取得前台窗口"
    stable = None
    while time.monotonic() < deadline:
        yield 75
        require(proc.poll() is None, f"样例提前退出 {proc.returncode}")
        surface = desktop.window(proc.pid)
        if surface is None or not path.is_file():
            stable = None
            continue
        state = validate.read_json(path)
        require(state["status"] == "ready", state.get("message", "样例加载失败"))
        try:
            step = dict(name=name, state=state, event=event, surface=surface,
                        origin=origin(state["window"], surface))
            check_step(step, proc.pid, options, manifest)
            check_action(name, step, previous, report["screen"])
        except (ValueError, KeyError) as exc:
            stable = None
            last_error = str(exc)
            continue
        # 连续多次观察完整状态，等待窗口装饰、焦点切换和客户区一起稳定。
        token = (surface, {k: v for k, v in state.items() if k != "seq"})
        if stable is None or stable[0] != token:
            stable = (token, time.monotonic())
            continue
        if time.monotonic() - stable[1] < 0.24:
            continue
        step["load"] = verify_load(options, report["environment"]["theme"], state, mapped_files(proc.pid))
        image = folder / (name + ".png")
        desktop.capture(image)
        if (surface != desktop.window(proc.pid)
                or token[1] != {k: v for k, v in validate.read_json(path).items() if k != "seq"}):
            stable = None
            last_error = "截图时窗口或状态有变化"
            continue
        step["sha256"] = sha256(image.read_bytes()).hexdigest()
        return step
    raise ValueError(f"{name} 操作超时，{last_error}")


def sequence(desktop, folder, env, report):
    options = report["options"]
    report["screen"] = yield from desktop.configure(options["scale"])
    check_screen(report["screen"], options["scale"])
    yield 300
    framework = options["framework"]
    manifest = validate.load_manifest()
    data = folder / "data.json"
    shutil.copyfile(WORKSPACE / "spec/data.json", data)
    args = [WORKSPACE / FRONTENDS[framework] / "run", "--framework", framework, "--layout",
            options["layout"], "--page", "transfers", "--data", data, "--state", folder / "state.json"]
    proc = subprocess.Popen(args, env=env)
    report["pid"] = proc.pid
    previous = None
    try:
        for name in ACTIONS:
            event = yield from send(desktop, name, previous, report["screen"])
            previous = yield from snapshot(desktop, folder, report, proc, manifest, name, event, previous)
            report["steps"].append(previous)
            write(folder / "result.json", report)
    except Exception:
        desktop.capture(folder / "failed.png")
        raise
    finally:
        if proc.poll() is None:
            proc.terminate()
            for _ in range(30):
                if proc.poll() is not None:
                    break
                yield 45
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
    report["complete"] = True


def main(folder):
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    validate_environment(os.environ, os.uname().nodename)
    from .compositor import Desktop, SOCKET

    options = validate.read_json(folder / "options.json")
    env, build, info = configure(options)
    for key in ("GDK_SCALE", "QT_SCALE_FACTOR", "QT_FONT_DPI"):
        env.pop(key, None)
    env["WAYLAND_DISPLAY"] = SOCKET
    report = dict(options=options, environment=info, build=build, complete=False, steps=[])
    try:
        desktop = Desktop()
        desktop.run(sequence(desktop, folder, env, report))
    except Exception as exc:
        report["error"] = str(exc)
        raise
    finally:
        write(folder / "result.json", report)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
