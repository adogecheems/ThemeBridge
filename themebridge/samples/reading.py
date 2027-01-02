# SPDX-License-Identifier: GPL-3.0-or-later
"""The same interactive reading list in two independent GTK runtimes."""
import sys
import gi

version = sys.argv[1] if __name__ == "__main__" else "4"
gtk4 = version == "4"
try:
    gi.require_version("Gtk", version + ".0")
    from gi.repository import Gio, Gtk
except (ValueError, ImportError):
    sys.exit(f"找不到 GTK {version} 的 Python 绑定。")


def add(parent, child):
    if not gtk4:
        parent.add(child)
    elif isinstance(parent, Gtk.Window):
        parent.set_child(child)
    else:
        parent.append(child)
    return child


def styled(widget, style):
    if gtk4:
        widget.add_css_class(style)
    else:
        widget.get_style_context().add_class(style)
    return widget


def show(app):
    # GTK 4 evaluates CSS media queries separately from GTK_THEME. The desktop
    # portal may still be reporting the user's current scheme during a preview.
    settings = Gtk.Settings.get_default()
    ui = Gio.Settings.new("org.gnome.desktop.interface")
    contrast = Gio.Settings.new("org.gnome.desktop.a11y.interface").get_boolean("high-contrast")
    settings.set_property("gtk-font-name", ui.get_string("font-name"))
    settings.set_property("gtk-enable-animations", ui.get_boolean("enable-animations"))
    if gtk4 and settings.find_property("gtk-interface-contrast"):
        policy = Gtk.InterfaceContrast
        settings.set_property("gtk-interface-contrast", policy.MORE if contrast else policy.NO_PREFERENCE)
    if gtk4 and settings.find_property("gtk-interface-color-scheme"):
        scheme = Gtk.InterfaceColorScheme
        dark = ui.get_string("color-scheme") == "prefer-dark"
        settings.set_property("gtk-interface-color-scheme", scheme.DARK if dark else scheme.LIGHT)
    window = Gtk.ApplicationWindow(application=app, title=f"GTK {version} 主题预览")
    window.set_default_size(480, 384)
    column = add(window, Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                                margin_start=24, margin_end=24, margin_top=22, margin_bottom=24))
    header = add(column, Gtk.Box(spacing=8))
    heading = add(header, Gtk.Label(xalign=0, hexpand=True))
    heading.set_markup('<span size="large" weight="bold">阅读清单</span>')
    text = add(header, Gtk.Label(label="显示序号"))
    numbers = add(header, Gtk.Switch(active=True, valign=Gtk.Align.CENTER))
    text.set_mnemonic_widget(numbers)

    titles = ["设计中的留白", "色彩与构图", "版式的节奏"]
    if "--navigation-preview" in sys.argv:
        sidebar = add(column, styled(Gtk.Box(orientation=Gtk.Orientation.VERTICAL),
                                     "navigation-sidebar" if gtk4 else "sidebar"))
        for title, icon, current in (("阅读清单", "document-open-symbolic", True),
                                     ("已归档", "folder-symbolic", False)):
            button = add(sidebar, Gtk.ToggleButton(active=current, sensitive=current))
            pair = Gtk.Box()
            if gtk4:
                button.set_child(pair)
            else:
                button.add(pair)
            if gtk4:
                image = Gtk.Image.new_from_icon_name(icon)
            else:
                image = Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
            add(pair, image)
            add(pair, Gtk.Label(label=title))
    items = add(column, styled(Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE), "boxed-list"))
    # 裸标签也为每行留出 40 像素，内边距交给主题，大字号仍可自然增高。
    styled(items, "reading-list")
    rules = Gtk.CssProvider()
    css = b"list.reading-list > row { border-bottom-color: transparent; }"
    if not gtk4 and not contrast:
        # GTK 3 的滑块中心可达轨道边界。向内收 2 像素，保留原生轨道的两端。
        css += b"scale trough { padding: 0 2px; } scale highlight { margin: 0 -2px; }"
    rules.load_from_data(css)
    if gtk4:
        Gtk.StyleContext.add_provider_for_display(items.get_display(), rules, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    else:
        Gtk.StyleContext.add_provider_for_screen(items.get_screen(), rules, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    labels = [add(items, Gtk.Label(xalign=0, margin_start=14, height_request=40)) for _ in titles]

    def renumber(*_):
        for i, (label, title) in enumerate(zip(labels, titles), 1):
            label.set_label((f"{i:02d}      " if numbers.get_active() else "") + title)

    numbers.connect("notify::active", renumber)
    renumber()
    line = add(column, Gtk.Box(vexpand=True, valign=Gtk.Align.END))
    label = add(line, Gtk.Label(label="阅读进度", xalign=0, hexpand=True))
    value = add(line, Gtk.Label())
    slider = add(column, Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1))
    label.set_mnemonic_widget(slider)
    slider.set_draw_value(False)
    actions = add(column, Gtk.Box(halign=Gtk.Align.END, spacing=10))
    reset = add(actions, Gtk.Button(label="重置"))
    finish = add(actions, styled(Gtk.Button(label="标为已读"), "suggested-action"))
    progress = []

    def select(_list, row):
        if row is not None:
            slider.set_value(progress[row.get_index()])

    def update(control):
        n = round(control.get_value())
        progress[items.get_selected_row().get_index()] = n
        value.set_label(f"{n}%")
        finish.set_sensitive(n != 100)

    def restore(*_):
        progress[:] = [24, 68, 45]
        numbers.set_active(True)
        items.select_row(items.get_row_at_index(1))
        slider.set_value(progress[1])

    slider.connect("value-changed", update)
    items.connect("row-selected", select)
    finish.connect("clicked", lambda *_: slider.set_value(100))
    reset.connect("clicked", restore)
    restore()
    if not gtk4:
        # Match GTK 4's fractional font metrics without imposing a line height.
        import cairo
        options = cairo.FontOptions()
        options.set_hint_metrics(cairo.HINT_METRICS_OFF)
        for widget in (heading, text, label, value, *labels, reset.get_child(), finish.get_child()):
            widget.set_font_options(options)
            widget.get_pango_context().set_round_glyph_positions(False)
        window.show_all()
        # 默认不预选第一个开关，首次按 Tab 时再从它开始导航。
        window.set_focus(None)
    window.present()


if __name__ == "__main__":
    app = Gtk.Application(flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.connect("activate", show)
    sys.exit(app.run([]))
