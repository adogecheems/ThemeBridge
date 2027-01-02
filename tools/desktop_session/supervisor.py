# SPDX-License-Identifier: GPL-3.0-or-later
"""客体内 GDM 会话记录。只有在一次性客体上才允许切换自动登录账号。"""
import json
import os
from pathlib import Path
import select
import subprocess as sp
import sys
import termios
import time
import traceback

from protocol import APPS_MODES, PREFIX, check, guard, schedule, write


def emit(kind, **record):
    print(PREFIX + json.dumps(dict(kind=kind, **record), ensure_ascii=False), flush=True)


def run(*command, optional=False):
    result = sp.run(command, capture_output=True, timeout=50, text=True, check=not optional)
    return result.stdout.strip()


def wait(test, reason, *, timeout=90):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        result = test()
        if result:
            return result
        time.sleep(.25)
    raise TimeoutError(reason)


def deliver(tty, home, data, index):
    action = data["action"]
    if "app" in data:
        from app_plan import valid_action
        valid_action(index, action, data["app"])
    else:
        check(action in ("menu", "window"), "未知桌面请求")
    emit("request", index=index, **data)
    check(select.select([tty], [], [], 135)[0], "虚拟显示无应答")
    reply = tty.readline().strip()
    if "app" in data:
        reply, _, hashes = reply.partition(" {")
        signatures = json.loads("{" + hashes)
        emit("captured", index=index, action=action, hashes=signatures)
    check(reply == f"TBOK {index} {action}", "显示确认与当前请求不符")
    (home / ("captured-" + action)).touch()


def properties(*cmd):
    return dict(row.split("=", 1) for row in run(*cmd).splitlines() if "=" in row)


def capture(tty, account, phase, index, keep, mode):
    home = Path("/home") / account
    uid = {"fresh": 1001, "existing": 1002}[account]
    unit = f"user@{uid}.service"
    for name in ("captured-menu", "captured-window", "input.json", "entry.json", "result.json",
                 "quit", "failure", "terminal-failure", "signed-in", "session.log"):
        (home / name).unlink(missing_ok=True)
    write(Path("/run/tb-session.json"), dict(account=account, phase=phase))
    if index:
        config = Path("/etc/gdm/custom.conf")
        lines = [("AutomaticLogin=" + account if line.startswith("AutomaticLogin=") else line)
                 for line in config.read_text().splitlines()]
        config.write_text("\n".join(lines) + "\n")
        run("systemctl", "start", "gdm")
    emit("start", index=index, account=account, phase=phase)

    def ready():
        if (home / "failure").exists():
            raise RuntimeError((home / "session.log").read_text()[-3000:])
        request = home / "input.json"
        if request.exists():
            action = json.loads(request.read_text())
            request.unlink()
            deliver(tty, home, action, index)
        return (home / "signed-in").exists()

    try:
        # 四种样式现在共用一次登录，单次启动、交互和退出仍按原时限核验。
        active_limit = 1500 if mode in APPS_MODES else 750
        wait(ready, "桌面证据采集超时", timeout=active_limit if phase == "active" else 500)
    except Exception:
        for filename in ("entry.json", "session.log"):
            if (home / filename).is_file():
                print(filename, (home / filename).read_text()[-4300:], flush=True)
        raise
    sid = run("loginctl", "show-user", account, "-p", "Display", "--value")
    check(sid.isdigit(), "没有实际登录会话号")
    session = properties("loginctl", "show-session", sid, "-p", "Id", "-p", "Service",
                         "-p", "Class", "-p", "Type", "-p", "State", "-p", "User")
    manager = run("systemctl", "show", unit, "-p", "InvocationID", "--value")
    record = json.loads((home / "result.json").read_text())
    check(record["account"] == account and record["phase"] == phase and session["User"] == str(uid),
          "当前账号与实测记录不符")
    if (home / "session.log").is_file():
        log = (home / "session.log").read_text(errors="replace")[-2500:]
        if log:
            print("桌面日志", index, log, flush=True)
    # 多入口时逐窗上报，将大记录拆开，避免超过系统日志的单行限制。
    for window in record.pop("windows", []):
        emit("window", index=index, data=window)
    emit("session", index=index, data=dict(record, session=session, manager=manager))
    if keep:
        run("loginctl", "enable-linger", account)
    elif phase.startswith("quick-"):
        run("loginctl", "disable-linger", account)
    (home / "quit").touch()
    wait(lambda: not run("loginctl", "show-session", sid, "-p", "State", "--value", optional=True),
         "未完成自然注销")
    if not keep:
        wait(lambda: run("systemctl", "show", unit, "-p", "ActiveState", "--value") == "inactive",
             "旧用户管理器没有退出")
    run("systemctl", "stop", "gdm")
    emit("logout", index=index, session=sid, retained=keep)


def supervise():
    with open("/dev/ttyS0", "r") as tty:
        args = termios.tcgetattr(tty)
        args[3] &= ~termios.ECHO
        termios.tcsetattr(tty, termios.TCSANOW, args)
        mode = Path("/opt/session/mode").read_text().strip()
        order = schedule(mode)
        emit("boot", mode=mode, kernel=os.uname().release, shell=run("gnome-shell", "--version"),
             source=json.loads(Path("/opt/session/source.json").read_text()),
             boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip())
        for index, (account, phase) in enumerate(order):
            keep = index + 1 < len(order) and order[index + 1][1].startswith("quick-")
            capture(tty, account, phase, index, keep, mode)
        emit("done", count=len(order))


if __name__ == "__main__":
    guard(Path("/proc/cmdline").read_text(), Path.home(), os.getuid())
    check(os.getuid() == 0 and Path(__file__).resolve() == Path("/opt/session/supervisor.py"),
          "需从一次性客体的登录服务启动")
    try:
        supervise()
    except Exception as exc:
        traceback.print_exc()
        emit("failure", reason=str(exc))
        print(run("systemctl", "--no-pager", "--failed", optional=True))
        print(run("loginctl", "list-sessions", optional=True))
        print(run("journalctl", "-b", "--no-pager", "-u", "gdm", "-u", "tb-guest", "-n", "24", optional=True))
    finally:
        sys.stdout.flush()
        sp.run(["systemctl", "poweroff"], check=True)
