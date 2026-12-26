#!/usr/bin/env python3
"""Small GTK 3 gallery for checking the theme on a desktop or in Xvfb."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk


def styled(widget, name):
    widget.get_style_context().add_class(name)
    return widget


def icon(name):
    return Gtk.Button.new_from_icon_name(name + "-symbolic", Gtk.IconSize.BUTTON)


def title(text):
    label = Gtk.Label(xalign=0)
    label.set_markup(f"<b>{text}</b>")
    return label


def settings_page():
    page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=24)
    page.add(title("同步设置"))
    group = styled(Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE), "content")
    for name, control in [
        ("自动同步", Gtk.Switch(active=True)),
        ("同步间隔（分钟）", Gtk.SpinButton.new_with_range(5, 120, 5)),
        ("仅在连接电源时同步", Gtk.Switch()),
    ]:
        line = Gtk.Box(spacing=12, margin_start=12, margin_end=12)
        control.set_valign(Gtk.Align.CENTER)
        line.pack_start(Gtk.Label(label=name, xalign=0), True, True, 0)
        line.add(control)
        group.add(line)
    page.add(group)
    folder_title = title("文件夹")
    folder_title.set_margin_top(6)
    page.add(folder_title)
    tools = Gtk.Box(spacing=8)
    tools.pack_start(Gtk.SearchEntry(placeholder_text="搜索文件夹"), True, True, 0)
    linked = styled(Gtk.Box(), "linked")
    for name in ("list-add", "list-remove"):
        linked.add(icon(name))
    tools.add(linked)
    page.add(tools)
    store = Gtk.ListStore(str, str, str, int)
    for data in [
        ("folder-documents-symbolic", "文档", "4.2 GB", 100),
        ("folder-pictures-symbolic", "照片", "2.8 GB", 64),
        ("folder-music-symbolic", "音乐", "1.5 GB", 32),
        ("folder-download-symbolic", "下载", "810 MB", 0),
    ]:
        store.append(data)
    tree = Gtk.TreeView(model=store)
    folder = Gtk.TreeViewColumn("名称")
    folder.set_expand(True)
    for cell, attr, index in [(Gtk.CellRendererPixbuf(), "icon-name", 0),
                              (Gtk.CellRendererText(), "text", 1)]:
        if attr == "text":
            cell.set_property("xpad", 6)
        folder.pack_start(cell, False)
        folder.add_attribute(cell, attr, index)
    tree.append_column(folder)
    tree.append_column(Gtk.TreeViewColumn("大小", Gtk.CellRendererText(), text=2))
    progress = Gtk.TreeViewColumn("同步进度", Gtk.CellRendererProgress(), value=3)
    progress.set_min_width(180)
    tree.append_column(progress)
    tree.get_selection().select_path(1)
    scroll = Gtk.ScrolledWindow(shadow_type=Gtk.ShadowType.IN)
    scroll.add(tree)
    page.pack_start(scroll, True, True, 0)
    actions = Gtk.Box(spacing=8)
    actions.add(Gtk.CheckButton(label="显示隐藏文件", active=True))
    actions.pack_end(styled(Gtk.Button(label="移除"), "destructive-action"), False, False, 0)
    actions.pack_end(Gtk.Button(label="重试", sensitive=False), False, False, 0)
    page.add(actions)
    return page


window = Gtk.Window(default_width=760, default_height=548)
header = Gtk.HeaderBar(title="文件同步", show_close_button=True, has_subtitle=False)
header.pack_start(icon("open-menu"))
header.pack_end(styled(Gtk.Button(label="应用"), "suggested-action"))
window.set_titlebar(header)
box = Gtk.Box()
stack = Gtk.Stack()
box.add(Gtk.StackSidebar(stack=stack, width_request=174))
box.pack_start(stack, True, True, 0)
for i, text in enumerate(("常规", "同步", "通知", "网络", "高级")):
    stack.add_titled(settings_page() if i == 1 else Gtk.Label(label=text), str(i), text)
window.add(box)
window.connect("destroy", Gtk.main_quit)
window.show_all()
stack.set_visible_child_name("1")
window.set_focus(None)
Gtk.main()
