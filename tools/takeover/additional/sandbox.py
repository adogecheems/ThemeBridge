# SPDX-License-Identifier: GPL-3.0-or-later
"""在一次性用户、私有总线和 Xvfb 中运行，禁止连接已有显示。"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from ..__main__ import BUS
from ..contract import HOME, ROOT


def execute(directory, count, *, mediawriter_root=None):
    with tempfile.TemporaryDirectory(prefix=".additional-", dir=ROOT / "build") as tmp:
        home = Path(tmp)
        env = dict(HOME=str(HOME), TMPDIR="/tmp", PATH=os.environ["PATH"], LANG="C.UTF-8",
                   XDG_CURRENT_DESKTOP="GNOME", XDG_SESSION_TYPE="x11", XDG_RUNTIME_DIR="/tmp/runtime",
                   GSETTINGS_BACKEND="keyfile", PYTHONDONTWRITEBYTECODE="1", GIO_USE_VFS="local",
                   GTK_A11Y="none", NO_AT_BRIDGE="1", GDK_BACKEND="x11", GSK_RENDERER="cairo",
                   GDK_DISABLE="gl,vulkan", DBUS_SYSTEM_BUS_ADDRESS="disabled:", QT_FONT_DPI="96",
                   QT_QPA_PLATFORM="xcb", QT_QUICK_BACKEND="software", QML_DISABLE_DISK_CACHE="1",
                   QT_QPA_PLATFORMTHEME="generic", GIO_USE_NETWORK_MONITOR="base", GTK_USE_PORTAL="0")
        for name in ("config", "data", "state", "cache"):
            env[f"XDG_{name.upper()}_HOME"] = str(HOME / name)
            (home / name).mkdir(mode=0o700)
        (home / "services").mkdir()
        (home / "session.conf").write_text(BUS)
        (home / "Xauthority").touch(mode=0o600)
        mounts = []
        for name in ("xvfb-run", "xauth", "Xvfb"):
            binary = shutil.which(name)
            if not binary:
                raise RuntimeError(f"缺少 {name}")
            path = Path(binary).resolve()
            if path.is_relative_to("/home") or path.is_relative_to("/tmp"):
                mounts.extend(("--ro-bind", path, path))
        help_text = subprocess.run(["xvfb-run", "--help"], capture_output=True, text=True)
        display = ["-d", "-w", "0.2"] if "--auto-display" in help_text.stdout + help_text.stderr else ["-a"]
        if mediawriter_root is not None:
            from .mediawriter import mounts_for
            mounts.extend(mounts_for(mediawriter_root))
        command = ["bwrap", "--unshare-pid", "--unshare-net", "--unshare-uts", "--hostname", "ThemeBridge",
                   "--die-with-parent", "--ro-bind", "/", "/", "--proc", "/proc", "--dev", "/dev",
                   "--tmpfs", "/home", "--tmpfs", "/tmp", "--tmpfs", "/run", "--perms", "0700", "--dir",
                   "/tmp/runtime", "--ro-bind", ROOT, ROOT, *mounts, "--bind", home, HOME, "--bind",
                   directory, directory, "--chdir", ROOT, "xvfb-run", *display, "-f", HOME / "Xauthority",
                   "-s", "-screen 0 1680x1024x24 -dpi 96 -noreset", "dbus-run-session",
                   "--config-file", HOME / "session.conf", "--", sys.executable, "-m",
                   "tools.takeover.additional.worker", directory]
        with (directory / "session.log").open("xb") as log:
            subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=120 + count * 45,
                           check=True)
