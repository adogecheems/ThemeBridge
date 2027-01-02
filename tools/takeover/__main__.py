# SPDX-License-Identifier: GPL-3.0-or-later
"""在无网络的临时账户中对照桌面文件、普通 shell 和排障入口。"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from .applications import APPS, ENTRIES, matrix
from .contract import COLORS, HOME, OLD, PROFILES, ROOT, audit, build_id, personal_plan, plan, write
from .report import render, summary

BUS = """<busconfig>
  <type>session</type>
  <servicedir>services</servicedir>
  <listen>unix:tmpdir=/tmp</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*"/>
    <allow receive_sender="*"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""


def legacy_modules(path):
    if not path.is_dir() or not all((path / lib).is_file() for lib in (
            "qt6/styles/libqtadwaita6.so", "qml/QtAdwaita/Theme/libqtadwaitatheme.so")):
        raise ValueError("此反例需要已有的 QtAdwaita Widgets 与 Quick 插件，请用 --qtadwaita 指定只读目录")
    return ["--ro-bind", path, OLD]


def execute(profile, styles, bundle, output, legacy, apps=None, entries=None):
    directory = output.resolve()
    build = (ROOT / "build").resolve()
    if not directory.is_relative_to(build) or directory == build:
        raise ValueError("证据应放在当前工作树 build 下的新目录")
    request = dict(version=1, profile=profile, styles=styles, build=build_id(bundle),
                   plan=list(plan(profile, styles)), **personal_plan(styles))
    if apps:
        request.update(version=2, apps=apps, entries=entries, plan=list(matrix(profile, styles, apps, entries)))
    extra = legacy_modules(legacy.resolve()) if profile in ("override", "combined") else []
    directory.mkdir(parents=True)
    write(directory / "request.json", request)
    with tempfile.TemporaryDirectory(prefix=".entry-", dir=build) as tmp:
        home = Path(tmp)
        for folder in ("services", "config", "cache", "data", "state"):
            (home / folder).mkdir(mode=0o700)
        (home / "session.conf").write_text(BUS)
        (home / "Xauthority").touch(mode=0o600)
        if not apps or "kdeconnect-app" in apps:
            daemon = shutil.which("kdeconnectd")
            if not daemon:
                raise RuntimeError("需要 kdeconnectd")
            (home / "services/org.kde.kdeconnect.service").write_text(
                f"[D-BUS Service]\nName=org.kde.kdeconnect\nExec={daemon}\n")
        if apps and "nautilus" in apps:
            service = Path("/usr/share/dbus-1/services/org.gnome.Nautilus.service")
            shutil.copyfile(service, home / "services" / service.name)
        env = dict(HOME=str(HOME), TMPDIR="/tmp", PATH=os.environ["PATH"], LANG="zh_CN.UTF-8",
                   XDG_CURRENT_DESKTOP="GNOME", XDG_SESSION_TYPE="x11", XDG_RUNTIME_DIR="/tmp/runtime",
                   GSETTINGS_BACKEND="keyfile", PYTHONDONTWRITEBYTECODE="1", GIO_USE_VFS="local",
                   GTK_A11Y="none", NO_AT_BRIDGE="1", GDK_BACKEND="x11", GSK_RENDERER="cairo",
                   GDK_DISABLE="gl,vulkan", DBUS_SYSTEM_BUS_ADDRESS="disabled:", QT_FONT_DPI="96",
                   QT_QPA_PLATFORM="xcb", QT_QUICK_BACKEND="software", QML_DISABLE_DISK_CACHE="1",
                   QT_QPA_PLATFORMTHEME="generic", QT_FORCE_STDERR_LOGGING="1")
        if apps:
            # 独立总线没有桌面门户。直接使用临时用户的 GSettings 读取强调色。
            env.update(GIO_USE_NETWORK_MONITOR="base", ADW_DISABLE_PORTAL="1", GTK_USE_PORTAL="0")
        for name in ("config", "data", "state", "cache"):
            env[f"XDG_{name.upper()}_HOME"] = str(HOME / name)
        binaries = [Path(shutil.which(name)).resolve() for name in ("xvfb-run", "xauth", "Xvfb")]
        mounts = [item for p in binaries if p.is_relative_to("/home") or p.is_relative_to("/tmp")
                  for item in ("--ro-bind", p, p)]
        help_text = subprocess.run(["xvfb-run", "--help"], capture_output=True, text=True)
        display = ["-d", "-w", "0.2"] if "--auto-display" in help_text.stdout + help_text.stderr else ["-a"]
        command = ["bwrap", "--unshare-pid", "--unshare-net", "--unshare-uts", "--hostname", "ThemeBridge",
                   "--die-with-parent", "--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev",
                   "--tmpfs", "/home", "--tmpfs", "/tmp", "--tmpfs", "/run", "--perms", "0700", "--dir",
                   "/tmp/runtime", "--ro-bind", ROOT, ROOT, *mounts, *extra, "--bind", home, HOME, "--bind",
                   directory, directory, "--chdir", ROOT, "xvfb-run", *display, "-f", HOME / "Xauthority",
                   "-s", "-screen 0 1280x1024x24 -dpi 96 -noreset", "dbus-run-session",
                   "--config-file", HOME / "session.conf", "--", sys.executable, "-m",
                   "tools.takeover.desktop", directory]
        with (directory / "session.log").open("wb") as log:
            subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=max(480, len(request["plan"]) * 45), check=True)
    return audit(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qtadwaita", type=Path, default=Path.home() / ".local/share/QtAdwaita")
    parser.add_argument("--profile", choices=PROFILES, default="clean")
    parser.add_argument("--styles", choices=COLORS, nargs="+", default=["soft", "enhanced"])
    parser.add_argument("--apps", choices=APPS, nargs="+", help="启用多应用实窗检查，默认保留原 KDE Connect 对照")
    parser.add_argument("--entries", choices=ENTRIES, nargs="+", help="与 --apps 一起指定适用入口")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path)
    group.add_argument("--audit", type=Path)
    args = parser.parse_args()
    if args.entries and not args.apps or args.audit and args.apps:
        parser.error("--entries 需要 --apps，离线复核沿用原计划")
    try:
        if args.audit:
            result = audit(args.audit)
        else:
            programs = ("bwrap", "xvfb-run", "xauth", "Xvfb", "dbus-run-session",
                        "gtk-launch", "qml6", "gsettings", "bash", "gio", "gdbus")
            apps = args.apps or ["kdeconnect-app"]
            programs += tuple(apps) + (("kdeconnectd",) if "kdeconnect-app" in apps else ())
            if missing := [name for name in programs if not shutil.which(name)]:
                raise RuntimeError("缺少程序 " + "、".join(missing))
            result = execute(args.profile, args.styles, ROOT / "build/bundle", args.output, args.qtadwaita, args.apps, args.entries)
            render(args.output, result)
    except subprocess.SubprocessError:
        parser.exit(1, f"隔离桌面运行失败或超时，见 {args.output / 'session.log'}\n")
    except (KeyError, TypeError, OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"入口对照未通过，{error}，见 {args.output or args.audit}\n")
    print(f'已核对 {len(result["entries"])} 次实窗检查，原配置和实窗均已恢复')
    for item in result["entries"]:
        print(summary(item))
    if any(item["status"] == "conflict" for item in result["entries"]):
        print("已复现冲突。普通入口未生效，不能作为产品验收通过。")


if __name__ == "__main__":
    main()
