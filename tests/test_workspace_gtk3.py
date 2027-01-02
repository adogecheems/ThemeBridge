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
        self.run_isolated("controls")

    def test_directory_refresh(self):
        self.run_isolated("refresh")

    def test_resize_publishes_only_reallocated_rows(self):
        self.run_isolated("resize")

    def test_resize_with_hidden_sidebar_publishes_both_sizes(self):
        self.run_isolated("resize-preferences")

    def test_transfer_filter_restores_native_selection(self):
        self.run_isolated("selection")

    def test_tree_renderer_backdrop(self):
        self.run_isolated("renderers")

    def run_isolated(self, scenario):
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
                                     __file__, "--isolated", scenario], env=env, text=True, timeout=90,
                                    capture_output=True)
            if result.returncode == 77:
                self.skipTest("需要 GTK 3 类型库和 PyCairo")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


def renderer_states():
    from types import SimpleNamespace

    sys.path.insert(0, str(FRONTEND.parent))
    import observe
    from ui import Gtk

    # 只验证状态读取。真实窗口失活与回焦由带窗口管理器的独立实窗回放验证。
    tree = Gtk.TreeView()
    cells = [Gtk.CellRendererText(), Gtk.CellRendererProgress(), Gtk.CellRendererToggle()]
    for cell in cells:
        tree.append_column(Gtk.TreeViewColumn("状态", cell))
    selected = ["selected", "focused", "hover"]
    for active in (True, False, True):
        if active:
            tree.unset_state_flags(Gtk.StateFlags.BACKDROP)
        else:
            tree.set_state_flags(Gtk.StateFlags.BACKDROP, False)
        for states in ([], selected):
            for group in (cells, [cells[1]], [cells[2]]):
                if observe.cell_backdrop(tree, group, states) != (not active):
                    raise RuntimeError("读出的渲染器状态与实际设置不符")
        plain = SimpleNamespace(get_state=lambda widget, flags: Gtk.StateFlags.NORMAL)
        if observe.cell_backdrop(tree, [], []) or observe.cell_backdrop(tree, [*cells, plain], selected):
            raise RuntimeError("没有渲染器或标记不一致时错误报告整行失活")
    tree.destroy()
    return 0


def directory_refresh(home):
    from types import SimpleNamespace
    from unittest.mock import patch

    sys.path.insert(0, str(FRONTEND.parent))
    import observe
    from ui import GLib, Gtk
    from workspace import Workspace

    folder = home / "sample"
    folder.mkdir()
    options = SimpleNamespace(page="files", layout="modern", state=home / "refresh.json")
    app = Workspace(options, validate.read_json(DATA), folder)
    update = observe.update
    painted = []
    samples = 0

    def slow_sample(workspace):
        nonlocal samples
        if not samples:
            clock = workspace.window.get_frame_clock()
            clock.connect_after("after-paint", lambda *_: painted.append(workspace.seq))
            workspace.window.queue_draw()
        samples += 1
        update(workspace)
        # 每轮耗时超过补采周期，仍须能执行已请求的下一帧绘制。
        time.sleep(.060)
        if painted or samples == 5:
            workspace.loop.quit()
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    # 仅让定时回调变慢，主窗绘制后的即时快照保持原样。
    with patch.object(observe, "update", slow_sample):
        app.start()
    try:
        app.loop.run()
        if not painted:
            raise RuntimeError("定时采样阻塞了 GTK 绘制")
        page = app.pages["files"]
        root = Gtk.TreePath.new_from_string("0")
        row = Gtk.TreeRowReference.new(page.model, root)
        page.tree.set_state_flags(Gtk.StateFlags.BACKDROP, False)
        inactive = {}
        page.collect(app.window, inactive)
        page.tree.unset_state_flags(Gtk.StateFlags.BACKDROP)
        if set(inactive["tree"]["states"]) != {"partial", "inactive"}:
            raise RuntimeError("失活与目录半选没有同时保留")
        active = {}
        page.collect(app.window, active)
        if active["tree"]["states"] != ["partial"]:
            raise RuntimeError("回到活动状态后目录勾选或失活标记错误")
        page.tree.collapse_row(root)
        page.widgets["fileCheck.notes"].set_active(False)
        if not row.valid() or page.tree.row_expanded(root) or tuple(page.model[root])[2:] != (False, False):
            raise RuntimeError("取消文件勾选后目录行丢失、重新展开或根节点状态错误")
        page.toggle_tree(None, "0")
        if not row.valid() or tuple(page.model[root])[2:] != (True, False):
            raise RuntimeError("全选没有原位更新根节点")
        page.tree.expand_row(root, False)
        photos = Gtk.TreePath.new_from_string("0:0")
        selection = page.tree.get_selection()
        page.tree.grab_focus()
        selection.select_path(photos)
        page.open("photos")
        if not selection.path_is_selected(photos) or not page.tree.has_focus():
            raise RuntimeError("从目录树进入时失去键盘焦点或选区")
        page.home.grab_focus()
        page.open("home")
        if selection.path_is_selected(photos) or not page.home.has_focus():
            raise RuntimeError("面包屑返回后遗留上次目录行高亮或焦点错误")
        page.files["private"]["parent"] = "photos"
        page.update_checks()
        if page.model["0:0:0"][0] != "private":
            raise RuntimeError("目录移动后没有重建层级")
    finally:
        app.window.destroy()
    return 0


def resize_states(home, page):
    from types import SimpleNamespace
    from unittest.mock import patch

    sys.path.insert(0, str(FRONTEND.parent))
    import observe
    from ui import GLib
    from workspace import Workspace

    data = validate.read_json(DATA)
    options = SimpleNamespace(page=page, layout="modern", state=home / "resize.json")
    folder = home / "sample"
    folder.mkdir()
    app = Workspace(options, data, folder)
    snapshots = []

    def collect(path, state):
        row = state["objects"].get("notify" if page == "preferences" else "row.t01")
        if row:
            snapshots.append((state["window"]["width"], row["rect"], row.get("hit")))

    with patch.object(observe, "write_state", collect):
        app.start()
        for size in ("wide", "small", "wide"):
            width, height = data["window"][size]
            snapshots.clear()
            app.window.resize(width, height)
            loop = GLib.MainLoop()
            GLib.timeout_add(480, loop.quit)
            loop.run()
            rows = [item for item in snapshots if item[0] == width]
            if not rows or (page == "transfers" and
                            (rows[0] != rows[-1] or (rows[0][1][0] == 0) != (size == "small"))):
                raise AssertionError((page, size, rows, app.resize_frame,
                                      app.window.get_frame_clock().get_frame_counter()))
        app.window.destroy()
    return 0


def exercise(scenario):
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
    if scenario == "renderers":
        return renderer_states()
    if scenario == "selection":
        from types import SimpleNamespace
        sys.path.insert(0, str(FRONTEND.parent))
        from transfers import Transfers
        from ui import Gtk

        for modern in (True, False):
            app = SimpleNamespace(data=validate.read_json(DATA), modern=modern, update_status=lambda *_: None)
            view = Transfers(app)
            view.selection.select_path(0)
            view.selection.select_path(2)
            view.search.set_text("zzz")
            if len(view.filtered) or view.values()["selected"] != ["t01", "t03"]:
                raise AssertionError("空结果丢失业务选区")
            if view.pause.get_sensitive():
                raise AssertionError("清空可见行后仍允许暂停隐藏项目")
            view.search.set_text("旅行")
            view.change_status("paused")
            if [view.rows[k]["status"] for k in ("t01", "t03")] != ["paused", "running"]:
                raise AssertionError("暂停改变了筛选后隐藏的项目")
            view.move("work")
            if [view.rows[k]["category"] for k in ("t01", "t03")] != ["work", "personal"]:
                raise AssertionError("分类操作改变了隐藏项目")
            view.restore()
            view.search.set_text("zzz")
            view.sorted.set_sort_column_id(1, Gtk.SortType.DESCENDING)
            view.search.set_text("")
            model, paths = view.selection.get_selected_rows()
            if {model[path][0] for path in paths} != {"t01", "t03"}:
                raise AssertionError("清空筛选后没有恢复实际选区")
            view.search.set_text("旅行")
            view.selection.unselect_all()
            view.search.set_text("")
            if view.selected():
                raise AssertionError("新输入未替换隐藏选区")
            view.root.destroy()
        return 0
    if scenario == "refresh":
        return directory_refresh(home)
    if scenario in ("resize", "resize-preferences"):
        return resize_states(home, "preferences" if scenario == "resize-preferences" else "transfers")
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
    if sys.argv[1:2] == ["--isolated"]:
        sys.exit(exercise(sys.argv[2]))
    unittest.main()
