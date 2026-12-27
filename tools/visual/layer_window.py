# SPDX-License-Identifier: GPL-3.0-or-later
"""分栏窗口只装配控件，所有背景、边线与交互色均由正在验证的引擎绘制。"""
from gi.repository import Gtk

PANES = (("资料库", "添加", ("全部项目", "收藏")),
         ("文件夹", "整理", ("工作", "生活")),
         ("阅读清单", "导入", ()))
TABS = ("正文", "书签")
PAGES = (("城市漫步", "周五下午，沿河步行。"), ("常用书签", "河畔公园"))
GTK4 = Gtk.get_major_version() == 4
append = Gtk.Box.append if GTK4 else Gtk.Box.add


def styled(widget, *names):
    for name in names:
        if GTK4:
            widget.add_css_class(name)
        else:
            widget.get_style_context().add_class(name)
    return widget


def listing(labels, controls):
    rows = styled(Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE), "navigation-sidebar")
    for text in labels:
        label = Gtk.Label(label=text, xalign=0, margin_start=8)
        (rows.append if GTK4 else rows.add)(label)
    rows.select_row(rows.get_row_at_index(0))
    controls.append(rows)
    return rows


def document(index):
    page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER,
                   vexpand=True, margin_bottom=8)
    title, detail = PAGES[index]
    heading = Gtk.Label(height_request=34)
    heading.set_markup(f"<b>{title}</b>")
    append(page, heading)
    append(page, Gtk.Label(label=detail, height_request=34))
    return page


def notebook(controls):
    tabs = Gtk.Notebook(show_border=False)
    for text in TABS:
        tabs.append_page(Gtk.Box(), Gtk.Label(label=text))
    page = Gtk.Stack(vexpand=True)
    for index, text in enumerate(TABS):
        page.add_named(document(index), text)
    tabs.connect("switch-page", lambda _, child, index: page.set_visible_child_name(TABS[index]))
    controls.append(tabs)
    return tabs, page


def adw_panes(scene, controls):
    from gi.repository import Adw

    pages = []
    for title, action, labels in PANES:
        area = Adw.ToolbarView()
        area.add_top_bar(Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False))
        footer = Gtk.ActionBar()
        footer.set_center_widget(styled(Gtk.Button(label=action), "flat"))
        area.add_bottom_bar(footer)
        if labels:
            area.set_content(listing(labels, controls))
        else:
            styled(area, "view")
            if scene == "layers":
                tabs, page = notebook(controls)
                area.add_top_bar(tabs)
                area.set_content(page)
            else:
                view = Adw.TabView()
                for index, text in enumerate(TABS):
                    view.append(document(index)).set_title(text)
                area.add_top_bar(Adw.TabBar(view=view, autohide=False))
                area.set_content(view)
        pages.append(Adw.NavigationPage(child=area, title=title))

    def split(left, right, width=160):
        return Adw.NavigationSplitView(sidebar=left, content=right,
                                       min_sidebar_width=width, max_sidebar_width=width,
                                       sidebar_width_unit=Adw.LengthUnit.PX)

    # 反向嵌套时，内层内容区是次侧栏，同侧嵌套必须保留外层颜色。
    if scene == "reverse":
        inner = split(pages[0], pages[1])
        return split(Adw.NavigationPage(child=inner, title="资料库"), pages[2], 320)
    inner = split(pages[1], pages[2])
    if scene == "isolated":
        inner.add_css_class("isolated")
    return split(pages[0], Adw.NavigationPage(child=inner, title="文件夹"))


def gtk_panes(controls):
    def column(*classes):
        return styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL), *classes)

    panes = []
    for title, action, labels in PANES:
        pane = column("sidebar-pane" if labels else "content-pane")
        body = column() if labels else column("view")
        body.set_vexpand(True)
        append(pane, body)
        top = column("top-bar")
        header = styled(Gtk.HeaderBar(), "flat")
        heading = styled(Gtk.Label(label=title), "title")
        if GTK4:
            header.set_show_title_buttons(False)
            header.set_title_widget(heading)
        else:
            header.set_custom_title(heading)
        append(top, header)
        append(body, top)
        if labels:
            pane.set_size_request(160, -1)
            pane.set_hexpand(False)
            rows = listing(labels, controls)
            rows.set_vexpand(True)
            append(body, rows)
        else:
            pane.set_hexpand(True)
            tabs, page = notebook(controls)
            append(top, tabs)
            append(body, page)
        footer = column("bottom-bar")
        strip = styled(Gtk.Box(height_request=46), "primary-toolbar")
        append(footer, strip)
        button = styled(Gtk.Button(label=action, hexpand=True, halign=Gtk.Align.CENTER,
                                   valign=Gtk.Align.CENTER), "flat")
        append(strip, button)
        append(body, footer)
        panes.append(pane)

    root, inner = Gtk.Box(), Gtk.Box(hexpand=True)
    append(root, panes[0])
    content = column("content-pane")
    append(root, content)
    append(content, inner)
    append(inner, panes[1])
    append(inner, panes[2])
    return root


def window(framework, width, scene):
    Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL if scene == "rtl" else Gtk.TextDirection.LTR)
    win = Gtk.Window(decorated=False, default_width=width, default_height=320)
    win.set_size_request(width, 320)
    controls = []
    root = adw_panes(scene, controls) if framework in ("adw", "libadwaita") else gtk_panes(controls)
    if GTK4:
        win.set_child(root)
    else:
        win.add(root)
        win.show_all()
    win.present()
    return win, controls
