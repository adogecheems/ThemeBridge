# SPDX-License-Identifier: GPL-3.0-or-later
"""只在无盘、断网的临时 GNOME 客体中运行，普通入口不注入任何主题变量。"""
import ast
import json
import os
import re
from pathlib import Path
import shlex
import subprocess as sp
import sys
import time

import activation
from protocol import APPS_MODES, KEYS, check, digest, guard, review_apply, review_result, sync_running, write

HOME = Path.home()
ROOT = Path("/opt/tb")
BUNDLE = ROOT / "build/bundle"
CLI = ROOT / "bin/themebridge"
MARKER = HOME / ".local/share/themebridge/.themebridge-integration.json"
THEMES = HOME / ".local/share/themes"
GTK3_MODULE = BUNDLE / "gtk3/libthemebridge-gtk3.so"
GTK4_MODULE = BUNDLE / "gtk4/libthemebridge-gtk4.so"
PLUGINS = dict(widgets="qt/qt6/styles/libthemebridgeqt6.so",
               quick="qt/qml/ThemeBridgeQt/Theme/libthemebridgeqttheme.so",
               kirigami="qt/qt6/kf6/kirigami/platform/ThemeBridgeQt.so")


def run(*cmd):
    try:
        return sp.check_output(cmd, timeout=40, text=True).strip()
    except sp.CalledProcessError as error:
        if cmd[0] == CLI:
            if error.stdout:
                print("命令行错误", re.sub("[0-9a-f]{64}", "[已省略]", error.stdout)[-1500:])
            raise RuntimeError(f"主题命令 {cmd[1]} 退出码 {error.returncode}") from None
        raise


def wait(test, reason, timeout=45):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = test()
        if found:
            return found
        time.sleep(.15)
    raise TimeoutError(reason)


def preference(key):
    return ast.literal_eval(run("gsettings", "get", "org.gnome.desktop.interface", key))


def change(key, value):
    run("gsettings", "set", "org.gnome.desktop.interface", key, value)


def chosen(name):
    def ready():
        if (preference("gtk-theme") == name and list(THEMES.glob("ThemeBridge-*")) == [THEMES / name]
                and (THEMES / name).is_symlink() and (THEMES / name / "gtk-4.0/gtk.css").is_file()
                and json.loads(MARKER.read_text())["themes"] == [name]):
            return name
    return wait(ready, "等待 GTK 唯一入口 " + name)


def watching():
    units = run("systemctl", "--user", "list-units", "--plain", "--no-legend", "--no-pager", "--full",
                "--state=running", "*themebridge*")
    if units:
        print("运行单元", units)
    return sync_running(units)


def user_environment():
    entries = dict(line.split("=", 1) for line in run("systemctl", "--user", "show-environment").splitlines()
                   if "=" in line)
    result = {}
    for key in KEYS:
        value = entries.get(key)
        if value and value.startswith("$'") and value.endswith("'"):
            value = ast.literal_eval(value[1:])
        result[key] = value
    return result


def inherited():
    return {key: os.getenv(key) for key in KEYS}


def terminal(*flags):
    # Console 启动交互式 Bash，再由该 shell 导出本次实际继承的五项设置。
    target = HOME / "terminal.json"
    target.unlink(missing_ok=True)
    # 最后一个标签关闭后 Console 进程仍可驻留。等实际终端子进程回报，不能等服务退出。
    cmd = shlex.join(["python3", "/opt/session/guest.py", "terminal", *flags])
    started = time.monotonic()
    proc = sp.Popen(["kgx", "--", "bash", "-ic", cmd + ' 2>"$HOME/terminal-error"'])
    try:
        def complete():
            failure = HOME / "terminal-failure"
            if failure.exists():
                raise RuntimeError((HOME / "terminal-error").read_text()[-2000:])
            return target.is_file()
        # 冷启动桌面服务可能触发多次 25 秒的门户等待，留存原始耗时和警告。
        wait(complete, "GNOME Console 未启动终端进程", timeout=200 if flags else 145)
    except TimeoutError as error:
        sp.run(["systemctl", "--user", "--no-pager", "--full", "status", "xdg-desktop-portal.service",
                "xdg-desktop-portal-gnome.service", "xdg-desktop-portal-gtk.service"], timeout=15)
        details = HOME / "terminal-error"
        raise RuntimeError(f"Console 返回 {proc.poll()}，{details.read_text() if details.is_file() else error}") from error
    result = json.loads(target.read_text())
    result["elapsed"] = round(time.monotonic() - started, 3)
    return result


def request(action, **extra):
    ack = HOME / ("captured-" + action)
    check(not ack.exists(), "本次桌面动作重复")
    write(HOME / "input.json", dict(action=action, **extra))
    wait(ack.exists, "未收到虚拟显示确认 " + action, timeout=140)


def kdeconnect():
    for path in Path("/proc").iterdir():
        if not path.name.isdigit():
            continue
        try:
            if path.stat().st_uid != os.getuid() or (path / "exe").readlink().name != "kdeconnect-app":
                continue
            ticks = int((path / "stat").read_text().rpartition(") ")[2].split()[19])
            mapped = activation.executable_files(path)
            plugins = sorted(key for key, library in PLUGINS.items() if str(BUNDLE / library) in mapped)
            # 只保留被测入口的主题键。菜单进程可能与终端或用户管理器继承不同的值。
            env = activation.environment(path, KEYS)
            return dict(exe="kdeconnect-app", pid=int(path.name), ticks=ticks, plugins=plugins, env=env)
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue


def foreground():
    path = Path(os.environ["XDG_RUNTIME_DIR"]) / "tb-foreground.json"
    return json.loads(path.read_text()) if path.is_file() else {}


def recent():
    sample = foreground()
    if time.monotonic() * 1e6 - sample.get("stamp", 0) < 2e6:
        return sample


def menu(active):
    observer = "foreground@themebridge.test"
    run("gnome-extensions", "enable", observer)
    try:
        wait(recent, "桌面启动动画或前台观察器未就绪", timeout=130)
    except TimeoutError:
        print(run("gnome-extensions", "info", observer))
        print(run("journalctl", "--user", "-b", "--no-pager", "-n", "20"))
        raise
    check(kdeconnect() is None, "菜单操作前已有 KDE Connect 进程")
    request("menu")
    try:
        opened = wait(kdeconnect, "菜单选择后未出现 KDE Connect", timeout=80)
    except TimeoutError:
        print(run("journalctl", "--user", "-b", "--no-pager", "-n", "30"))
        print("实际前台", foreground())
        raise
    time.sleep(2)
    actual = kdeconnect()
    check(actual and (actual["pid"], actual["ticks"]) == (opened["pid"], opened["ticks"]),
          "KDE Connect 窗口未进入稳定实例")
    if active:
        actual = wait(lambda: current if (current := kdeconnect()) and len(current["plugins"]) == 3 else None,
                      "等待实际实例加载三个插件", timeout=130)
    def focused():
        view = recent()
        if (view and view.get("pid") == opened["pid"] and view["focused"] and not view["hidden"]
                and not view["overview"] and view["frame"][2] >= 520 and view["frame"][3] >= 320
                and view["stamp"] - view["since"] >= 1000000):
            return view

    try:
        before = wait(focused, "菜单目标未取得桌面焦点", timeout=125)
    except TimeoutError:
        print(run("journalctl", "--user", "-b", "--no-pager", "-n", "30"))
        print("实际前台", foreground(), kdeconnect())
        raise
    # 快速重登可能实际加载了旧插件，应等到窗口稳定后再记下映射。
    actual = kdeconnect()
    check(actual and (actual["pid"], actual["ticks"]) == (opened["pid"], opened["ticks"]),
          "取窗前菜单实例已变化")
    request("window")
    finished = time.monotonic() * 1e6
    after = wait(lambda: view if (view := focused()) and view["stamp"] >= finished else None,
                 "截图后未核实前台", timeout=10)
    check(before["since"] == after["since"], "截图期间目标窗口或焦点已变化")
    check(kdeconnect() == actual and (actual["pid"], actual["ticks"]) == (opened["pid"], opened["ticks"]),
          "截图前后发生实例或插件变化")
    return dict(actual, before=before, after=after)


def gtk_window(kind):
    import gi
    version = "3" if kind == "gtk3" else "4"
    gi.require_version("Gtk", version + ".0")
    from gi.repository import GLib, Gtk
    if kind == "libadwaita":
        gi.require_version("Adw", "1")
        from gi.repository import Adw
        Adw.init()
        win = Adw.Window()
        win.set_content(Gtk.Button(label="主题桥"))
    else:
        win = Gtk.Window()
        if version == "3":
            win.add(Gtk.Switch())
            win.show_all()
        else:
            win.set_child(Gtk.Button(label="主题桥"))
    win.present()
    loop = GLib.MainLoop()
    GLib.timeout_add(450, lambda: loop.quit())
    loop.run()
    context = win.get_style_context()
    marker, color = context.lookup_color("tb_tab_checked_active" if version == "3" else "tb_profile_loaded")
    if version == "4" and marker:
        marker = [round(getattr(color, c) * 255) for c in ("red", "green", "blue")] == [1, 2, 3]
    target = GTK3_MODULE if version == "3" else GTK4_MODULE
    result = dict(marker=marker, mapped=win.get_mapped(), pid=os.getpid(),
                  module=str(target) in activation.executable_files(Path("/proc/self")),
                  theme=win.get_settings().props.gtk_theme_name)
    win.destroy()
    return result


def observe(style, name):
    gtk = {key: json.loads(run(sys.executable, __file__, key)) for key in ("gtk3", "gtk4", "libadwaita")}
    qt = {}
    for key, args in (("qt5", [BUNDLE / "samples/qt5", "--diagnose"]),
                      ("qt6", [BUNDLE / "samples/qt6", "--diagnose"]),
                      ("quick", ["qml6", ROOT / "themebridge/samples/Diagnose.qml"]),
                      ("kirigami", ["qml6", ROOT / "themebridge/samples/DiagnoseKirigami.qml"])):
        proc = sp.run(args, stdout=sp.PIPE, stderr=sp.STDOUT, timeout=40, text=True,
                      env=dict(os.environ, QT_FORCE_STDERR_LOGGING="1"))
        lines = [row[row.index("{"):] for row in proc.stdout.splitlines() if '"styleId"' in row]
        check(proc.returncode == 0 and len(lines) == 1, f"{key} 没有取得实际样式 {proc.stdout[-450:]}")
        qt[key] = json.loads(lines[0])
    return dict(style=style, entry=name, frameworks=gtk | qt)


def apply_style(style, target, *, first):
    plan = json.loads(run(CLI, "apply", "--style", style, "--preflight", "--json"))
    token = plan.pop("token")
    check(isinstance(token, str) and re.fullmatch("[0-9a-f]{64}", token), "预检确认值无效")
    activation = (ROOT / "themebridge/session.py").is_file()
    print("本次预检", json.dumps(plan, ensure_ascii=False))
    review_apply(HOME.name, style, target, first, plan, activation=activation)
    selected = json.loads(run(CLI, "apply", "--style", style, "--confirm", token, "--json"))
    review_result(plan, selected, activation=activation)
    return plan["needs_confirmation"], dict(review=plan, output=selected, activation=selected.get("activation"),
                                           userManager=user_environment())


def ready_service():
    check(os.getenv("XDG_SESSION_TYPE") == "wayland" and os.getenv("XDG_CURRENT_DESKTOP") == "GNOME"
          and Path(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"]).is_socket(), "需要 GNOME Wayland")
    service = ["systemctl", "--user", "show", "org.gnome.Shell@user.service", "--value"]
    wait(lambda: run(*service, "-p", "ActiveState") == "active", "等待 GNOME Shell")
    return service


def session_info(service, phase, terminal_data):
    existing = HOME / ".config/environment.d/80-existing.conf"
    shell = int(run(*service, "-p", "MainPID"))
    return dict(account=HOME.name, phase=phase, desktop=os.environ["XDG_CURRENT_DESKTOP"],
                  shell=shell, shellProcess=activation.inspect_process(shell, KEYS),
                  dbus=activation.activated(KEYS), launcher=inherited(),
                  userManager=user_environment(), terminal=terminal_data["env"],
                  consoleSeconds=terminal_data["elapsed"],
                  original=digest(existing) if existing.is_file() else None)


def check_restored(result):
    result["watching"] = watching()
    result["gtk"] = preference("gtk-theme")
    result["manual"] = [preference(k) for k in ("accent-color", "color-scheme")]
    candidates = [MARKER, HOME / ".config/autostart/themebridge-sync.desktop",
                  *THEMES.glob("ThemeBridge-*"), *(HOME / ".config/environment.d").glob("*-themebridge*.conf")]
    result["residue"] = [str(p) for p in candidates if p.exists() or p.is_symlink()]


def exercise(phase):
    service = ready_service()
    # Console 用命令启动时会在任务完成后留下只读窗口。先测桌面菜单，避免遮挡目标。
    # 快速重登时保留实际回退，不把预期的插件当作取窗的先决条件。
    desktop_app = menu(phase == "active") if phase != "apply" else None
    terminal_data = terminal("status") if phase.startswith("quick-") else terminal()
    result = session_info(service, phase, terminal_data)
    if desktop_app:
        result["menu"] = desktop_app
    write(HOME / "entry.json", result)
    if phase == "apply":
        check(not MARKER.exists() and not watching(), "登录前已有部署")
        change("accent-color", "pink")
        change("color-scheme", "default")
        result["confirmed"], result["apply"] = apply_style("soft", "ThemeBridge-soft-pink", first=True)
        result["entry"] = chosen("ThemeBridge-soft-pink")
    elif phase == "active":
        result["watching"] = wait(watching, "自动同步服务未启动")
        first = chosen("ThemeBridge-soft-pink")
        result["entries"] = [first]
        result["checks"] = [terminal("soft", first)["check"]]
        write(HOME / "entry.json", result)
        change("accent-color", "teal")
        result["entries"].append(chosen("ThemeBridge-soft-teal"))
        change("color-scheme", "prefer-dark")
        result["entries"].append(chosen("ThemeBridge-soft-teal-dark"))
        _, result["apply"] = apply_style("enhanced", "ThemeBridge-teal-dark", first=False)
        second = chosen("ThemeBridge-teal-dark")
        result["entries"].append(second)
        result["checks"].append(terminal("enhanced", second)["check"])
        result["restore"] = dict(output=run(CLI, "restore"), userManager=user_environment())
    elif phase == "restored":
        check_restored(result)
    elif phase in ("quick-apply", "quick-restore"):
        result["gtk"] = preference("gtk-theme")
        result["watching"] = watching()
        result["status"] = terminal_data["status"]
    elif phase != "smoke":
        raise ValueError("不支持的登录阶段")
    write(HOME / "result.json", result)


if __name__ == "__main__":
    guard(Path("/proc/cmdline").read_text(), HOME, os.getuid())
    check(os.getuid() in (1001, 1002) and Path(__file__).resolve() == Path("/opt/session/guest.py"),
          "只允许客体测试用户")
    mode, *flags = sys.argv[1:]
    if mode == "activation":
        activation.serve()
    elif mode == "terminal":
        try:
            check(sys.stdin.isatty(), "缺少实际终端")
            data = dict(env=inherited())
            if flags == ["status"]:
                data["status"] = json.loads(run(CLI, "status", "--terminal", "--after-login", "--json"))
            elif flags:
                data["check"] = observe(*flags)
            write(HOME / "terminal.json", data)
        except Exception:
            (HOME / "terminal-failure").touch()
            raise
    elif mode in ("gtk3", "gtk4", "libadwaita"):
        print(json.dumps(gtk_window(mode)))
    else:
        if Path("/opt/session/mode").read_text().strip() in APPS_MODES:
            from app_guest import exercise_apps
            exercise_apps(sys.modules[__name__], mode)
        else:
            exercise(mode)
