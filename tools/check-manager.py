#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Isolated smoke test. Use xvfb-run for a headless session."""
import io
import os
from pathlib import Path
import shlex
import subprocess
import shutil
import sys
import tempfile
from threading import Event, current_thread, main_thread
import time
from unittest.mock import PropertyMock, patch

import cairo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check_window_controls(win, flush):
    """默认保留原生圆形反馈，用户设置的窗口按钮颜色也应生效。"""
    from gi.repository import Gtk

    def controls(widget):
        if isinstance(widget, Gtk.WindowControls) and widget.get_mapped():
            yield from (child for child in widget if isinstance(child, Gtk.Button))
            return
        for child in widget:
            yield from controls(child)

    def sample(button):
        paintable = Gtk.WidgetPaintable.new(button)
        width, height = paintable.get_intrinsic_width(), paintable.get_intrinsic_height()
        snapshot = Gtk.Snapshot()
        paintable.snapshot(snapshot, width, height)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
        snapshot.to_node().draw(cairo.Context(surface))
        pixels = surface.get_data().cast("I")
        center = height // 2 * width
        # 水平中线上的外层留白和圆内底色，避开图标。
        return pixels[center + 2], pixels[center + 7] >> 24

    settings = win.get_settings()
    from gi.repository import Adw
    sidebar = win.logo.get_ancestor(Adw.HeaderBar)
    for layout, expected in (("icon,menu:minimize,maximize,close", "menu:minimize,maximize,close"),
                             ("close,icon:minimize,maximize", "close:minimize,maximize")):
        settings.set_property("gtk-decoration-layout", layout)
        flush()
        assert sidebar.get_decoration_layout() == expected
        if not win.split.get_collapsed():
            assert win.logo.get_mapped()
        assert len(list(controls(win))) == 3
    settings.set_property("gtk-decoration-layout", ":minimize,maximize,close")
    extra = Gtk.CssProvider()
    Gtk.StyleContext.add_provider_for_display(win.get_display(), extra, Gtk.STYLE_PROVIDER_PRIORITY_USER)
    buttons = []
    hover = Gtk.StateFlags.PRELIGHT
    pressed = hover | Gtk.StateFlags.ACTIVE

    def samples(state):
        for button in buttons:
            button.unset_state_flags(pressed)
            button.set_state_flags(state, False)
        flush()
        return [sample(button) for button in buttons]

    try:
        flush()
        buttons = list(controls(win))
        assert len(buttons) == 3
        for role in ("minimize", "maximize", "close"):
            assert any(button.has_css_class(role) for button in buttons), role
        levels = []
        for state in (Gtk.StateFlags.NORMAL, hover, pressed):
            pixels = samples(state)
            assert all(outer == 0 for outer, _ in pixels), (state, pixels)
            levels.append([alpha for _, alpha in pixels])
        assert all(0 < normal < hovered < active for normal, hovered, active in zip(*levels)), levels

        extra.load_from_string("windowcontrols > button:hover { background-color: red; }"
                               "windowcontrols > button:active { background-color: lime; }")
        for state, color in ((hover, 0xffff0000), (pressed, 0xff00ff00)):
            pixels = samples(state)
            assert all(outer == color for outer, _ in pixels), (state, pixels)
    finally:
        for button in buttons:
            button.unset_state_flags(pressed)
        Gtk.StyleContext.remove_provider_for_display(win.get_display(), extra)
        settings.reset_property("gtk-decoration-layout")
        flush()


def run():
    from themebridge.gui import Manager
    from themebridge import core
    from gi.repository import Adw, Gio, Gtk, GLib, Gdk
    from themebridge.core import (Desktop, ACCENTS, BUNDLE, CATALOG, SCHEMES, STYLES, FRAMEWORKS,
                                  framework_report, theme_name)
    from themebridge.engines import REGISTRY, ACTIONS, available_frameworks

    assert Gio.SettingsBackend.get_default().__gtype__.name == "GMemorySettingsBackend"
    settings = Desktop()
    settings.write({"accent-color": "pink", "color-scheme": "default"})
    initial = settings.explicit()
    app = Manager()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register()
    gtk_settings = Gtk.Settings.get_default()
    gtk_settings.set_property("gtk-enable-animations", False)
    app.activate()
    win = app.get_active_window()
    assert win.store.runtime.is_relative_to(Path.home())
    # 用户已有的启动器由安装工具或用户维护，应用和恢复都应原样保留。
    menu = win.store.data / "applications"
    menu.mkdir(parents=True, exist_ok=True)
    launcher = menu / f"{app.get_application_id()}.desktop"
    original = b"[Desktop Entry]\nType=Application\nName=ThemeBridge\nExec=themebridge gui\n"
    launcher.write_bytes(original)
    menu_time = launcher.stat().st_ctime_ns

    def check_menu():
        assert list(menu.iterdir()) == [launcher]
        assert launcher.read_bytes() == original and launcher.stat().st_ctime_ns == menu_time
        assert not (win.store.runtime / "bin/themebridge").exists()

    def wait_for(condition, timeout=15):
        ctx = GLib.MainContext.default()
        deadline = time.monotonic() + timeout
        while not condition():
            assert time.monotonic() < deadline, "Manager did not settle"
            while ctx.pending():
                ctx.iteration(False)
            time.sleep(.005)

    def flush(label=None):
        wait_for(lambda: not win.library.thumbnails.source)
        deadline = time.monotonic() + .18
        wait_for(lambda: time.monotonic() >= deadline)
        if label and os.getenv("TB_SCREENSHOTS"):
            from gi.repository import GdkX11
            dest = Path(os.environ["TB_SCREENSHOTS"])
            dest.mkdir(exist_ok=True, parents=True)
            xid = GdkX11.X11Surface.get_xid(win.get_surface())
            subprocess.run(["import", "-window", str(xid), str(dest / f"{label}.png")], check=True)

    if gtk_settings.find_property("gtk-accent-color"):
        tone = Gdk.RGBA()
        tone.parse(ACCENTS["pink"]["fill"])
        gtk_settings.set_property("gtk-accent-color", tone)
    flush("library")
    check_window_controls(win, flush)

    def row_height():
        return win.library.next.measure(Gtk.Orientation.VERTICAL, -1).minimum

    standard_height = row_height()
    name = app.get_application_id()
    assert win.logo.get_icon_name() == name and win.logo.get_pixel_size() == 28
    assert (win.get_icon_name() or Gtk.Window.get_default_icon_name()) == name
    win.about()
    flush("about")
    dialog = win.get_visible_dialog()
    assert dialog.get_application_icon() == name
    icons = Gtk.IconTheme.get_for_display(win.get_display())
    assert icons.has_icon(name)
    icon = icons.lookup_icon(name, None, 128, win.get_scale_factor(), win.get_direction(),
                             Gtk.IconLookupFlags(0))
    icon_file = icon.get_file()
    assert icon_file and icon_file.get_basename() == f"{name}.svg"
    assert Gdk.Texture.new_from_file(icon_file).get_width() == 128
    dialog.close()
    flush()

    header = win.import_button.get_ancestor(Adw.HeaderBar)
    assert header and header.get_title_widget() == win.title_bar
    assert [name for _, name in win.tabs] == ["主题库", "控件预览", "桌面集成"]
    assert win.stack.get_pages().get_n_items() == 3
    assert win.library.next.get_title() == "预览控件"
    assert win.library.collection.get_title() == "主题"
    assert win.library.collection.get_header_suffix() is None
    assert win.import_button.get_mapped() and win.import_button.grab_focus()
    import_content = win.import_button.get_child()
    assert import_content.get_label() == ("" if win.split.get_collapsed() else "导入主题")
    assert import_content.get_icon_name() == "list-add-symbolic"
    previews = win.library.thumbnails

    def set_colors(accent, scheme):
        settings.write({"accent-color": accent, "color-scheme": scheme})
        wait_for(lambda: (win.accent, win.scheme) == (accent, scheme))
        assert previews.key == (accent, scheme == "prefer-dark")

    def check_width(*widgets):
        # 页面可纵向滚动，窄窗口中各控件的左右边缘仍应完整显示。
        for widget in widgets:
            ok, bounds = widget.compute_bounds(win)
            assert ok and widget.get_mapped() and bounds.get_width() > 0, widget
            assert bounds.get_x() >= -1 and bounds.get_x() + bounds.get_width() <= win.get_width() + 1, widget

    def check_apply_color():
        button = Gtk.WidgetPaintable.new(win.apply_button)
        width, height = button.get_intrinsic_width(), button.get_intrinsic_height()
        frame = Gtk.Snapshot()
        button.snapshot(frame, width, height)
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
        frame.to_node().draw(cairo.Context(surface))
        pixel = int("ff" + ACCENTS[win.accent]["fill"][1:], 16).to_bytes(4, sys.byteorder)
        assert bytes(surface.get_data()).count(pixel) > width * height // 3, (win.style_id, win.accent)

    def snapshot(style):
        family = CATALOG.family_of(style)
        assert win.style_id == style and win.library.name == family
        assert win.library.buttons[style][0].get_active()
        button, example = win.library.families[family]
        texture = example.shot.get_paintable()
        assert texture is previews.images[style][0]
        assert win.library.buttons[style][1].shot.get_paintable() is previews.images[style][1]
        assert button.get_active() and not example.compact
        assert sum(b.get_active() for b, _ in win.library.families.values()) == 1
        assert sum(b.get_active() for b, _ in win.library.buttons.values()) == 1
        assert isinstance(texture, Gdk.Texture)
        png = texture.save_to_png_bytes().get_data()
        # The real switch and slider must use the requested GTK accent.
        surface = cairo.ImageSurface.create_from_png(io.BytesIO(png))
        pixel = int("ff" + ACCENTS[win.accent]["fill"][1:], 16).to_bytes(4, sys.byteorder)
        assert bytes(surface.get_data()).count(pixel) > 100
        return png

    assert set(previews.images) == set(STYLES)
    assert win.library.families.keys() == CATALOG.families.keys()
    builtins = ("standard", "soft", "enhanced")
    assert tuple(win.library.buttons) == builtins
    # Additional variants can share a visual profile. Compare only the built-ins.
    for size in (0, 1):
        assert len({previews.images[key][size].save_to_png_bytes().get_data()
                    for key in builtins}) == len(builtins)
    pink = snapshot("standard")
    theme, example = win.library.families["Adwaita"]
    assert theme.grab_focus() and win.get_focus() == theme
    theme.emit("clicked")
    assert theme.get_active() and win.style_id == "standard" and not win.dirty
    if win.library.get_width() >= 460:
        assert 0 < example.get_width() <= win.library.get_width() / 2
    # Cancel an active worker, then recover from a missing bundle using the cache.
    set_colors("green", "default")
    wait_for(lambda: previews.process, timeout=3)
    worker = previews.process
    with patch("themebridge.thumbnails.BUNDLE", Path.home() / "missing"):
        set_colors("purple", "default")
        assert worker.poll() is not None
        assert example.missing.get_visible() and not previews.source
        assert example.shot.get_paintable() is None
    set_colors("pink", "default")
    assert not previews.source and pink == snapshot("standard")
    assert initial == settings.explicit()
    # 预览三种变体时，“应用”按钮都使用系统强调色，切回标准后不残留染色。
    for key, label in (("soft", "柔和"), ("enhanced", "染色"), ("standard", "标准")):
        win.library.buttons[key][0].set_active(True)
        flush()
        assert win.badge.get_label().startswith(f"Adwaita {label}")
        assert win.dirty == (key != "standard")
        assert (snapshot(key) == pink) == (key == "standard")
        check_apply_color()
    flush("standard")
    assert win.library.next.grab_focus()
    win.library.next.emit("activated")
    flush()
    assert win.stack.get_visible_child_name() == "1" and win.title_bar.get_label() == "控件预览"
    assert not win.import_button.get_visible()
    assert all("粉色" in text for text in (
        win.library.summary.get_label(), win.badge.get_label(), win.gnome.get_subtitle()))
    set_colors("pink", "prefer-dark")
    flush()
    assert not win.dirty and not win.reset.get_visible() and snapshot("standard") != pink
    win.go_to(0)
    for accent in ACCENTS:
        for scheme in SCHEMES:
            set_colors(accent, scheme)
            assert not win.dirty
    for style in STYLES:
        win.library.select(style)
        assert win.style_id == style

    # 系统配色改变时保留草稿。撤销只还原变体，不回写旧配色。
    win.library.select("enhanced")
    assert win.dirty and win.reset.get_visible()
    set_colors("teal", "prefer-light")
    flush()
    assert win.dirty and win.style_id == "enhanced" and not win.dark
    assert all(text in win.badge.get_label() for text in ("Adwaita 染色", "青色", "浅色"))
    snapshot("enhanced")
    current = settings.explicit()
    win.reset.emit("clicked")
    assert not win.dirty and not win.reset.get_visible() and win.style_id == "standard"
    assert settings.explicit() == current and (win.accent, win.dark) == ("teal", False)
    snapshot("standard")

    win.library.buttons["soft"][0].set_active(True)
    set_colors("teal", "prefer-dark")
    before_apply = settings.explicit()
    assert win.dirty and not win.store.integrated
    app.get_style_manager().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
    flush("dark")
    check_apply_color()
    assert pink != snapshot("soft")
    for name, (button, _) in win.library.families.items():
        if name != "Adwaita":
            remembered = win.library.memory[name]
            button.set_active(True)
            assert (win.style_id, win.accent, win.dark) == (remembered, "teal", True)
            win.library.families["Adwaita"][0].set_active(True)
    assert (win.style_id, win.accent, win.dark) == ("soft", "teal", True)
    assert win.library.buttons["soft"][0].grab_focus()
    assert win.child_focus(Gtk.DirectionType.TAB_FORWARD)
    details = win.file_details
    available = available_frameworks(BUNDLE)
    for index, name in ((1, "preview"), (2, "integration"), (0, "library-soft")):
        win.nav.select_row(win.nav.get_row_at_index(index))
        win.nav.emit("row-activated", win.nav.get_selected_row())
        flush(name)
        assert win.stack.get_visible_child_name() == str(index)
        assert win.import_button.get_visible() == (index == 0)
        if name == "preview":
            assert win.badge.get_xalign() == 0
            assert all(text in win.badge.get_label() for text in ("Adwaita 柔和", "青色", "深色"))
            assert win.preview_rows.keys() == FRAMEWORKS.keys()
            gtk = win.preview_rows["gtk3"].get_ancestor(Adw.PreferencesGroup)
            qt = win.preview_rows["quick"].get_ancestor(Adw.PreferencesGroup)
            assert (gtk.get_title(), qt.get_title()) == ("GTK", "Qt")
            assert win.preview_rows["kirigami"].is_ancestor(qt)
            with patch.object(win, "launch") as launch:
                for key, title in FRAMEWORKS.items():
                    row = win.preview_rows[key]
                    assert isinstance(row, Adw.ActionRow) and row.get_title() == title
                    if key not in available:
                        assert not row.get_sensitive() and "未安装" in row.get_subtitle()
                        continue
                    assert row.grab_focus() and win.get_focus() == row
                    row.emit("activated")
                    launch.assert_called_with(key)
        if name == "integration":
            assert not win.restore_button.get_visible()
            assert isinstance(details, Adw.ExpanderRow) and not details.get_expanded()
            assert win.file_summary.get_label() == f"{len(available)} 项就绪"
            assert win.files.keys() == REGISTRY.keys()
            assert all(label.is_ancestor(details) for label in win.files.values())
            report = framework_report(BUNDLE, win.accent, win.dark, win.style_id)
            for key, item in report.items():
                if key not in available:
                    assert win.files[key].get_label() == "未安装"
                    continue
                assert win.framework_rows[key].get_subtitle() == "、".join(ACTIONS[a] for a in item["actions"])
            # 未安装可选扩展时保持折叠，损坏时只禁用相应预览并提示修复。
            with patch("themebridge.gui.framework_report", return_value=report):
                kirigami = report["kirigami"]
                report["kirigami"] = dict(kirigami, status="absent", actions=[])
                win.refresh()
                assert not details.get_expanded() and not win.file_issues
                assert win.files["kirigami"].get_label() == "未安装"
                assert win.preview_rows["kirigami"].get_subtitle() == "未安装可选扩展"
                assert not win.preview_rows["kirigami"].get_sensitive()
                assert win.preview_rows["quick"].get_sensitive()
                report["kirigami"]["status"] = "missing"
                win.refresh()
                assert details.get_expanded() and win.file_issues == {"kirigami": "缺少文件"}
                assert not win.preview_rows["kirigami"].get_sensitive()
                assert win.preview_rows["quick"].get_sensitive()
                report["kirigami"] = kirigami
                details.set_expanded(False)
                win.refresh()
                assert win.preview_rows["kirigami"].get_sensitive() == ("kirigami" in available)
            report["qt6"].update(status="missing", actions=[])
            win.go_to(1)
            with patch("themebridge.gui.framework_report", return_value=report):
                win.go_to(2)
                assert details.get_expanded()
                assert win.file_summary.get_label() == "缺少 1 项"
                assert not win.preview_rows["qt6"].get_sensitive()
                assert [key for key, label in win.files.items() if label.get_label() == "缺少文件"] == ["qt6"]
                details.set_expanded(False)
                win.refresh()
                assert not details.get_expanded()
            win.refresh()
            assert win.preview_rows["qt6"].get_sensitive()
            assert all(win.files[key].get_label() == "已构建" for key in available)
            # 正常刷新时保留用户手动选择的展开状态。
            for expanded in (False, True, False):
                details.set_expanded(expanded)
                win.refresh()
                assert details.get_expanded() == expanded
    win.set_default_size(362, 690)
    wait_for(lambda: win.split.get_collapsed() and win.get_width() <= 362)
    flush("narrow")
    assert example.get_width() == win.library.gallery.get_width()
    assert all(0 < sample.shot.get_width() < sample.get_width()
               for _, sample in [*win.library.families.values(), *win.library.buttons.values()])
    assert win.split.get_collapsed() and win.menu.get_visible()
    assert not import_content.get_label() and win.import_button.grab_focus()
    assert header.measure(Gtk.Orientation.HORIZONTAL, -1).minimum <= win.get_width()
    win.menu.set_active(True)
    flush()
    assert win.split.get_show_sidebar()
    win.nav.emit("row-activated", win.nav.get_selected_row())
    flush()
    assert not win.split.get_show_sidebar()
    win.set_default_size(340, 690)
    wait_for(lambda: win.get_width() <= 340)
    scroll = win.stack.get_visible_child().get_vadjustment()
    scroll.set_value(scroll.get_upper())
    flush("narrow-library")
    check_width(win.library.next, win.library.summary)
    win.library.next.emit("activated")
    flush("narrow-preview")
    check_width(win.badge, *win.preview_rows.values())
    win.go_to(2)
    details.set_expanded(True)
    flush("narrow-integration")
    check_width(win.gnome, win.active, details, *win.files.values())
    assert details.grab_focus()
    details.set_expanded(False)
    assert win.running_apps.grab_focus()
    win.running_apps.emit("activated")
    flush("running-offline")
    dialog = win.get_visible_dialog()
    assert "themebridge processes" in dialog.get_extra_child().get_label()
    check_width(dialog.get_extra_child())
    dialog.close()
    flush()
    win.go_to(0)
    flush()
    with patch.object(type(win.store), "legacy", new_callable=PropertyMock, return_value=True):
        win.update_status()
        assert "themebridge migrate" in win.active.get_subtitle()
        win.apply_button.emit("clicked")
        flush("migration")
        dialog = win.get_visible_dialog()
        assert "菜单入口" in dialog.get_body() and not win.restore_button.get_visible()
        command = dialog.get_extra_child()
        assert command.get_selectable() and shlex.split(command.get_text()) == [str(win.store.executable), "migrate"]
        dialog.close()
        flush()
        check_menu()
    win.update_status()
    # 预检运行时仍能取消。迟到的回调不能弹出旧的确认窗口。
    pending, release = Event(), Event()

    def blocked_check(**kwargs):
        assert current_thread() != main_thread()
        pending.set()
        assert release.wait(15)
        raise RuntimeError("已取消的预检")

    with patch.object(win.store, "preflight", blocked_check):
        try:
            win.apply_button.emit("clicked")
            wait_for(pending.is_set)
            assert win.busy and win.apply_button.get_label() == "取消"
            win.apply_button.emit("clicked")
            assert not win.busy
        finally:
            release.set()
    flush()
    assert win.get_visible_dialog() is None and not win.store.integrated
    win.apply_button.emit("clicked")
    wait_for(lambda: not win.busy)
    flush("dialog")
    dialog = win.get_visible_dialog()
    assert dialog.get_default_response() == "cancel"
    assert "Adwaita 柔和" in dialog.get_body() and "重新登录" in dialog.get_body()
    assert "更新 GNOME" not in dialog.get_body() and "GTK 主题跟随" not in dialog.get_body()
    dialog.close()
    flush()
    assert before_apply == settings.explicit() and not win.store.integrated
    assert row_height() == standard_height and not win.store.css.exists()
    settings.a11y.set_boolean("high-contrast", True)
    if gtk_settings.find_property("gtk-interface-contrast"):
        gtk_settings.set_property("gtk-interface-contrast", Gtk.InterfaceContrast.MORE)
    win.set_focus_visible(True)
    assert theme.grab_focus() and theme.get_active() and win.get_focus() == theme
    flush("contrast")
    if win.css.find_property("prefers-contrast"):
        assert win.css.get_property("prefers-contrast") == Gtk.InterfaceContrast.MORE
    assert not win.apply_button.get_sensitive()
    settings.a11y.set_boolean("high-contrast", False)
    if gtk_settings.find_property("gtk-interface-contrast"):
        gtk_settings.reset_property("gtk-interface-contrast")
    flush()

    # 预检到确认之间第三方设置改变，新的范围需要重新同意。拒绝时保留原始设置。
    third_party = win.store.environment.parent / "99-z-existing.conf"
    third_party.parent.mkdir(parents=True, exist_ok=True)
    original_settings = "GTK_THEME=Adwaita\nQT_STYLE_OVERRIDE=Fusion\n"
    third_party.write_text(original_settings)
    win.apply_button.emit("clicked")
    wait_for(lambda: not win.busy)
    dialog = win.get_visible_dialog()
    assert dialog.get_default_response() == "cancel" and dialog.get_response_label("ok") == "确认接管"
    assert "清空强制主题" in dialog.get_body() and "QT_STYLE_OVERRIDE" in dialog.get_body()
    flush("takeover-review")
    updated = original_settings + "QT_QUICK_CONTROLS_STYLE=Basic\n"
    third_party.write_text(updated)
    dialog.set_close_response("ok")
    dialog.close()
    wait_for(lambda: not win.busy and win.get_visible_dialog() not in (None, dialog))
    renewed = win.get_visible_dialog()
    assert "重新确认" in renewed.get_heading() and "QT_QUICK_CONTROLS_STYLE" in renewed.get_body()
    flush("takeover-changed")
    renewed.close()
    flush()
    assert third_party.read_text() == updated and not win.store.integrated
    assert before_apply == settings.explicit() and not win.store.environment.exists()
    third_party.unlink()

    # 部署锁内的校验失败时，保留原窗口样式和未应用的选择。
    with patch("themebridge.integration.validate", side_effect=RuntimeError("测试校验失败")) as validate, \
            patch.object(app, "reload_user_css") as refresh:
        win.commit(False)
        assert win.busy
        wait_for(lambda: not win.busy)
        validate.assert_called_once_with(BUNDLE, "soft")
        refresh.assert_not_called()
    assert win.dirty and win.style_id == "soft" and row_height() == standard_height
    assert win.apply_button.get_sensitive() and before_apply == settings.explicit()
    assert win.get_visible_dialog().get_body() == "测试校验失败"
    win.get_visible_dialog().close()
    flush()

    def confirm(restore):
        # 真实部署写入设置后暂缓返回，让主循环先处理通知和用户输入。
        written, resume = Event(), Event()
        deploy, refresh = win.store.deploy, app.reload_user_css
        workers, updates = [], []

        def pause(*args, **kwargs):
            workers.append(current_thread())
            deploy(*args, **kwargs)
            written.set()
            assert resume.wait(15)

        def reload_css():
            updates.append(current_thread())
            return refresh()

        page = win.stack.get_visible_child_name()
        before = (win.gnome.get_subtitle(), win.active.get_subtitle(), row_height(), win.dirty)
        dialog = win.get_visible_dialog()
        assert dialog.get_default_response() == dialog.get_close_response() == "cancel"
        dialog.set_close_response("ok")
        with patch.object(win.store, "deploy", pause), patch.object(app, "reload_user_css", reload_css):
            try:
                dialog.close()
                wait_for(written.is_set)
                assert win.busy and win.apply_button.get_label() == "稍候"
                assert win.apply_button.get_tooltip_text() == ("正在恢复主题" if restore else "正在应用主题")
                assert header.measure(Gtk.Orientation.HORIZONTAL, -1).minimum <= win.get_width()
                assert not any(widget.is_sensitive() for widget in (
                    win.apply_button, win.restore_button, win.reset, win.import_button,
                    theme, win.library.buttons["soft"][0]))
                assert win.nav.is_sensitive()
                win.go_to(2)
                win.commit(False)
                win.commit(True)
                app.activate()
                win.apply_button.emit("clicked")
                win.restore_button.emit("clicked")
                win.close()
                flush()
                assert win.get_visible() and previews.root.exists() and win.busy
                assert not updates and win.get_visible_dialog() is None
                after = (win.gnome.get_subtitle(), win.active.get_subtitle(), row_height(), win.dirty)
                assert before == after, (before, after)
                if restore:
                    # 原生高对比度可以立即改变控件尺寸，部署完成后还应尊重此时的设置。
                    settings.a11y.set_boolean("high-contrast", True)
                    flush()
                    assert win.busy and win.active.get_subtitle() == before[1]
                win.go_to(int(page))
            finally:
                resume.set()
            wait_for(lambda: not win.busy)
        assert len(workers) == 1 and workers[0] != main_thread()
        assert updates == [main_thread()]
        if restore:
            assert not win.apply_button.get_sensitive() and "高对比度" in win.active.get_subtitle()
            settings.a11y.set_boolean("high-contrast", False)
            wait_for(win.apply_button.get_sensitive)
        assert win.apply_button.get_sensitive() and win.apply_button.get_label() == "应用"
        flush()
        assert win.get_visible_dialog() is None

    with patch("themebridge.core.load_catalog", wraps=core.load_catalog) as scan:
        win.apply_button.emit("clicked")
        wait_for(lambda: not win.busy)
        flush()
        scan.assert_called_once_with(BUNDLE)
        scan.reset_mock()
        # 模拟登录同步无法立即启动。桌面设置仍已生效，恢复操作也应可用。
        with patch("themebridge.gui.start_watcher", side_effect=OSError("同步暂不可用")) as start:
            confirm(False)
            start.assert_called_once_with(win.store)
        scan.assert_called_once_with(BUNDLE)
    target = theme_name("teal", True, "soft")
    assert settings.explicit() == before_apply | {"gtk-theme": target}
    record = win.store.state()
    assert "auto" not in record and record["last"] == {"gtk-theme": target}
    assert win.stack.get_visible_child_name() == "0" and row_height() == standard_height + 6
    assert win.apply_button.grab_focus()
    # 配色通知还在队列中，重新应用时也必须读取最新设置。
    colors = {"accent-color": "pink", "color-scheme": "prefer-light"}
    latest = before_apply | colors
    settings.write(colors)
    assert (win.accent, win.dark) == ("teal", True)
    win.commit(False)
    wait_for(lambda: not win.busy)
    assert win.get_focus() == win.apply_button and not win.dirty
    assert settings.explicit() == latest | {"gtk-theme": theme_name("pink", False, "soft")}
    assert (win.accent, win.dark) == ("pink", False)
    app.get_style_manager().set_color_scheme(Adw.ColorScheme.DEFAULT)
    check_menu()
    assert f'Exec="{win.store.executable}" watch' in win.store.autostart.read_text()
    if shutil.which("desktop-file-validate"):
        subprocess.run(["desktop-file-validate", win.store.autostart], check=True)
    win.go_to(2)
    flush("integrated")
    assert "已应用　Adwaita 柔和" in win.active.get_subtitle()
    check_width(win.restore_button)
    wait_for(lambda: not win._checking)
    win.takeover.set_expanded(True)
    assert win.takeover.get_visible() and "核实" not in win.takeover.get_subtitle()
    assert "已配置" in win.config_count.get_label()
    assert not win.config_checks["qt6"].get_visible()
    assert "重新登录" in (win.takeover_rows["qt6"].get_subtitle() or win.takeover.get_subtitle())
    good = {"config": {"status": "configured"}, "environment": {"status": "configured"}}
    pending = dict(good, environment={"status": "pending"})
    win._show_config(dict.fromkeys(win.takeover_rows, pending))
    assert win.takeover.get_subtitle() == "请重新登录"
    assert all(not row.get_subtitle() for row in win.takeover_rows.values())
    win._show_config(dict.fromkeys(win.takeover_rows, good))
    assert not win.takeover.get_subtitle()
    assert all(not row.get_subtitle() for row in win.takeover_rows.values())
    assert all(icon.get_visible() for icon in win.config_checks.values())
    assert win.config_count.get_label() == "7/7 已配置"
    win._show_config({})
    assert not any(icon.get_visible() for icon in win.config_checks.values())
    win.recheck.emit("clicked")
    assert win._checking
    wait_for(lambda: not win._checking)
    flush("takeover-status")
    win.takeover.set_expanded(False)
    win.apply_button.emit("clicked")
    wait_for(lambda: not win.busy)
    flush("switch")
    dialog = win.get_visible_dialog()
    assert dialog.get_heading() == "切换主题？" and "重新登录" not in dialog.get_body()
    assert "完全退出" in dialog.get_body()
    dialog.close()
    flush()
    # 文件被改动时预检直接停止，不能确认接管。
    environment = win.store.environment
    saved = environment.read_bytes()
    environment.write_bytes(saved + b"# manual\n")
    win.apply_button.emit("clicked")
    wait_for(lambda: not win.busy)
    dialog = win.get_visible_dialog()
    assert "本地改动" in dialog.get_body() and not dialog.has_response("ok")
    flush("takeover-conflict")
    dialog.close()
    environment.write_bytes(saved)
    flush()
    # 恢复不能覆盖手动修改。失败后同一窗口仍可继续编辑草稿、再次恢复。
    environment = win.store.environment
    saved = environment.read_bytes()
    manual = saved + b"# manual\n"
    environment.write_bytes(manual)
    win.library.select("enhanced")
    with patch.object(app, "reload_user_css") as refresh:
        win.commit(True)
        wait_for(lambda: not win.busy)
        refresh.assert_not_called()
    assert environment.read_bytes() == manual and win.store.integrated
    assert win.dirty and win.style_id == "enhanced" and win.restore_button.get_sensitive()
    assert "本地改动" in win.get_visible_dialog().get_body()
    win.get_visible_dialog().close()
    environment.write_bytes(saved)
    flush()
    assert win.restore_button.grab_focus()
    win.restore_button.emit("clicked")
    flush("restore")
    dialog = win.get_visible_dialog()
    assert "首次应用前" in dialog.get_heading()
    assert all(text in dialog.get_body() for text in ("移除桌面集成", "手动更改", "已导入的主题", "重新登录"))
    assert "卸载" not in dialog.get_body()
    confirm(True)
    assert latest == settings.explicit() and not win.store.integrated
    assert win.stack.get_visible_child_name() == "2" and not win.store.css.exists()
    check_menu()
    assert not win.restore_button.get_visible()
    assert app.get_active_window() == win and win.get_visible()
    win.go_to(0)
    flush()
    assert row_height() == standard_height
    # 从原界面明确同意两种样式让位，重新核对，再恢复原登录文件。
    third_party.write_text(updated)
    win.library.select("soft")
    win.apply_button.emit("clicked")
    wait_for(lambda: not win.busy)
    dialog = win.get_visible_dialog()
    assert dialog.get_response_label("ok") == "确认接管"
    assert dialog.get_body().count("清空强制主题") == 1
    dialog.set_close_response("ok")
    dialog.close()
    wait_for(lambda: not win.busy and win.store.integrated and not win._checking)
    record = win.store.state()
    assert record["qt_login"] == "zz-themebridge.conf" and record["gtk_clear_theme"]
    win.go_to(2)
    wait_for(lambda: not win._checking)
    assert (win.takeover_rows["qt6"].get_subtitle() or win.takeover.get_subtitle()) in ("请重新登录", "设置冲突，请重新应用主题")
    win.restore_button.emit("clicked")
    dialog = win.get_visible_dialog()
    dialog.set_close_response("ok")
    dialog.close()
    wait_for(lambda: not win.busy and not win.store.integrated)
    assert third_party.read_text() == updated and latest == settings.explicit()
    assert list(third_party.parent.iterdir()) == [third_party]
    win.go_to(0)
    flush()
    assert win.import_button.grab_focus()
    win.close()
    assert not previews.root.exists()
    print("管理器检查通过，已验证系统配色跟随、窗口按钮原生反馈与用户配色、应用图标、缩略图、取消、回退、缓存、草稿、键盘导航、窄窗、高对比度、预检取消、确认范围复核、逐框架复查、后台应用与恢复、防重复提交和关闭、主线程刷新及菜单入口保留。")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        if os.getenv("TB_SCREENSHOTS"):
            # 截图依赖 X11 窗口 ID。在 Wayland 桌面上也使用 xvfb-run 分配的显示。
            os.environ["GDK_BACKEND"] = "x11"
        os.environ.update(HOME=home, GSETTINGS_BACKEND="memory", GTK_A11Y="none",
                          DBUS_SESSION_BUS_ADDRESS="disabled:", GSK_RENDERER="cairo")
        for name in ("CONFIG", "DATA", "CACHE", "STATE"):
            os.environ[f"XDG_{name}_HOME"] = home + "/" + name.lower()
        for key in ("GTK_MODULES", "GTK_THEME", "QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE",
                    "QT_PLUGIN_PATH", "QML_IMPORT_PATH"):
            os.environ.pop(key, None)
        run()
