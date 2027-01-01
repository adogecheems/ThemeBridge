# SPDX-License-Identifier: GPL-3.0-or-later
"""在独立的 GtkColumnView 上检查真实分隔拖动，不依赖综合样例。"""
import ctypes as c
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engines/themebridge-gtk/navigation"


def probe(scale):
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("GdkX11", "4.0")
    from gi.repository import GdkX11, GLib, Gtk
    import gtk_columns
    from tools.visual.x11 import connect
    from tools.visual.workspace.replay.display import prepare_display

    # connect() 验证显示必须属于本用户的 Xvfb，之后才允许发送指针。
    prepare_display()
    x11, display, xt = connect()
    Gtk.init()
    sort = Gtk.CustomSorter.new(lambda a, b: (a.get_string() > b.get_string()) - (a.get_string() < b.get_string()))

    def settle(ms=90):
        loop = GLib.MainLoop()
        GLib.timeout_add(ms, loop.quit)
        loop.run()

    def button(down):
        xt.XTestFakeButtonEvent(display, 1, down, 0)
        x11.XSync(display, False)
        settle()

    records = []
    for rtl in (False, True):
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL if rtl else Gtk.TextDirection.LTR)
        names = Gtk.StringList.new(["蓝色", "橙色"])
        selection = Gtk.NoSelection.new(names)
        table = Gtk.ColumnView(model=selection)
        for title, width, expandable, resizable in (("名称", 411, False, True), ("分类", -1, True, True),
                                                     ("可用", 60, False, False)):
            factory = Gtk.SignalListItemFactory()
            factory.connect("setup", lambda f, item: item.set_child(Gtk.Label()))
            factory.connect("bind", lambda f, item: item.get_child().set_text(item.get_item().get_string()))
            field = Gtk.ColumnViewColumn(title=title, factory=factory, resizable=resizable, expand=expandable)
            field.set_fixed_width(width)
            field.set_sorter(sort)
            table.append_column(field)
        field = table.get_columns().get_item(0)
        end = table.get_columns().get_item(2)
        # 分栏、滚动区与展开列构成有嵌套变换的标准表格。尺寸仅用于构造浮点往返反例。
        split = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        split.set_start_child(Gtk.Label(label="工作区"))
        split.set_end_child(Gtk.ScrolledWindow(child=table))
        split.set_position(157)
        root = Gtk.Window(decorated=False, default_width=1120, default_height=740, child=split)
        root.present()
        settle(420)
        surface = root.get_surface()
        x11.XMoveWindow(display, c.c_ulong(surface.get_xid()), 0, 0)
        x11.XSync(display, False)
        settle()
        assert surface.get_scale_factor() == scale
        header = table.get_first_child()
        first = header.get_first_child()
        assert header.get_css_name() == "header"

        def drag(delta, *, title=first, finish=True, middle=False):
            valid, box = title.compute_bounds(root)
            assert valid
            x = box.get_x() + (2.5 if rtl else box.get_width() - .5)
            if middle:
                x = box.get_x() + box.get_width() / 2
            y = box.get_y() + box.get_height() / 2
            dx, dy = root.get_surface_transform()

            def move(offset):
                xt.XTestFakeMotionEvent(display, 0, int((x + dx + offset) * scale), int((y + dy) * scale), 0)
                x11.XSync(display, False)
                settle(50)

            move(0)
            button(True)
            for step in range(1, 9):
                move((-1 if rtl else 1) * delta * step / 8)
            if finish:
                button(False)

        def width():
            return round(first.compute_bounds(header)[1].get_width())

        # 同一显示、数据和窗口先留原生结果，回到原尺寸再启用引擎。
        before = width()
        drag(-52)
        baseline = width()
        field.set_fixed_width(before)
        settle()
        assert gtk_columns.install()
        drag(-52)
        reduced = width()
        assert reduced == before - 52, (rtl, scale, baseline, reduced, before)
        drag(52)
        assert width() == before
        drag(0, middle=True)
        assert table.get_sorter().get_primary_sort_column() == field
        assert width() == before
        drag(-84, finish=False)
        assert width() == before - 84, (rtl, scale, before, width(), field.get_fixed_width(), 'cancel')
        for controller in header.observe_controllers():
            if isinstance(controller, Gtk.GestureDrag):
                controller.reset()
        button(False)
        assert width() == before
        drag(-84, finish=False)
        gtk_columns.uninstall()
        button(False)
        assert width() == before, (rtl, scale, before, width(), 'unload')
        assert gtk_columns.install()
        field.set_resizable(False)
        drag(-52)
        assert width() == before
        field.set_resizable(True)
        drag(-460)
        minimum = first.measure(Gtk.Orientation.HORIZONTAL, -1).minimum
        assert width() >= minimum > 0
        assert field.get_fixed_width() >= 0
        drag(-17, title=header.get_last_child())
        assert end.get_fixed_width() == 60
        gtk_columns.uninstall()
        records.append(dict(rtl=rtl, scale=scale, original=before, native=baseline, resized=reduced,
                            undo=before, minimum=minimum, limited=width(), sorted=True, cancelled=True))
        root.destroy()
    x11.XCloseDisplay(display)
    print(json.dumps(records, ensure_ascii=False))


class ColumnGripTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("xvfb-run") and shutil.which("Xvfb"), "需要隔离的 Xvfb")
    def test_resize_and_sort_in_both_directions(self):
        from tools.visual.workspace.replay.session import private_desktop

        for scale in (1, 2):
            with self.subTest(scale=scale), private_desktop() as (env, prefix):
                env.update(PYTHONPATH=os.pathsep.join((str(ROOT), str(ENGINE))), GDK_SCALE=str(scale))
                run = subprocess.run([*prefix, sys.executable, "-B", __file__, "--probe", str(scale)],
                                     cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertNotIn("Traceback", run.stderr)
                rows = json.loads(run.stdout)
                self.assertEqual([(row["rtl"], row["scale"]) for row in rows], [(False, scale), (True, scale)])
                print(run.stdout.strip())


if __name__ == "__main__" and sys.argv[1:2] == ["--probe"]:
    probe(int(sys.argv[2]))
