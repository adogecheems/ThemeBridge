# SPDX-License-Identifier: GPL-3.0-or-later
"""GTK 3 样例输入校验及清单以外的原生控件操作。"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.visual.workspace.spec import validate

FRONTEND = ROOT / "tools/visual/workspace/gtk3/run"
DATA = FRONTEND.parent.parent / "spec/data.json"


def command(page, layout, state, data=DATA):
    return [FRONTEND, "--framework", "gtk3", "--layout", layout, "--page", page,
            "--data", data, "--state", state]


class WorkspaceGtk3Tests(unittest.TestCase):
    def test_invalid_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            data, state = path / "input.json", path / "state.json"
            records = validate.read_json(DATA)
            records["files"].append(records["files"][0])
            validate.write_state(data, records)
            result = subprocess.run(command("files", "modern", state, data),
                                    env={"PATH": os.environ["PATH"], "HOME": tmp},
                                    capture_output=True, timeout=20)
            self.assertNotEqual(result.returncode, 0)
            current = validate.read_json(state)
            validate.validate_state(current, validate.load_manifest())
            self.assertEqual(current["code"], "startup")
            self.assertIn("重复", current["message"])
            self.assertEqual(validate.read_json(data), records)

    def test_reject_existing_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            path.write_text("保留")
            result = subprocess.run(command("controls", "classic", path),
                                    env={"PATH": os.environ["PATH"], "HOME": tmp},
                                    capture_output=True, timeout=20)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(path.read_text(), "保留")

    def test_native_controls(self):
        if not all(shutil.which(cmd) for cmd in ("xvfb-run", "xauth", "Xvfb", "dbus-run-session")):
            self.skipTest("缺少隔离显示或会话总线")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            bus = home / "session.conf"
            bus.write_text("""<busconfig>
  <type>session</type><listen>unix:tmpdir=/tmp</listen><auth>EXTERNAL</auth>
  <policy context="default"><allow send_destination="*"/><allow receive_sender="*"/>
  <allow own="*"/></policy>
</busconfig>""")
            env = dict(PATH=os.environ["PATH"], LANG="C.UTF-8", HOME=tmp, TMPDIR=tmp, XDG_RUNTIME_DIR=tmp,
                       XDG_CONFIG_HOME=str(home / "config"), XDG_DATA_HOME=str(home / "data"),
                       XDG_CACHE_HOME=str(home / "cache"), XDG_STATE_HOME=str(home / "state"),
                       GDK_BACKEND="x11", GSETTINGS_BACKEND="memory", NO_AT_BRIDGE="1",
                       DBUS_SYSTEM_BUS_ADDRESS="disabled:", GIO_USE_VFS="local")
            help_text = subprocess.run(["xvfb-run", "--help"], env=env, text=True, capture_output=True)
            auto = ["-d", "-w", "0.1"] if "--auto-display" in help_text.stdout + help_text.stderr else ["-a"]
            result = subprocess.run(["xvfb-run", *auto, "-s", "-screen 0 1280x1024x24 -noreset",
                                     "dbus-run-session", "--config-file", bus, "--", sys.executable,
                                     __file__, "--isolated"], env=env, text=True, timeout=90, capture_output=True)
            if result.returncode == 77:
                self.skipTest("需要 GTK 3 类型库和 PyCairo")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


def exercise():
    home = Path.home()
    if (os.getenv("GSETTINGS_BACKEND") != "memory" or os.getenv("TMPDIR") != str(home)
            or not (home / "session.conf").is_file()):
        raise RuntimeError("请从测试入口启动")
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from tools.visual import x11
    except (ValueError, ImportError):
        return 77
    spec = validate.load_manifest()
    connection = x11.connect()
    for page, layout in (("transfers", "classic"), ("files", "modern")):
        state = home / (page + ".json")
        with subprocess.Popen(command(page, layout, state)) as process:
            try:
                window = x11.Window(connection, process, 1)

                def read():
                    if not state.exists():
                        return
                    snap = validate.read_json(state)
                    validate.validate_state(snap, spec)
                    if snap["status"] == "error":
                        raise RuntimeError(snap["message"])
                    if snap["pid"] != process.pid:
                        raise RuntimeError("进程标识发生变化")
                    if snap["active"]:
                        if window.property(snap["window"]["xid"], b"_NET_WM_PID") != [process.pid]:
                            raise RuntimeError("顶层窗口不属于当前进程")
                        return snap

                def wait(check):
                    def reached():
                        current = read()
                        return current if current and check(current) else None
                    try:
                        return window.wait(reached, timeout=5)
                    except RuntimeError:
                        print(state.read_text() if state.exists() else "缺少状态文件")
                        raise

                def point(key):
                    snap = wait(lambda s: key in s["objects"])
                    pos = snap["objects"][key]["hit"]
                    attrs = window.attributes(window.xid)
                    return attrs.x + int(pos[0]), attrs.y + int(pos[1])

                def keypress(keysym):
                    code = window.x.XKeysymToKeycode(window.display, keysym)
                    for down in (True, False):
                        window.input.XTestFakeKeyEvent(window.display, code, down, 0)
                    window.x.XSync(window.display, False)

                def drag(key, dx, dy):
                    x, y = point(key)
                    window.move(x, y)
                    window.button(True)
                    for i in range(1, 11):
                        time.sleep(.025)
                        window.move(x + dx * i // 10, y + dy * i // 10)
                    window.button(False)

                if page == "transfers":
                    start = wait(lambda s: "columnGrip" in s["objects"] and "splitter" in s["objects"])
                    for key in ("sidebar", "toolbar", "statusbar"):
                        for field in ("containerBorder", "padding", "margin"):
                            if field not in start["objects"][key]:
                                raise RuntimeError(f"{key} 缺少 {field}")
                    width = start["objects"]["sortName"]["rect"][2]
                    drag("columnGrip", 80, 0)
                    wait(lambda s: s["objects"]["sortName"]["rect"][2] > width)
                    y = point("splitter")[1]
                    drag("splitter", 0, -60)
                    wait(lambda s: s["objects"]["splitter"]["hit"][1] < y)
                    window.click(*point("category.work"))
                    wait(lambda s: s["values"]["filterCategory"] == "work" and "row.t01" not in s["objects"])
                    window.click(*point("overflow"))
                    wait(lambda s: "menu" in s["objects"] and s["window"]["xid"] != window.xid)
                    keypress(0xff1b)
                    wait(lambda s: "menu" not in s["objects"] and "toolbar" in s["objects"])
                else:
                    wait(lambda s: "partial" in s["objects"].get("tree", {}).get("states", ()))
                    window.click(*point("tree"))
                    wait(lambda s: "selected" in s["objects"].get("tree", {}).get("states", ()))
                    window.click(*point("fileCheck.notes"))
                    wait(lambda s: "partial" in s["objects"].get("tree", {}).get("states", ()))
                    window.click(*point("grid"))
                    wait(lambda s: s["values"]["view"] == "grid" and "notes" not in s["values"]["checked"])
                    window.click(*point("fileList"))
                    wait(lambda s: s["values"]["view"] == "list")
                    window.click(*point("file.notes"))
                    keypress(0xffbf)  # F2
                    wait(lambda s: s["focus"] == "rename")
                    for char in "readme":
                        keypress(ord(char))
                    keypress(0xff0d)
                    wait(lambda s: s["values"]["files"]["notes"][0] == "readme")
                    # 重命名输入很快时，立即按下同一行会被 GTK 识别为打开文档的双击。
                    from gi.repository import Gtk
                    time.sleep(Gtk.Settings.get_default().props.gtk_double_click_time / 1000 + .05)
                    x, y = point("file.notes")
                    tx, ty = point("file.photos")
                    drag("file.notes", tx - x, ty - y)
                    wait(lambda s: s["page"] == "files" and s["values"]["files"]["notes"][1] == "photos")
                    window.resize(*validate.read_json(DATA)["window"]["small"])
                    wait(lambda s: "drawerButton" in s["objects"] and "sidebar" not in s["objects"])
                    window.click(*point("drawerButton"))
                    wait(lambda s: "drawer" in s["objects"] and "sidebar" in s["objects"])
            finally:
                process.terminate()
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--isolated"]:
        sys.exit(exercise())
    unittest.main()
