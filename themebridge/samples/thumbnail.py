# SPDX-License-Identifier: GPL-3.0-or-later
"""Snapshot GTK 4 and libadwaita widgets without presenting a window."""
from pathlib import Path
import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Graphene, Gsk, Gtk


def playlist():
    panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["background"])
    toolbar = Gtk.Box(css_classes=["primary-toolbar"])
    line = Gtk.Box(spacing=8, hexpand=True, margin_start=9, margin_end=9,
                   margin_top=9, margin_bottom=9)
    line.append(Gtk.SearchEntry(placeholder_text="", width_chars=4, hexpand=True))
    add = Gtk.Button(icon_name="list-add-symbolic")
    add.add_css_class("suggested-action")
    line.append(add)
    toolbar.append(line)
    panel.append(toolbar)

    listing = Gtk.ListBox(selection_mode=Gtk.SelectionMode.BROWSE, css_classes=["boxed-list"],
                          margin_start=9, margin_end=9, margin_top=8, margin_bottom=9)
    # 使用普通列表行，让预览能展示变体的行高。
    content = Gtk.Box(spacing=9)
    content.append(Gtk.Image(icon_name="starred-symbolic"))
    content.append(Gtk.Label(label="收藏"))
    row = Gtk.ListBoxRow(child=content, css_classes=["tb-favorite"])
    listing.append(row)
    listing.select_row(row)
    panel.append(listing)
    return panel


def player():
    view = Adw.ToolbarView(top_bar_style=Adw.ToolbarStyle.RAISED, css_classes=["background"])
    header = Adw.HeaderBar(title_widget=Adw.WindowTitle(title="播放器"))
    header.pack_start(Gtk.Button(icon_name="open-menu-symbolic"))
    view.add_top_bar(header)
    panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                    margin_start=14, margin_end=14, margin_top=10, margin_bottom=12)
    line = Gtk.Box(spacing=6)
    line.append(Gtk.Image(icon_name="audio-volume-high-symbolic"))
    slider = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
    slider.set_value(62)
    slider.set_hexpand(True)
    line.append(slider)
    line.append(Gtk.Switch(active=True, valign=Gtk.Align.CENTER))
    panel.append(line)

    buttons = Gtk.Box(spacing=10, homogeneous=True, halign=Gtk.Align.CENTER)
    for name in ("skip-backward", "playback-start", "skip-forward"):
        button = Gtk.Button(icon_name=f"media-{name}-symbolic")
        if name == "playback-start":
            button.add_css_class("suggested-action")
        buttons.append(button)
    panel.append(buttons)
    view.set_content(panel)
    return view


def render(renderer, child, width, path):
    # GTK needs a realized root for style resolution. Only map its content,
    # keeping the native surface hidden even on Wayland.
    child.add_css_class("tb-window-preview")
    window = Gtk.Window(decorated=False, child=child)
    window.realize()
    child.map()
    try:
        width = max(width, child.measure(Gtk.Orientation.HORIZONTAL, -1).minimum)
        height = child.measure(Gtk.Orientation.VERTICAL, width).natural
        child.allocate(width, height, -1, None)
        snapshot = Gtk.Snapshot()
        snapshot.scale(2, 2)
        window.snapshot_child(child, snapshot)
        node = snapshot.to_node()
        if node is None or window.get_surface().get_mapped():
            raise RuntimeError("无法离屏渲染预览")
        bounds = Graphene.Rect().init(0, 0, width * 2, height * 2)
        texture = renderer.render_texture(node, bounds)
        if not texture.save_to_png(str(path)):
            raise OSError(f"无法保存预览图 {path.name}")
    finally:
        child.unmap()
        window.destroy()


def preview_provider():
    # 预览布局与主题必须使用相同的明暗模式和对比度。
    provider = Gtk.CssProvider()
    if provider.find_property("prefers-color-scheme"):
        interface = Gtk.InterfaceColorScheme
        dark = Adw.StyleManager.get_default().get_dark()
        provider.set_property("prefers-color-scheme", interface.DARK if dark else interface.LIGHT)
    if provider.find_property("prefers-contrast"):
        provider.set_property("prefers-contrast", Gtk.Settings.get_default().get_property("gtk-interface-contrast"))
    return provider


def render_style(renderer, root, folder):
    # Match the manager's installed libadwaita overlay. The system supplies
    # the base stylesheet, including all of the native widget geometry.
    display = Gdk.Display.get_default()
    provider = preview_provider()
    errors = []
    provider.connect("parsing-error", lambda _, section, error: errors.append(error.message))
    provider.load_from_path(str(folder / "gtk-4.0/accent-widgets.css"))
    if errors:
        raise RuntimeError(errors[0])
    Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
    try:
        render(renderer, playlist(), 190, root / f"{folder.name}-small.png")
        render(renderer, player(), 270, root / "pending.png")
        (root / "pending.png").replace(root / f"{folder.name}.png")
    finally:
        Gtk.StyleContext.remove_provider_for_display(display, provider)


def main(root, font, dark, themes):
    Adw.init()
    settings = Gtk.Settings.get_default()
    settings.set_property("gtk-enable-animations", False)
    settings.set_property("gtk-font-name", font)
    settings.set_property("gtk-decoration-layout", ":close")
    scheme = Adw.ColorScheme.FORCE_DARK if dark else Adw.ColorScheme.FORCE_LIGHT
    Adw.StyleManager.get_default().set_color_scheme(scheme)
    # 仅在小图中对齐星标与放大镜。高对比度下沿用原生搜索框的内边距。
    layout = preview_provider()
    layout.load_from_string("""
        row.tb-favorite { min-height: 40px; padding: 2px 9px; }
        @media (prefers-contrast: no-preference) {
          row.tb-favorite { padding: 2px var(--tb-search-inset, 9px); }
        }
    """)
    display = Gdk.Display.get_default()
    Gtk.StyleContext.add_provider_for_display(display, layout, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    renderer = Gsk.CairoRenderer.new()
    renderer.realize(None)
    try:
        for folder in themes:
            try:
                render_style(renderer, root, Path(folder))
            except (GLib.Error, OSError, RuntimeError) as exc:
                print(f"ThemeBridge {Path(folder).name} 预览失败，{exc}", file=sys.stderr)
    finally:
        renderer.unrealize()
        Gtk.StyleContext.remove_provider_for_display(display, layout)


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], sys.argv[3] == "dark", sys.argv[4:])
