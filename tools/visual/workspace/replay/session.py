# SPDX-License-Identifier: GPL-3.0-or-later
"""外层只创建测试环境。进入隔离显示后再导入桌面、主题库和样式适配器。"""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[4]
WORKSPACE = Path(__file__).resolve().parents[1]
FRONTENDS = {"gtk3": "gtk3", "gtk4": "gtk4", "libadwaita": "gtk4", "qt5": "widgets",
             "qt6": "widgets", "quick": "quick", "kirigami": "quick"}
_BUS = """<busconfig>
  <type>session</type>
  <listen>unix:tmpdir=/tmp</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*"/>
    <allow receive_sender="*"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""


def write(path, data):
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def fingerprint(folder):
    """记录实际资源内容。不能只用源码提交推断构建是否相同。"""
    digest = sha256()
    for path in sorted(folder.rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts:
            digest.update(path.relative_to(folder).as_posix().encode() + b"\0")
            digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


@contextmanager
def private_desktop(*, x11=True):
    # 短路径可容纳本地 IPC 套接字。不给隔离总线注册宿主自启动服务。
    with TemporaryDirectory(prefix="tb-workspace-", dir="/tmp") as tmp:
        home = Path(tmp)
        for name in ("data", "config", "cache", "state", "run", "tmp"):
            (home / name).mkdir(mode=0o700)
        (home / "session.conf").write_text(_BUS)
        (home / "Xauthority").touch(mode=0o600)
        env = dict(PATH=os.environ["PATH"], LANG="zh_CN.UTF-8", HOME=tmp, TMPDIR=str(home / "tmp"),
                   PYTHONDONTWRITEBYTECODE="1", XDG_RUNTIME_DIR=str(home / "run"), XDG_CURRENT_DESKTOP="GNOME",
                   XDG_SESSION_TYPE="x11", DBUS_SYSTEM_BUS_ADDRESS="disabled:", GSETTINGS_BACKEND="keyfile",
                   GIO_USE_VFS="local", GIO_USE_NETWORK_MONITOR="base", ADW_DISABLE_PORTAL="1",
                   GTK_A11Y="none", NO_AT_BRIDGE="1", GTK_USE_PORTAL="0", GDK_BACKEND="x11",
                   GSK_RENDERER="cairo", GDK_DISABLE="gl,vulkan", QT_QPA_PLATFORM="xcb",
                   QT_QPA_PLATFORMTHEME="generic", QT_FONT_DPI="96", QT_QUICK_BACKEND="software",
                   QT_FORCE_STDERR_LOGGING="1", QML_DISABLE_DISK_CACHE="1")
        for name in ("data", "config", "cache", "state"):
            env[f"XDG_{name.upper()}_HOME"] = str(home / name)
        if not x11:
            yield env, None
            return
        help_text = subprocess.run(["xvfb-run", "--help"], capture_output=True, env=env, text=True)
        display = ["-d", "-w", "0.1"] if "--auto-display" in help_text.stdout + help_text.stderr else ["-a"]
        prefix = ["xvfb-run", *display, "-f", home / "Xauthority", "-s", "-screen 0 2880x2048x24 -dpi 96 -noreset",
                  "dbus-run-session", "--config-file", home / "session.conf", "--"]
        yield env, prefix


def run_case(options, output, *, timeout=150):
    output = output.resolve()
    if not output.is_relative_to((ROOT / "build").resolve()):
        raise ValueError("请在当前工作树的 build/ 下指定新的证据目录")
    output.mkdir(parents=True)
    write(output / "request.json", options)
    with private_desktop() as (env, prefix), (output / "session.log").open("wb") as log:
        cmd = [*prefix, sys.executable, "-m", "tools.visual.workspace.replay.worker", output]
        with subprocess.Popen(cmd, env=env, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                              start_new_session=True) as process:
            try:
                status = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                status = -1
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
        if options.get("navigationProbe"):
            snapshot = Path(env["XDG_RUNTIME_DIR"]) / "workspace-state.json"
            if snapshot.is_file() and not snapshot.is_symlink():
                shutil.copyfile(snapshot, output / "state.json")
    result = output / "result.json"
    data = json.loads(result.read_text()) if result.is_file() else {"options": options, "steps": []}
    if status == -1 or not result.is_file() or status and "error" not in data:
        data.update(complete=False, error="隔离回放超时" if status == -1 else f"子进程提前退出，退出码 {status}")
        write(result, data)
    if status or not data["complete"]:
        raise RuntimeError(f"{data.get('error', '未完成回放')}，见 {output}")
    return data
