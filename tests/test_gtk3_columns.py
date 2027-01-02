# SPDX-License-Identifier: GPL-3.0-or-later
"""独立 GTK 3 树表的初次测量、换页、拖动和真实横向滚动。"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from themebridge.engines import GTK3_MODULE
from tools.visual.workspace.replay.session import private_desktop

BUNDLE = ROOT / "build/bundle"


def probe():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk, Pango
    from tools.visual.x11 import connect
    from tools.visual.workspace.replay.display import prepare_display

    prepare_display()
    x11, display, xt = connect()

    def settle(ms=150):
        loop = GLib.MainLoop()
        GLib.timeout_add(ms, loop.quit)
        loop.run()

    root = Gtk.Window(default_width=900, default_height=340, decorated=False)
    store = Gtk.ListStore(str, int, str)
    for i in range(70):
        store.append([f"条目 {i}", i * 13 % 101, "通过"])
    table = Gtk.TreeView(model=store)
    for i, title in enumerate(("字段", "占比", "进展")):
        cell = Gtk.CellRendererProgress() if i == 1 else Gtk.CellRendererText()
        if i == 0:
            cell.props.ellipsize = Pango.EllipsizeMode.END
        column = Gtk.TreeViewColumn(title, cell, **{"value" if i == 1 else "text": i})
        column.set_expand(i < 2)
        column.set_resizable(True)
        column.set_sort_column_id(i)
        table.append_column(column)
    first, middle, last = table.get_columns()
    view = Gtk.ScrolledWindow()
    view.add(table)
    scroll = view.get_hadjustment()
    stack = Gtk.Stack(hhomogeneous=False, vhomogeneous=False)
    stack.add_named(view, "table")
    stack.add_named(Gtk.Label(label="其他页面"), "other")
    root.add(stack)
    allocations = []
    table.connect_after("size-allocate", lambda w, a: allocations.append(a.width))

    def geometry():
        return scroll.get_page_size(), scroll.get_upper(), [c.get_width() for c in table.get_columns()]

    def remap():
        stack.set_visible_child_name("other")
        settle(80)
        stack.set_visible_child_name("table")
        settle()

    # 表头尚未参与首轮测量就分配可用空间，随后恢复。旧模块会保留两次展开的宽度。
    stack.show_all()
    root.present()
    table.get_preferred_width()
    table.set_headers_visible(False)
    root.check_resize()
    table.set_headers_visible(True)
    settle(350)
    if os.environ.get("GTK3_MODULES"):
        assert os.environ["GTK3_MODULES"] in Path("/proc/self/maps").read_text()
    before = geometry()
    remap()
    after = geometry()
    print("初次显示和换页", before, after, flush=True)
    if os.environ["GTK_THEME"] == "Adwaita":
        root.destroy()
        x11.XCloseDisplay(display)
        return
    page, upper, widths = after
    assert page == upper == sum(widths) == table.get_allocated_width()
    first.queue_resize()
    middle.queue_resize()
    settle()
    assert before == after == geometry()
    assert all(c.get_fixed_width() == -1 for c in table.get_columns())
    for width in (710, 970, 900):
        root.resize(width, 340)
        settle()
        remap()
        assert scroll.get_upper() == scroll.get_page_size() == width
    assert geometry() == after

    # 在真实表头分隔线上拖动，随后让另一列受应用的最小宽度约束。
    button = first.get_button()
    x, y = button.translate_coordinates(root, button.get_allocated_width() - 1, button.get_allocated_height() // 2)
    _, left, top = root.get_window().get_origin()
    for delta in (0, 15, 38, 63):
        xt.XTestFakeMotionEvent(display, 0, left + x + delta, top + y, 0)
        if not delta:
            xt.XTestFakeButtonEvent(display, 1, True, 0)
        x11.XSync(display, False)
        settle(55)
    xt.XTestFakeButtonEvent(display, 1, False, 0)
    x11.XSync(display, False)
    settle()
    fixed = first.get_fixed_width()
    print("拖列", fixed, geometry(), flush=True)
    assert fixed > widths[0]
    store[0][2] = "非常长的文本" * 30
    settle()
    remap()
    assert scroll.get_upper() > page and first.get_fixed_width() == fixed
    store[0][2] = "通过"
    middle.set_min_width(int(page))
    last.queue_resize()
    settle()
    remap()
    assert first.get_fixed_width() == fixed and first.get_width() == fixed
    assert middle.get_min_width() == page and middle.get_width() >= page
    assert table.get_preferred_width().natural_width > page
    assert scroll.get_upper() > page
    scroll.set_value(90)
    settle()
    assert scroll.get_value() == 90
    allocations.clear()
    root.resize(int(page) - 50, 340)
    settle(320)
    assert scroll.get_page_size() == page - 50 and scroll.get_value() == 90
    assert allocations and len(allocations) < 5
    assert first.get_fixed_width() == fixed and middle.get_width() >= page
    print("真实溢出", geometry(), scroll.get_value(), len(allocations), flush=True)
    root.destroy()
    x11.XCloseDisplay(display)


@unittest.skipUnless((BUNDLE / GTK3_MODULE).is_file(), "需要先构建 GTK 3 模块")
@unittest.skipUnless(shutil.which("xvfb-run") and shutil.which("Xvfb"), "需要独立 Xvfb")
class Gtk3ColumnTests(unittest.TestCase):
    def run_host(self, theme, module=True):
        with private_desktop() as (env, prefix):
            env.update(GTK_THEME=theme, XDG_DATA_DIRS=f"{BUNDLE}:/usr/share")
            if module:
                env["GTK3_MODULES"] = str(BUNDLE / GTK3_MODULE)
            result = subprocess.run([*prefix, sys.executable, "-B", __file__, "--probe"], env=env, cwd=ROOT,
                                    capture_output=True, text=True, timeout=35)
            print(theme, module, result.stdout.strip())
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("CRITICAL", result.stderr)
            return result.stdout

    def test_unmanaged_columns_follow_gtk(self):
        self.assertEqual(self.run_host("Adwaita", False), self.run_host("Adwaita"))

    def test_native_measurement_and_scroll(self):
        self.run_host("ThemeBridge-soft-blue")


if __name__ == "__main__" and sys.argv[1:] == ["--probe"]:
    probe()
