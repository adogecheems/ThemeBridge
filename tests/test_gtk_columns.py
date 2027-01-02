# SPDX-License-Identifier: GPL-3.0-or-later
"""在独立的 GtkColumnView 上检查真实分隔拖动，不依赖综合样例。"""
import ctypes as c
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "build/bundle"


def probe(scale):
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("GdkX11", "4.0")
    from gi.repository import GdkX11, GLib, Gtk
    sys.path.insert(0, str(ROOT))
    from themebridge.engines import GTK4_MODULE
    from tools.visual.x11 import connect
    from tools.visual.workspace.replay.display import prepare_display

    # connect() 验证显示必须属于本用户的 Xvfb，之后才允许发送指针。
    prepare_display()
    x11, display, xt = connect()
    Gtk.init()
    assert sys.flags.isolated and "gtk_columns" not in sys.modules
    settings = Gtk.Settings.get_default()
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
        settings.props.gtk_theme_name = "Adwaita"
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
        root = Gtk.Window(decorated=False, default_width=1120, default_height=740, child=split)
        root.present()
        settle(420)
        assert str(BUNDLE / GTK4_MODULE) in Path("/proc/self/maps").read_text()
        # 完成窗口首轮分配后再定位分栏，确保分隔点位于可见范围。
        split.set_position(157)
        settle(200)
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
            picked = root.pick(x, y, Gtk.PickFlags.DEFAULT)
            assert picked and (picked == header or picked.is_ancestor(header)), (rtl, scale, x, y, picked)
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
        settings.props.gtk_theme_name = "ThemeBridge-soft-blue"
        settle(200)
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
        # 应用在拖动中修改列宽后，取消不能覆盖它的新请求。
        field.set_fixed_width(287)
        for controller in header.observe_controllers():
            if isinstance(controller, Gtk.GestureDrag):
                controller.reset()
        button(False)
        assert field.get_fixed_width() == 287
        field.set_fixed_width(before)
        settle()
        # 拖动期间表格发生横向滚动，取消时交给 GTK 自己处理。
        flexible = table.get_columns().get_item(1)
        flexible.set_fixed_width(1020)
        settle(150)
        scroll = table.get_hadjustment()
        edge = scroll.get_upper() - scroll.get_page_size()
        assert edge > 24
        scroll.set_value(0)
        settle()
        drag(-84, finish=False)
        scroll.set_value(24)
        settle()
        scrolled = field.get_fixed_width()
        assert scrolled != before
        for controller in header.observe_controllers():
            if isinstance(controller, Gtk.GestureDrag):
                controller.reset()
        button(False)
        assert field.get_fixed_width() == scrolled
        field.set_fixed_width(before)
        flexible.set_fixed_width(-1)
        settle(150)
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
        records.append(dict(rtl=rtl, scale=scale, original=before, native=baseline, resized=reduced,
                            undo=before, scrolled=scrolled, minimum=minimum, limited=width(), sorted=True, cancelled=True))
        root.destroy()
    x11.XCloseDisplay(display)
    print(json.dumps(records, ensure_ascii=False))


def row_probe():
    """同一列中混排短文字和自行规定高度的复合内容。"""
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, GLib, Gtk

    Gtk.init()
    Gtk.Settings.get_default().props.gtk_theme_name = "ThemeBridge-soft-blue"
    source = ROOT / "engines/themebridge-gtk/src/theme-light/gtk4"
    display = Gdk.Display.get_default()
    results = []
    for sheet in ("tinted.css", "profile.css"):
        provider = Gtk.CssProvider()
        provider.load_from_string("".join(f'@import url("{(source / name).as_uri()}");\n'
                                          for name in ("tokens.css", sheet)))
        Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
        for separators in (False, True):
            model = Gtk.StringList.new(["16", "52", "64"])
            table = Gtk.ColumnView(model=Gtk.NoSelection.new(model), show_row_separators=separators)
            items = {}

            def bind(factory, item):
                height = int(item.get_item().get_string())
                child = Gtk.Box(height_request=height)
                child.append(Gtk.Label(label="内容"))
                item.set_child(child)
                items[height] = child

            factory = Gtk.SignalListItemFactory()
            factory.connect("bind", bind)
            table.append_column(Gtk.ColumnViewColumn(title="名称", factory=factory, expand=True))
            window = Gtk.Window(child=table, default_width=360, default_height=300)
            window.present()
            loop = GLib.MainLoop()
            GLib.timeout_add(250, loop.quit)
            loop.run()
            heights = []
            for height in (16, 52, 64):
                row = items[height].get_parent().get_parent()
                assert row.get_css_name() == "row"
                heights.append(row.get_allocated_height())
            results.append([sheet, separators, heights])
            window.destroy()
        Gtk.StyleContext.remove_provider_for_display(display, provider)
    print(json.dumps(results))


class ColumnGripTests(unittest.TestCase):
    @unittest.skipUnless((BUNDLE / "themes/ThemeBridge-soft-blue").is_dir(), "需要先构建 GTK 主题")
    @unittest.skipUnless(shutil.which("xvfb-run") and shutil.which("Xvfb"), "需要隔离的 Xvfb")
    def test_compact_height_is_a_minimum_without_padding_tall_content_twice(self):
        from tools.visual.workspace.replay.session import private_desktop

        for scale in (1, 2):
            with self.subTest(scale=scale), private_desktop() as (env, prefix):
                env.update(GDK_SCALE=str(scale), XDG_DATA_DIRS=f"{BUNDLE}:/usr/share")
                run = subprocess.run([*prefix, sys.executable, "-I", "-B", __file__, "--rows"],
                                     cwd=ROOT, env=env, capture_output=True, text=True, timeout=45)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertNotIn("CRITICAL", run.stderr)
                self.assertEqual(json.loads(run.stdout), [
                    [sheet, separators, [34, 52 + int(separators), 64 + int(separators)]]
                    for sheet in ("tinted.css", "profile.css") for separators in (False, True)])

    @unittest.skipUnless((BUNDLE / "gtk4/libthemebridge-gtk4.so").is_file(), "需要先构建 GTK 4 模块")
    @unittest.skipUnless(shutil.which("xvfb-run") and shutil.which("Xvfb"), "需要隔离的 Xvfb")
    def test_resize_and_sort_in_both_directions(self):
        from themebridge.gtk_adapter import gtk4_environment
        from tools.visual.workspace.replay.session import private_desktop

        for scale in (1, 2):
            with self.subTest(scale=scale), private_desktop() as (env, prefix):
                env.update(gtk4_environment(BUNDLE, env), GDK_SCALE=str(scale), XDG_DATA_DIRS=f"{BUNDLE}:/usr/share")
                run = subprocess.run([*prefix, sys.executable, "-I", "-B", __file__, "--probe", str(scale)],
                                     cwd=ROOT, env=env, capture_output=True, text=True, timeout=90)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertNotIn("CRITICAL", run.stderr)
                self.assertNotIn("Traceback", run.stderr)
                rows = json.loads(run.stdout)
                self.assertEqual([(row["rtl"], row["scale"]) for row in rows], [(False, scale), (True, scale)])
                print(run.stdout.strip())


if __name__ == "__main__" and sys.argv[1:2] == ["--probe"]:
    probe(int(sys.argv[2]))
elif __name__ == "__main__" and sys.argv[1:2] == ["--rows"]:
    row_probe()
