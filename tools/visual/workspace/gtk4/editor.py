# SPDX-License-Identifier: GPL-3.0-or-later
"""图片和纸张是文档内容，周围工具栏与文本编辑器跟随当前主题。"""
import gi
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf

from ui import Gdk, GLib, Gtk, Page, box, column, key_handler, scroll


def picture(rows):
    width = len(rows[0])
    if not width or any(len(row) != width for row in rows):
        raise ValueError("图片像素行宽不一致")
    rgb = b"".join(bytes.fromhex(color.removeprefix("#")) for row in rows for color in row)
    return GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(rgb), GdkPixbuf.Colorspace.RGB,
                                          False, 8, width, len(rows), width * 3)


class Editor(Page):
    def __init__(self, app):
        super().__init__(app)
        source = self.data["editor"]
        self.modes = Gtk.Stack(hhomogeneous=False, vhomogeneous=False)
        self.zoom = source["zoom"]
        self.pixels = picture(source["image"])
        self.preview = self.add("preview", Gtk.Picture(can_shrink=False, halign=Gtk.Align.CENTER,
                                                       valign=Gtk.Align.CENTER))
        self.factor = Gtk.Label()
        self.factor.connect("map", lambda *_: self.update_caption())
        self.zoom_out = self.btn("zoomOut", "", lambda: self.rescale(-25), icon="zoom-out-symbolic")
        self.zoom_in = self.btn("zoomIn", "", lambda: self.rescale(25), icon="zoom-in-symbolic")
        self.rescale(0)
        self.modes.add_named(column(box(self.zoom_out, self.factor, self.zoom_in, style="toolbar"),
                                    scroll(self.preview)), "image")
        self.paper = self.add("paper", Gtk.TextView(editable=False, cursor_visible=False))
        paper = self.paper.get_buffer()
        tag = paper.create_tag("paper", paragraph_background="white", foreground="black")
        paper.insert_with_tags(paper.get_start_iter(), source["paper"], tag)
        self.modes.add_named(scroll(self.paper), "document")
        self.body = self.add("body", Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR))
        self.preedit = ""
        self.body.connect("preedit-changed", self.preedit_changed)
        self.buf = self.body.get_buffer()
        self.reset()
        self.find = self.add("find", Gtk.SearchEntry(placeholder_text="查找", hexpand=True))
        self.find.connect("activate", self.search)
        self.replacement = self.add("replacement", Gtk.Entry(placeholder_text="替换为", hexpand=True))
        self.replacement.connect("activate", self.replace)
        replace = self.btn("replace", "替换", self.replace)
        self.modes.add_named(column(box(self.find, self.replacement, replace, style="toolbar"),
                                    scroll(self.body)), "text")
        first = None
        links = box(style="linked")
        for key, title in (("image", "图片"), ("document", "文档"), ("text", "文本")):
            item = self.btn(key, title, lambda k=key: self.select(k), toggle=True)
            if first:
                item.set_group(first)
            else:
                first = item
            links.append(item)
        self.close = self.btn("close", "关闭", self.prompt)
        self.root = column(box(links, self.close, style="toolbar"), self.modes)
        self.select("text")

    def select(self, mode):
        self.widgets[mode].set_active(True)
        self.modes.set_visible_child_name(mode)

    def filename(self, key):
        return next(item["name"] for item in self.data["files"] if item["id"] == key)

    def update_caption(self):
        self.factor.set_label(f'{self.filename("lake")}  {self.zoom}%')

    def rescale(self, delta):
        self.zoom += delta
        self.update_caption()
        self.zoom_out.set_sensitive(self.zoom > 25)
        self.zoom_in.set_sensitive(self.zoom < 400)
        # 每个原始色块在 100% 时占 128 个图像像素。最近邻放大保留输入色值。
        factor = 128 * self.zoom / 100
        image = self.pixels.scale_simple(round(self.pixels.get_width() * factor),
                                         round(self.pixels.get_height() * factor),
                                         GdkPixbuf.InterpType.NEAREST)
        self.preview.set_paintable(Gdk.Texture.new_for_pixbuf(image))

    def preedit_changed(self, _, text):
        self.preedit = text or ""

    def reset(self):
        self.buf.set_text(self.data["editor"]["text"])
        self.buf.set_modified(False)

    def search(self, *_):
        term = self.find.get_text()
        if not term:
            return False
        start = self.buf.get_iter_at_mark(self.buf.get_insert())
        flags = Gtk.TextSearchFlags.TEXT_ONLY
        found = start.forward_search(term, flags, None) or self.buf.get_start_iter().forward_search(term, flags, None)
        if found:
            left, right = found
            self.buf.select_range(right, left)
            self.body.scroll_to_iter(left, 0, False, 0, 0)
            return True
        return False

    def replace(self, *_):
        current = self.buf.get_selection_bounds()
        if not current or self.buf.get_text(*current, True) != self.find.get_text():
            if not self.search():
                self.find.grab_focus()
                return
        self.buf.begin_user_action()
        self.buf.delete_selection(True, True)
        self.buf.insert_at_cursor(self.replacement.get_text())
        self.buf.end_user_action()
        self.body.grab_focus()

    def prompt(self, exit_after=False):
        if not self.buf.get_modified():
            self.app.show("files")
            return
        window = self.app.new_window("未保存的修改", modal=True, transient_for=self.app.window)

        def cancel(*_):
            self.app.close_dialog(self.body)
            return True

        def discard():
            self.reset()
            cancel()
            if exit_after:
                self.app.window.close()
            else:
                self.app.show("files")

        keep = self.btn("keep", "继续编辑", cancel)
        drop = self.btn("discard", "放弃修改", discard)
        drop.add_css_class("destructive-action")
        self.prompt_name = Gtk.Label(label=self.filename("notes"))
        self.app.content(window, column(Gtk.Label(label=self.data["errors"]["dirty"]), self.prompt_name,
                                        box(keep, drop, style="toolbar")))
        window.connect("close-request", cancel)
        key_handler(window, lambda key, _: key == Gdk.KEY_Escape and cancel())
        self.app.open_dialog(window, {"unsaved": window, "keep": keep, "discard": drop})
        keep.grab_focus()

    def values(self):
        bounds = self.buf.get_selection_bounds()
        cursor = self.buf.get_iter_at_mark(self.buf.get_insert()).get_offset()
        selection = [item.get_offset() for item in bounds] if bounds else [cursor, cursor]
        paper = self.paper.get_buffer()
        return dict(dirty=self.buf.get_modified(), mode=self.modes.get_visible_child_name(), zoom=self.zoom,
                    previewCaption=self.factor.get_label(),
                    promptFile=self.prompt_name.get_label() if "unsaved" in self.app.dialog_widgets else "",
                    text=self.buf.get_text(*self.buf.get_bounds(), True),
                    selection=selection, findText=self.find.get_text(), replacementText=self.replacement.get_text(),
                    paperText=paper.get_text(*paper.get_bounds(), True),
                    composing=bool(self.preedit), preedit=self.preedit)
