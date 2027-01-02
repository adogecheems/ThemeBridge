# SPDX-License-Identifier: GPL-3.0-or-later
"""启动契约和内部控件回归。独立的场景回放另用外部 XTest 输入。"""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "tools/visual/workspace"
FRONTEND = WORKSPACE / "gtk4"
SOURCE = WORKSPACE / "spec/data.json"


class Gtk4WorkspaceTests(unittest.TestCase):
    def invoke(self, data, state, *extra):
        return subprocess.run([FRONTEND / "run", "--framework", "gtk4", "--layout", "modern",
                               "--page", "editor", "--state", state, "--data", data, *extra],
                              env=dict(PATH=os.environ["PATH"], HOME=str(data.parent), LANG="C.UTF-8"),
                              capture_output=True, text=True, timeout=15)

    def test_rejects_invalid_data_before_opening_display(self):
        with tempfile.TemporaryDirectory() as home:
            data = Path(home) / "input.json"
            state = Path(home) / "state.json"
            data.write_text('{"version":2}')
            result = self.invoke(data, state)
            self.assertNotEqual(result.returncode, 0)
            failure = json.loads(state.read_text())
            self.assertEqual((failure["status"], failure["seq"], failure["code"]), ("error", 1, "startup"))
            self.assertIn(failure["message"], result.stderr)

    def test_requires_fresh_state_and_known_options(self):
        with tempfile.TemporaryDirectory() as home:
            data = Path(home) / "input.json"
            state = Path(home) / "state.json"
            shutil.copyfile(SOURCE, data)
            self.assertEqual(self.invoke(data, state, "--scenario", "handoff").returncode, 2)
            self.assertFalse(state.exists())
            state.symlink_to(data)
            self.assertEqual(self.invoke(data, state).returncode, 2)
            self.assertTrue(state.is_symlink())
            self.assertEqual(data.read_bytes(), SOURCE.read_bytes())

    def check_frontend(self, framework):
        path = os.pathsep.join((str(ROOT / "build/bin"), os.environ["PATH"]))
        for cmd in ("xvfb-run", "Xvfb", "xauth", "dbus-run-session"):
            if not shutil.which(cmd, path=path):
                self.skipTest(f"没有 {cmd}，未启动图形测试")
        with tempfile.TemporaryDirectory() as home:
            env = dict(PATH=path, HOME=home, LANG="C.UTF-8", XDG_RUNTIME_DIR=home, TMPDIR=home,
                       GSETTINGS_BACKEND="memory", GDK_BACKEND="x11", GSK_RENDERER="cairo",
                       GDK_DISABLE="gl,vulkan", GTK_A11Y="none", ADW_DISABLE_PORTAL="1",
                       DBUS_SYSTEM_BUS_ADDRESS="disabled:", GIO_USE_VFS="local", GTK_USE_PORTAL="0", TB_TEST_HOME=home)
            bus = Path(home) / "session.conf"
            bus.write_text("""<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen>
                <auth>EXTERNAL</auth><policy context="default"><allow send_destination="*"/>
                <allow receive_sender="*"/><allow own="*"/></policy></busconfig>""")
            cmd = ["xvfb-run", "-a", "-s", "-screen 0 1280x1024x24 -dpi 96",
                   "dbus-run-session", "--config-file", bus, "--", sys.executable, __file__, framework]
            result = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("Traceback (most recent call last)", result.stderr)
            self.assertNotIn("CRITICAL", result.stderr)

    def test_gtk4(self):
        self.check_frontend("gtk4")

    def test_libadwaita(self):
        self.check_frontend("libadwaita")


def check_widgets(framework):
    """在新的 GI 进程内验证页面生命周期、弹窗、数据和只读观测。"""
    sys.path[:0] = [str(ROOT), str(FRONTEND)]
    if os.environ.get("TB_TEST_HOME") != str(Path.home()):
        raise RuntimeError("需要独立测试目录")
    from tools.visual import x11
    x, display, _ = x11.connect()
    x.XCloseDisplay(display)
    from tools.visual.workspace.spec import validate
    from unittest.mock import patch
    from tools.visual.workspace.replay.display import hit_point
    import observe
    from ui import GLib, Gtk
    from files import populate_sample
    from workspace import Workspace

    test = unittest.TestCase()
    adw = None
    if framework == "libadwaita":
        import gi
        gi.require_version("Adw", "1")
        from gi.repository import Adw
        Adw.init()
        adw = Adw
    manifest = validate.load_manifest()
    home = Path.home()
    with test.assertRaises(ValueError):
        populate_sample(home, [{"name": "../invalid", "parent": "home"}])
    with test.assertRaises(ValueError):
        populate_sample(home, [{"name": "loop", "parent": "loop", "id": "loop", "kind": "folder"}])

    def read(page, *objects, navigation=(), width=None):
        limit = time.monotonic() + 8
        state = {}
        while time.monotonic() < limit:
            context = GLib.MainContext.default()
            until = time.monotonic() + .04
            while context.pending() and time.monotonic() < until:
                context.iteration(False)
            if options.state.exists():
                state = validate.read_json(options.state)
                # 首选项切换时可能先分配按钮，下一帧才分配子图像和文字。
                ready = all({"icon", "text", "baseline"} <= state["objects"].get(key, {}).keys()
                            for key in navigation)
                if (state["page"] == page and set(objects).issubset(state["objects"]) and ready
                        and (width is None or state["window"]["width"] == width)):
                    validate.validate_state(state, manifest)
                    test.assertGreater(state["window"]["xid"], 0)
                    test.assertEqual(state["window"]["pid"], os.getpid())
                    test.assertEqual(bool(state["load"]["adwVersion"]), adw is not None)
                    test.assertFalse(state["load"]["marker"])
                    return state
            time.sleep(.005)
        fields = {k: state.get("objects", {}).get(k) for k in navigation}
        test.fail(f"未观察到 {page} {objects}，实际 {state.get('page')} {list(state.get('objects', {}))}，导航 {fields}")

    for layout in ("modern", "classic"):
        directory = home / layout
        directory.mkdir()
        options = SimpleNamespace(page="transfers", layout=layout, state=home / (layout + ".json"),
                                  framework=framework)
        data = validate.read_json(SOURCE)
        app = Workspace(options, data, adw, directory)
        app.start()
        first = read("transfers", "row.t01", "progress.t01", "category.all", "columnGrip",
                     "header" if layout == "modern" else "splitter")
        test.assertIn("hit", first["objects"]["columnGrip"])
        if layout == "modern":
            write = observe.write_state
            rows = []

            def record(path, state):
                row = state["objects"].get("row.t01")
                if row:
                    rows.append((state["window"]["width"], row["rect"], hit_point(row, state["window"])))
                write(path, state)

            with patch.object(observe, "write_state", record):
                for size, target in (("small", "drawerButton"), ("wide", "sidebar")):
                    width, height = data["window"][size]
                    app.window.set_default_size(width, height)
                    after = read("transfers", "row.t01", target)
                    row = after["objects"]["row.t01"]
                    test.assertEqual(next(r for r in rows if r[0] == width),
                                     (width, row["rect"], hit_point(row, after["window"])))
                    # libadwaita 的客户区可能带有外框，按实际侧栏的占位核对。
                    start = first["objects"]["row.t01"]["rect"][0]
                    if size == "small":
                        test.assertNotIn("sidebar", after["objects"])
                        test.assertLess(row["rect"][0], start)
                    else:
                        test.assertEqual(row["rect"][0], start)
        transfers = app.transfers
        transfers.search.set_text("SYNC")
        transfers.selection.select_item(0, True)
        transfers.selection.select_item(1, False)
        ids = [row["id"] for row in data["transfers"] if "sync" in row["name"].lower()][:2]
        test.assertEqual(transfers.values()["selected"], ids)
        transfers.search.set_text("zzz")
        test.assertEqual(transfers.sorted.get_n_items(), 0)
        test.assertEqual(transfers.values()["selected"], ids)
        test.assertFalse(transfers.pause.get_sensitive())
        transfers.search.set_text("旅行")
        transfers.change_status("paused")
        index = {r["id"]: r for r in data["transfers"]}
        test.assertEqual([index[key]["status"] for key in ids], ["paused", "running"])
        transfers.move()
        test.assertEqual([index[key]["category"] for key in ids], ["work", "personal"])
        transfers.restore()
        transfers.change_status("running")
        transfers.search.set_text("")
        test.assertEqual([r.data["id"] for i, r in enumerate(transfers.sorted)
                          if transfers.selection.is_selected(i)], ids)
        transfers.search.set_text("SYNC")
        app.show("preferences")
        navigation = ("nav.general", "stacked.network")
        settings = read("preferences", *navigation, "footer", "notify", navigation=navigation)
        for key in navigation:
            nav = settings["objects"][key]
            test.assertIn("icon", nav)
            top, height = nav["text"][1::2]
            test.assertLess(top, nav["baseline"])
            test.assertLessEqual(nav["baseline"], top + height)
        test.assertEqual("settingsDialog" in settings["objects"], layout == "classic")
        if layout == "modern":
            # 导航侧栏在首选项中始终隐藏，切换断点仍需发布新的控件坐标。
            for size in ("small", "wide"):
                width, height = data["window"][size]
                app.window.set_default_size(width, height)
                changed = read("preferences", "notify", "footer", width=width)
                test.assertNotIn("sidebar", changed["objects"])
                test.assertTrue(changed["values"]["notify"])
        if layout == "classic":
            frame = settings["window"]
            test.assertEqual(settings["objects"]["settingsDialog"]["rect"], [0, 0, frame["width"], frame["height"]])
        app.prefs.volume.set_value(35)
        app.prefs.connections.set_value(7)
        app.prefs.protocol.set_selected(1)
        app.prefs.manual.set_active(True)
        app.prefs.path.set_text("")
        app.prefs.commit()
        read("preferences", "invalid")
        app.prefs.dismiss()
        test.assertTrue(app.prefs.auto.get_active())
        for field in ("volume", "connections", "protocol", "path"):
            test.assertEqual(app.prefs.values()[field], data["preferences"][field])
        back = read("transfers", "preferences")
        test.assertEqual(back["values"]["selected"], ids)
        test.assertGreater(back["seq"], first["seq"])
        app.show("files")
        files = app.pages["files"]
        listing = read("files", "tree", "file.photos")
        test.assertIn("partial", listing["objects"]["tree"]["states"])
        files.open("photos")
        read("files", "file.lake")
        files.activate("lake")
        read("editor", "preview")
        editor = app.pages["editor"]
        editor.select("text")
        read("editor", "body")
        editor.find.set_text("Sync")
        editor.replacement.set_text("draft")
        editor.replace()
        test.assertTrue(editor.values()["text"].startswith("draft"))
        app.show("devices")
        read("devices", "device.phone", "battery", "card")
        app.show("editor")
        test.assertTrue(read("editor", "body")["values"]["dirty"])
        editor.prompt()
        read("editor", "unsaved", "discard")
        app.dialog_widgets["discard"].emit("clicked")
        read("files", "file.lake")
        test.assertFalse(editor.values()["dirty"])
        app.show("controls")
        controls = app.pages["controls"]
        current = read("controls", "action", "disabled", "readonly", "calendar")
        test.assertIn("disabled", current["objects"]["disabled"]["states"])
        test.assertIn("readonly", current["objects"]["readonly"]["states"])
        # 原生弹出层在自己的窗口中，不能用主区域或上一级浮层裁剪。
        popups = [("menuPopup", controls.menu), ("submenu", controls.submenu)]
        for key, popup in popups:
            popup.popup()
            layer = read("controls", key)
            test.assertNotEqual(layer["window"]["xid"], current["window"]["xid"])
            test.assertNotIn("clip", layer["objects"][key])
        for _, popup in reversed(popups):
            popup.popdown()
        read("controls", "menuButton")
        for kind in ("color", "font"):
            old = controls.values()[kind]
            controls.choose(kind)
            read("controls", kind + "Dialog")
            app.dialog.response(Gtk.ResponseType.CANCEL)
            test.assertEqual(read("controls", "calendar")["values"][kind], old)
        if app.settings_window:
            app.settings_window.destroy()
        app.window.destroy()
    test.assertEqual("libadwaita-1.so" in Path("/proc/self/maps").read_text(), adw is not None)


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] in ("gtk4", "libadwaita"):
        check_widgets(sys.argv[1])
    else:
        unittest.main()
