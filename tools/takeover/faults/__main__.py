# SPDX-License-Identifier: GPL-3.0-or-later
"""分账户串行验证普通入口的故障识别、重试和恢复。"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from ..__main__ import BUS
from ..contract import HOME, ROOT, build_id, write
from . import CASES
from .audit import audit

BUNDLE = ROOT / "build/bundle"


def execute(case, folder):
    folder.mkdir()
    with tempfile.TemporaryDirectory(prefix=".fault-", dir=ROOT / "build") as tmp:
        home = Path(tmp)
        for name in ("services", "config", "cache", "data", "state"):
            (home / name).mkdir(mode=0o700)
        (home / "session.conf").write_text(BUS)
        (home / "Xauthority").touch(mode=0o600)
        if case == "kirigami":
            daemon = shutil.which("kdeconnectd")
            if not daemon:
                raise RuntimeError("缺少 kdeconnectd")
            (home / "services/org.kde.kdeconnect.service").write_text(
                f"[D-BUS Service]\nName=org.kde.kdeconnect\nExec={daemon}\n")
        if case.startswith("gtk4"):
            service = Path("/usr/share/dbus-1/services/org.gnome.Nautilus.service")
            shutil.copyfile(service, home / "services" / service.name)
        # 保留构建中相对的共享资源链接。每个副本独立复制，禁止硬链接到原构建。
        shutil.copytree(BUNDLE, home / "bundle", symlinks=True)
        env = dict(HOME=str(HOME), TMPDIR="/tmp", PATH=os.environ["PATH"], LANG="zh_CN.UTF-8",
                   XDG_CURRENT_DESKTOP="GNOME", XDG_SESSION_TYPE="x11", XDG_RUNTIME_DIR="/tmp/runtime",
                   GSETTINGS_BACKEND="keyfile", PYTHONDONTWRITEBYTECODE="1", GIO_USE_VFS="local",
                   GTK_A11Y="none", NO_AT_BRIDGE="1", GDK_BACKEND="x11", GSK_RENDERER="cairo",
                   GDK_DISABLE="gl,vulkan", DBUS_SYSTEM_BUS_ADDRESS="disabled:", QT_FONT_DPI="96",
                   QT_QPA_PLATFORM="xcb", QT_QUICK_BACKEND="software", QML_DISABLE_DISK_CACHE="1",
                   QT_QPA_PLATFORMTHEME="generic", QT_FORCE_STDERR_LOGGING="1",
                   GIO_USE_NETWORK_MONITOR="base", ADW_DISABLE_PORTAL="1", GTK_USE_PORTAL="0")
        for name in ("config", "data", "state", "cache"):
            env[f"XDG_{name.upper()}_HOME"] = str(HOME / name)
        binaries = []
        for program in ("xvfb-run", "xauth", "Xvfb"):
            path = shutil.which(program)
            if not path:
                raise RuntimeError(f"缺少 {program}")
            binaries.append(Path(path).resolve())
        mounts = [item for p in binaries if p.is_relative_to("/home") or p.is_relative_to("/tmp")
                  for item in ("--ro-bind", p, p)]
        help_text = subprocess.run(["xvfb-run", "--help"], capture_output=True, text=True)
        display = ["-d", "-w", "0.2"] if "--auto-display" in help_text.stdout + help_text.stderr else ["-a"]
        command = ["bwrap", "--unshare-pid", "--unshare-net", "--unshare-uts", "--hostname", "ThemeBridge",
                   "--die-with-parent", "--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev",
                   "--tmpfs", "/home", "--tmpfs", "/tmp", "--tmpfs", "/run", "--perms", "0700", "--dir",
                   "/tmp/runtime", "--ro-bind", ROOT, ROOT, *mounts, "--bind", home, HOME,
                   "--bind", home / "bundle", BUNDLE, "--bind", folder, folder, "--chdir", ROOT,
                   "xvfb-run", *display, "-f", HOME / "Xauthority", "-s", "-screen 0 1280x1024x24 -dpi 96 -noreset",
                   "dbus-run-session", "--config-file", HOME / "session.conf", "--", sys.executable, "-m",
                   "tools.takeover.faults.worker", folder]
        with (folder / "session.log").open("wb") as log:
            subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=480, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--output", type=Path)
    group.add_argument("--audit", type=Path)
    parser.add_argument("--cases", choices=CASES, nargs="+")
    parser.add_argument("--require-scope", action="store_true", help="要求提交结果明确列出实际配置范围")
    args = parser.parse_args()
    cases = args.cases or list(CASES)
    if len(set(cases)) != len(cases) or args.audit and args.cases:
        parser.error("场景不得重复，离线复核沿用原计划")
    dest = (args.output or args.audit).resolve()
    try:
        if args.output:
            if (not dest.is_relative_to(ROOT / "build") or dest.is_relative_to(BUNDLE)
                    or BUNDLE.resolve() != BUNDLE
                    or any(p.is_symlink() and not p.resolve().is_relative_to(BUNDLE) for p in BUNDLE.rglob("*"))):
                raise ValueError("需要当前工作树下独立的 build 目录，构建链接不得指向外部")
            dest.mkdir(parents=True)
            write(dest / "request.json", dict(version=1, cases=cases, build=build_id(BUNDLE),
                                               requireScope=args.require_scope))
            for case in cases:
                print(f"正在复验 {case}", flush=True)
                execute(case, dest / case)
        for result in audit(dest, require_scope=args.require_scope):
            print(result)
    except (KeyError, TypeError, ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"资源故障复核未通过，{exc}，见 {dest}\n")


if __name__ == "__main__":
    main()
