#!/usr/bin/env python3
"""Render the same GTK controls with GTK 3 or native GTK 4 + libadwaita."""
import argparse
import os
import gi

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("gtk", choices=["3", "4"])
parser.add_argument("--dark", action="store_true")
parser.add_argument("--details", action="store_true")
parser.add_argument("--measure", action="store_true")
args = parser.parse_args()
native = args.gtk == "4"
if native:
    os.environ.pop("GTK_THEME", None)
    gi.require_version("Adw", "1")
else:
    os.environ["GTK_THEME"] = "themebridge-gtk-dark" if args.dark else "themebridge-gtk"
gi.require_version("Gtk", args.gtk + ".0")
from gi.repository import Gtk, GLib

if native:
    from gi.repository import Adw
    Adw.init()
    style = Adw.StyleManager.get_default()
    style.set_color_scheme(Adw.ColorScheme.FORCE_DARK if args.dark else Adw.ColorScheme.FORCE_LIGHT)
    print("libadwaita", style.get_accent_color_rgba().to_string(), flush=True)

metrics = {}
def track(key, w):
    metrics[key] = w
    return w


def css(w, name):
    if native:
        w.add_css_class(name)
    else:
        w.get_style_context().add_class(name)
    return w


def add(parent, child):
    if not native:
        parent.add(child)
    elif isinstance(parent, (Gtk.Box, Gtk.ListBox)):
        parent.append(child)
    else:
        parent.set_child(child)
    return child


def box(vertical=False, spacing=0, margin=0):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                spacing=spacing, margin_start=margin, margin_end=margin, margin_top=margin, margin_bottom=margin)
    return b


def icon(name):
    if native:
        return Gtk.Button(icon_name=name + "-symbolic")
    return Gtk.Button.new_from_icon_name(name + "-symbolic", Gtk.IconSize.BUTTON)


def heading(text):
    return css(Gtk.Label(label=text, xalign=0), "heading")


def preferences(page):
    add(page, heading("同步设置"))
    group = add(page, css(Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE), "content"))
    spin = Gtk.SpinButton.new_with_range(1, 120, 1)
    spin.set_value(15)
    for label, control in [("自动同步", track("switch", Gtk.Switch(active=True))),
                           ("同步间隔（分钟）", track("spin", spin)),
                           ("仅在连接电源时同步", Gtk.Switch())]:
        line = box(spacing=12)
        line.set_size_request(-1, 40)
        line.set_margin_start(12)
        line.set_margin_end(12)
        control.set_valign(Gtk.Align.CENTER)
        add(line, Gtk.Label(label=label, xalign=0, hexpand=True))
        add(line, control)
        add(group, line)
    track("card", group)
    folder_title = add(page, heading("文件夹"))
    folder_title.set_margin_top(6)
    tools = add(page, box(spacing=8))
    search = Gtk.SearchEntry(hexpand=True)
    search.set_placeholder_text("搜索文件夹")
    add(tools, track("search", search))
    linked = add(tools, css(box(), "linked"))
    for name in ("list-add", "list-remove"):
        add(linked, icon(name))
    track("linked", linked)
    folders = add(page, css(Gtk.ListBox(), "content"))
    for name, text, size in [("documents","文档","4.2 GB"), ("pictures","照片","2.8 GB"),
                             ("music","音乐","1.5 GB")]:
        line = box(spacing=12)
        line.set_size_request(-1, 40)
        line.set_margin_start(12)
        line.set_margin_end(12)
        add(line, Gtk.Image(icon_name="folder-" + name + "-symbolic"))
        add(line, Gtk.Label(label=text, xalign=0, hexpand=True))
        add(line, css(Gtk.Label(label=size), "dim-label"))
        add(folders, line)
    folders.select_row(folders.get_row_at_index(1))
    status = add(page, box(spacing=12))
    add(status, css(Gtk.Label(label="同步进度"), "dim-label"))
    add(status, track("progress", Gtk.ProgressBar(fraction=.64, hexpand=True, valign=Gtk.Align.CENTER)))
    add(status, Gtk.Label(label="64%"))


def details(page):
    add(page, heading("按钮与状态"))
    buttons = add(page, box(spacing=10))
    for key, label, variant in [("regular","新建文件夹",None), ("suggested","保存副本","suggested-action"),
                                ("remove","移除","destructive-action"), ("flat","重置","flat"),
                                ("disabled","重试",None)]:
        button = Gtk.Button(label=label, sensitive=key != "disabled")
        add(buttons, track(key, css(button, variant) if variant else button))
    flags = add(page, box(spacing=12))
    for i, (name, checked, enabled) in enumerate([("自动更新",True,True),("仅限本地",False,True),
                                                 ("后台运行",True,False)]):
        add(flags, track("check" + str(i), Gtk.CheckButton(label=name, active=checked, sensitive=enabled)))
    fields_title = add(page, heading("输入与调节"))
    fields_title.set_margin_top(6)
    fields = add(page, box(spacing=10))
    add(fields, track("entry", Gtk.Entry(text="Work", hexpand=True)))
    add(fields, track("error", css(Gtk.Entry(text="地址无效"), "error")))
    add(fields, track("icon", icon("view-refresh")))
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
    scale.set_draw_value(False)
    scale.set_value(40)
    add(page, track("scale", scale))
    notebook = add(page, track("notebook", Gtk.Notebook(vexpand=True)))
    for name in ("常规", "同步记录", "高级"):
        panel = box(True, 10, 16)
        add(panel, heading("正在同步"))
        add(panel, Gtk.ProgressBar(fraction=.64, show_text=True))
        add(panel, css(Gtk.Label(label="已完成 64 个文件，共 100 个", xalign=0), "dim-label"))
        notebook.append_page(panel, Gtk.Label(label=name))


loop = GLib.MainLoop()
window = Gtk.Window(title="文件同步")
header = track("header", Gtk.HeaderBar())
if native:
    window.set_default_size(792, 558)
else:
    window.set_default_size(792, 511)
    header.set_title("文件同步")
    header.set_has_subtitle(False)
    header.set_show_close_button(True)
header.pack_start(track("menu", icon("open-menu")))
header.pack_end(track("apply", css(Gtk.Button(label="应用"), "suggested-action")))
window.set_titlebar(header)
body = add(window, box())
sidebar = add(body, css(Gtk.ListBox(width_request=174), "navigation-sidebar"))
for name in ("常规","同步","通知","网络","高级"):
    add(sidebar, Gtk.Label(label=name, xalign=0))
sidebar.select_row(sidebar.get_row_at_index(1))
track("nav", sidebar.get_row_at_index(1))
add(body, Gtk.Separator(orientation=Gtk.Orientation.VERTICAL))
page = add(body, box(True, 12, 24))
page.set_hexpand(True)
(details if args.details else preferences)(page)
actions = add(page, box(spacing=8))
actions.set_valign(Gtk.Align.END)
actions.set_vexpand(True)
add(actions, Gtk.CheckButton(label="显示隐藏文件", active=True, hexpand=True, halign=Gtk.Align.START))
add(actions, Gtk.Button(label="取消"))
add(actions, track("confirm", css(Gtk.Button(label="立即同步"), "suggested-action")))
if native:
    window.connect("close-request", lambda *_: loop.quit())
    window.present()
else:
    window.connect("destroy", lambda *_: loop.quit())
    window.show_all()
window.set_focus(None)


def measure():
    for key, widget in metrics.items():
        if native:
            rect = widget.compute_bounds(window)[1]
            width, height = round(rect.get_width()), round(rect.get_height())
        else:
            # GTK 3 includes the CSS margins in the allocation.
            ctx = widget.get_style_context()
            margin = ctx.get_margin(ctx.get_state())
            width = widget.get_allocated_width() - margin.left - margin.right
            height = widget.get_allocated_height() - margin.top - margin.bottom
        print(key, width, height, flush=True)
    print("ready", flush=True)


if args.measure:
    GLib.timeout_add(400, measure)
loop.run()
