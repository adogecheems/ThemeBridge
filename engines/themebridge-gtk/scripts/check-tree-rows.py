#!/usr/bin/env python3
"""Render a real GTK 3 table and check that only the row ends are rounded."""
import os
import subprocess
import sys

import gi

gi.require_version("Gtk", "3.0")


def check():
    from gi.repository import GLib, Gtk

    window = Gtk.OffscreenWindow()
    store = Gtk.ListStore(str, str, str)
    store.append(("Files", "Type", "Size"))
    store.append(("Reports", "PDF", "22 KB"))
    view = Gtk.TreeView(model=store, headers_visible=False)
    columns = []
    for i in range(3):
        column = Gtk.TreeViewColumn("", Gtk.CellRendererText(), text=i)
        column.set_fixed_width(96)
        column.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
        view.append_column(column)
        columns.append(column)
    window.add(view)
    window.show_all()
    window.set_focus(None)
    selection = view.get_selection()
    paths = [Gtk.TreePath.new_from_indices([i]) for i in range(2)]

    def check_shape(selected):
        selection.select_path(paths[selected])
        # Wait for the next frame after a layout or selection change.
        clock = window.get_frame_clock()
        loop = GLib.MainLoop()
        hook = clock.connect("after-paint", lambda *_: loop.quit())
        window.queue_draw()
        timeout = GLib.timeout_add_seconds(3, loop.quit)
        loop.run()
        if not loop.get_context().find_source_by_id(timeout):
            raise RuntimeError("Timed out waiting for a GTK frame")
        GLib.source_remove(timeout)
        clock.disconnect(hook)
        pixbuf = window.get_pixbuf()
        pixels = pixbuf.get_pixels()
        # OffscreenWindow can return logical pixels even on HiDPI displays.
        scale = pixbuf.get_width() // view.get_allocated_width()
        assert scale >= 1
        cells = [view.get_background_area(paths[selected], c)
                 for c in view.get_columns() if c.get_visible()]
        cells.sort(key=lambda rect: rect.x)
        left, right = 0, pixbuf.get_width() - 1
        top = cells[0].y * scale
        bottom = top + cells[0].height * scale - 1

        def rgb(x, y):
            offset = y * pixbuf.get_rowstride() + x * pixbuf.get_n_channels()
            return pixels[offset:offset + 3]

        def distance(a, b):
            return max(abs(x - y) for x, y in zip(a, b))

        ink = rgb(18 * scale, top)
        unselected = view.get_background_area(paths[1 - selected], None)
        assert distance(ink, rgb(18 * scale, unselected.y * scale)) > 8, "Missing selection"
        for y in (top, bottom):
            for x in (left, right):
                assert distance(ink, rgb(x, y)) > 5, "Square outer corner"
            for cell in cells[1:]:
                seam = cell.x * scale
                for x in range(seam - 5 * scale, seam + 5 * scale):
                    assert distance(ink, rgb(x, y)) <= 2, "Broken selection between columns"

    check_shape(0)
    view.move_column_after(columns[2], None)
    columns[1].set_visible(False)
    check_shape(1)
    window.destroy()
    print(os.environ["GTK_THEME"], "continuous selection and rounded ends OK")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        for theme in ("themebridge-gtk", "themebridge-gtk-dark"):
            subprocess.run([sys.executable, __file__, "--check"],
                           env=dict(os.environ, GTK_THEME=theme), check=True)
    else:
        check()
