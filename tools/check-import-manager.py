#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the manager's import and draft workflow in a private desktop."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def run():
    from themebridge.core import BUNDLE, CATALOG, Desktop, theme_folder
    from themebridge.engines import REGISTRY, available_frameworks
    from themebridge.integration import DesktopIntegration
    from gi.repository import Gio, GLib

    assert Gio.SettingsBackend.get_default().__gtype__.name == "GMemorySettingsBackend"
    assert theme_folder().is_relative_to(Path.home())
    desktop = Desktop()
    desktop.write({"accent-color": "pink"})
    initial = desktop.explicit()
    # GTK 启动前已经有个人相对导入和旧主题。应用时只暂停旧主题，恢复时重新生效。
    store = DesktopIntegration(desktop)
    assert store.css.is_relative_to(Path.home()) and store.data.is_relative_to(Path.home())

    def check_entry():
        links = list((store.data / "themes").glob("ThemeBridge-*"))
        if not store.integrated:
            assert not links and not (store.runtime / "gtk").exists()
            return
        name = desktop.current()["gtk-theme"]
        state = store.state()
        assert state["themes"] == [name]
        link = store.data / "themes" / name
        assert links == [link]
        entries = store.runtime / "gtk"
        assert Path(state["bundle"]) == BUNDLE
        if name.startswith("ThemeBridge-user-"):
            assert not entries.exists()
            assert link.readlink() == store.runtime / "themes" / name
            assert len(list((store.runtime / "themes").glob("*/themebridge.json"))) == 18
        else:
            assert list(entries.iterdir()) == [entries / name]
            assert link.readlink() == entries / name
            for version in ("gtk-3.0", "gtk-4.0"):
                for sheet in ("gtk.css", "gtk-dark.css"):
                    path = BUNDLE / "themes" / name / version / sheet
                    assert path.is_file()
                    assert (link / version / sheet).read_text() == f'@import url("{path.as_uri()}");\n'

    store.css.parent.mkdir(parents=True, exist_ok=True)
    legacy = store.data / "themes/adw-gtk3/gtk-4.0/accent-widgets.css"
    legacy.parent.mkdir(parents=True)
    legacy.write_text("label.tb-test-legacy { color: red; }")
    store.css.with_name("personal.css").write_text("label.tb-test-personal { color: lime; }")
    original_css = f'@import url("personal.css");\n@import url("{legacy.as_uri()}");\n'
    store.css.write_text(original_css)

    from themebridge.gui import Manager
    from gi.repository import Adw, Gtk
    app = Manager()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register()
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    app.activate()
    win = app.get_active_window()
    library = win.library

    def check_imports(*, applied):
        def color(name):
            win.title_bar.add_css_class(name)
            value = win.title_bar.get_color()
            win.title_bar.remove_css_class(name)
            return value.red, value.green, value.blue

        assert color("tb-test-personal") == (0, 1, 0)
        assert color("tb-test-legacy") == (color("tb-test-plain") if applied else (1, 0, 0))

    def wait_for(condition):
        ctx = GLib.MainContext.default()
        deadline = time.monotonic() + 20
        while not condition():
            assert time.monotonic() < deadline, "等待管理器超时"
            ctx.iteration(False)
            time.sleep(.01)

    def choose(path=None):
        # Return the picker's async result without opening a system portal.
        calls = []
        with patch.object(Gtk.FileDialog, "open", lambda *args: calls.append(args)):
            win.import_button.emit("clicked")
        (dialog, parent, _, callback), = calls
        assert parent == win and "tbtheme" in dialog.get_default_filter().get_name()
        with patch.object(Gtk.FileDialog, "open_finish") as finish:
            if path is None:
                finish.side_effect = GLib.Error.new_literal(
                    Gtk.DialogError.quark(), "取消", Gtk.DialogError.DISMISSED)
            else:
                finish.return_value = Gio.File.new_for_path(str(path))
            callback(dialog, None)

    def snapshot():
        wait_for(lambda: not library.thumbnails.source)
        images = library.thumbnails.images
        assert images.keys() == CATALOG.styles.keys()
        assert library.families[library.name][1].shot.get_paintable() is images[win.style_id][0]
        assert library.buttons[win.style_id][1].shot.get_paintable() is images[win.style_id][1]
        return images[win.style_id][0].save_to_png_bytes().get_data()

    def card_positions(entries, parent):
        # 新建的按钮要等 GTK 完成分配后才有实际位置。
        wait_for(lambda: all(button.get_mapped() and button.get_width() > 0
                             for button, _ in entries.values()))
        positions = []
        for button, _ in entries.values():
            ok, bounds = button.compute_bounds(parent)
            assert ok
            positions.append((round(bounds.get_x()), round(bounds.get_y()),
                              round(bounds.get_width()), round(bounds.get_height())))
        return positions

    def columns(grid, maximum):
        # 小屏和高倍缩放下按可用宽度核对换行，单卡也要保留列宽。
        gap = grid.get_column_spacing()
        cell = grid.get_child_at_index(0).measure(Gtk.Orientation.HORIZONTAL, -1).natural
        return max(1, min(maximum, (grid.get_width() + gap) // (cell + gap)))

    sample = ROOT / "examples/harbor.tbtheme"
    paper = ROOT / "examples/paper.tbtheme"
    first, second = "user-harbor-daybreak", "user-harbor-swell"
    library.select("soft")
    desktop.write({"accent-color": "teal"})
    wait_for(lambda: win.accent == "teal")
    assert win.style_id == "soft" and win.dirty
    adwaita, = card_positions(library.families, library)
    first_column, first_row, theme_width, theme_height = adwaita
    variants = card_positions(library.buttons, library.cards)
    count = columns(library.cards, 3)
    assert len({x for x, *_ in variants}) == count, variants
    assert len({y for _, y, *_ in variants}) == (len(variants) + count - 1) // count, variants
    only_theme = library.families["Adwaita"][0]
    assert win.import_button.grab_focus()
    assert library.gallery.child_focus(Gtk.DirectionType.TAB_FORWARD)
    assert win.get_focus() == only_theme
    only_theme.emit("clicked")
    assert only_theme.get_active() and win.style_id == "soft"
    choose()
    assert win.get_visible_dialog() is None and not theme_folder().exists()
    invalid = Path.home() / "invalid.tbtheme"
    old = json.loads(sample.read_text())
    old["version"] = 1
    old["palette"] = old.pop("defaults")["palette"]
    raw = json.dumps(old).encode()
    invalid.write_bytes(raw)
    choose(invalid)
    error = win.get_visible_dialog()
    assert "version 不受支持" in error.get_body()
    error.close()
    wait_for(lambda: win.get_visible_dialog() is None)
    assert invalid.read_bytes() == raw and not theme_folder().exists() and win.style_id == "soft"
    broken = json.loads(sample.read_text())
    broken["variants"]["swell"]["metrics"]["radius"] = 16.0
    invalid.write_text(json.dumps(broken))
    choose(invalid)
    error = win.get_visible_dialog()
    assert error.get_heading() == "操作未完成"
    assert "variants.swell.metrics.radius" in error.get_body()
    error.close()
    wait_for(lambda: win.get_visible_dialog() is None)
    assert win.style_id == "soft" and not theme_folder().exists()
    previous = library.thumbnails
    choose(sample)
    assert not previous.root.exists() and not previous.source
    assert win.style_id == first and library.name == "海港"
    assert list(library.buttons) == [first, second]
    assert win.accent == "teal" and win.fixed == "#006d70"
    assert "固定配色" in library.summary.get_label()
    available = available_frameworks(BUNDLE)
    qml = [REGISTRY[key].name for key in available if REGISTRY[key].preview == "quick"] if shutil.which("qml6") else []
    assert all(win.files[key].get_label() == "就绪" for key in available)
    assert not win.file_details.get_expanded()
    with patch("themebridge.gui.supports_imports", return_value=False):
        win.refresh()
        assert win.file_details.get_expanded()
        assert win.file_summary.get_label() == "需更新引擎"
        assert all(win.files[key].get_label() == "需更新引擎" for key in available)
    win.file_details.set_expanded(False)
    win.refresh()
    assert not win.file_details.get_expanded()
    assert all(win.files[key].get_label() == "就绪" for key in available)
    light = snapshot()
    themes = card_positions(library.families, library)
    assert themes[0] == adwaita, (adwaita, themes)
    x, y, width, height = themes[1]
    assert height == theme_height, themes
    assert abs(width - theme_width) <= 1, themes
    if columns(library.gallery, 2) == 2:
        assert abs(x - first_column) >= width and y == first_row, themes
    else:
        assert x == first_column and y >= first_row + theme_height, themes
    assert card_positions(library.buttons, library.cards) == variants[:2]
    # 导入后，方向键只移动焦点，激活卡片才会更改预览。
    assert win.get_focus() == library.families["海港"][0]
    library.gallery.emit("move-cursor", Gtk.MovementStep.VISUAL_POSITIONS, -1, False, False)
    assert win.get_focus() == library.families["Adwaita"][0] and win.style_id == first
    library.gallery.emit("move-cursor", Gtk.MovementStep.VISUAL_POSITIONS, 1, False, False)
    assert win.get_focus() == library.families["海港"][0]
    library.next.emit("activated")
    assert win.stack.get_visible_child_name() == "1" and "海港 晨潮" in win.badge.get_label()
    desktop.write({"color-scheme": "prefer-dark"})
    wait_for(lambda: win.dark)
    assert win.style_id == first and win.dirty and win.fixed == "#087f81" and snapshot() != light
    assert "固定配色" in win.badge.get_label() and "深色" in win.badge.get_label()
    win.go_to(0)
    library.buttons[second][0].set_active(True)
    assert win.import_button.grab_focus()
    assert library.cards.child_focus(Gtk.DirectionType.TAB_FORWARD)
    choose(paper)
    assert list(library.families) == ["Adwaita", "海港", "纸墨"]
    assert win.style_id == "user-paper-reading" and win.dark
    snapshot()
    three = card_positions(library.families, library)
    assert three[:2] == themes, (themes, three)
    x, y, width, height = three[2]
    assert x == first_column and y > first_row and (width, height) == (theme_width, theme_height), three
    assert card_positions(library.buttons, library.cards) == variants[:1]
    library.families["Adwaita"][0].set_active(True)
    assert win.style_id == "soft" and not win.fixed and win.accent == "teal"
    assert "青色" in library.summary.get_label()
    library.families["海港"][0].set_active(True)
    assert win.style_id == second and win.dark
    assert card_positions(library.buttons, library.cards) == variants[:2]
    assert library.cards.child_focus(Gtk.DirectionType.TAB_BACKWARD)
    assert win.get_focus() == library.buttons[second][0]
    library.cards.emit("move-cursor", Gtk.MovementStep.VISUAL_POSITIONS, -1, False, False)
    assert win.get_focus() == library.buttons[first][0] and win.style_id == second
    # 让后面的跨进程导入仍能验证管理器发现新主题。
    (theme_folder() / "paper.tbtheme").unlink()
    choose(sample)
    assert list(library.families) == ["Adwaita", "海港"]
    conflict = json.loads(sample.read_text())
    conflict["name"] = "重名"
    invalid.write_text(json.dumps(conflict))
    choose(invalid)
    error = win.get_visible_dialog()
    assert "已存在" in error.get_body() and win.style_id == first
    error.close()
    wait_for(lambda: win.get_visible_dialog() is None)
    assert desktop.explicit() == initial | {"accent-color": "teal", "color-scheme": "prefer-dark"}
    assert not win.store.integrated
    assert win.active.get_subtitle() == "未应用" and not win.theme_warning.get_revealed()
    check_entry()
    check_imports(applied=False)
    win.apply_button.emit("clicked")
    wait_for(lambda: not win.busy)
    dialog = win.get_visible_dialog()
    assert dialog.get_default_response() == "cancel" and "海港 晨潮" in dialog.get_body()
    assert "重新登录" in dialog.get_body()
    # 确认期间系统切回浅色和粉色，不能用旧预览的配色覆盖系统设置。
    desktop.write(initial)
    dialog.set_close_response("ok")
    with patch("themebridge.gui.start_watcher") as start:
        dialog.close()
        wait_for(lambda: not win.busy and win.get_visible_dialog() not in (None, dialog))
        assert not win.store.integrated
        start.assert_not_called()
        changed = win.get_visible_dialog()
        assert "重新确认" in changed.get_heading() and "海港 晨潮" in changed.get_body()
        changed.set_close_response("ok")
        changed.close()
        wait_for(lambda: win.get_visible_dialog() is None and not win.busy)
        start.assert_called_once_with(win.store)
    assert win.store.integrated and win.style_id == first and win.fixed == "#006d70"
    assert desktop.explicit() == initial | {"gtk-theme": "ThemeBridge-user-harbor-daybreak-pink"}
    check_entry()
    check_imports(applied=True)
    assert win.store.autostart.is_file()
    assert not list((win.store.data / "applications").glob("*.desktop"))
    wait_for(lambda: not win._checking)
    assert win.active.get_subtitle().startswith("已应用") and not win.theme_warning.get_revealed()
    # 修改草稿不重新检查，进入桌面集成时仍按已应用的主题检查。
    library.select("soft")
    assert not win._checking

    def row_titles(widget):
        if isinstance(widget, Adw.ActionRow):
            yield widget.get_title()
        for child in widget:
            yield from row_titles(child)

    def shot(label):
        if not os.getenv("TB_SCREENSHOTS"):
            return
        from gi.repository import GdkX11
        deadline = time.monotonic() + .25
        wait_for(lambda: time.monotonic() >= deadline)
        dest = Path(os.environ["TB_SCREENSHOTS"])
        dest.mkdir(exist_ok=True, parents=True)
        xid = GdkX11.X11Surface.get_xid(win.get_surface())
        subprocess.run(["import", "-window", str(xid), str(dest / f"{label}.png")], check=True)

    # 仅在临时主题目录中制造三种故障，检查诊断能区分各个引擎并且不修复文件。
    deployed = win.store.runtime / "themes" / desktop.current()["gtk-theme"]
    assert deployed.resolve().is_relative_to(Path.home())
    profile = win.store.marker
    gtk3 = deployed / "gtk-3.0/gtk.css"
    gtk4 = deployed / "gtk-4.0/gtk.css"
    saved = {path: path.read_bytes() for path in (profile, gtk3, gtk4)}
    try:
        record = json.loads(saved[profile])
        del record["selection"]
        missing = json.dumps(record)
        profile.write_text(missing)
        gtk3.unlink()
        gtk4.write_text("{")
        win.go_to(2)
        assert "主题诊断" not in row_titles(win.stack.get_visible_child())
        wait_for(lambda: not win._checking)
        warning = win.theme_warning
        assert warning.get_revealed() and warning.get_button_label() == "查看详情"
        assert win.active.get_subtitle().startswith("加载异常")
        assert win.get_visible_dialog() is None and win.style_id == "soft" and win.dirty
        shot("warning")
        win.set_default_size(340, 690)
        app.get_style_manager().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        wait_for(lambda: win.split.get_collapsed() and win.get_width() <= 340
                 and warning.get_mapped() and 0 < warning.get_width() <= 340)
        win.set_focus_visible(True)
        assert win.apply_button.grab_focus()
        assert warning.child_focus(Gtk.DirectionType.TAB_FORWARD) and win.get_focus().is_ancestor(warning)
        shot("warning-narrow")
        assert win.get_focus().activate()
        wait_for(lambda: win.get_visible_dialog() is not None)
        report = win.get_visible_dialog()
        assert report.get_heading() == warning.get_title()
        assert "海港 晨潮" in report.get_body() and "柔和" not in report.get_body()
        body = report.get_extra_child().get_text()
        assert "Qt 5/6 Widgets　回退到“Adwaita 标准”，已应用记录缺少变体或绘制参数" in body, body
        for name in qml:
            assert f"{name}　回退到“Adwaita 标准”，已应用记录缺少变体或绘制参数" in body, body
        assert "GTK 3　回退到系统 Adwaita" in body and "GTK 4　样式表不完整" in body, body
        assert profile.read_text() == missing and not gtk3.exists() and gtk4.read_text() == "{"
        shot("details-narrow")
    finally:
        for path, data in saved.items():
            path.write_bytes(data)
    def retry(dialog):
        assert dialog.get_response_label("retry") == "重新检查"
        dialog.set_close_response("retry")
        dialog.close()
        wait_for(lambda: win.get_visible_dialog() is None and not win._checking)

    # GTK 已恢复，Qt 仍有无效字段。复查须只显示当前错误并保留未应用的草稿。
    damaged = json.loads(saved[profile])
    damaged["selection"]["profile"]["mix"]["hover"] = True
    try:
        profile.write_text(json.dumps(damaged))
        retry(report)
        assert warning.get_revealed() and win.style_id == "soft" and win.dirty
        warning.emit("button-clicked")
        wait_for(lambda: win.get_visible_dialog() is not None)
        report = win.get_visible_dialog()
        body = report.get_extra_child().get_text()
        assert "请检查字段 mix.hover" in body and "已应用记录缺少变体或绘制参数" not in body, body
        assert "GTK 3" not in body and "GTK 4" not in body, body
        shot("field-narrow")
    finally:
        profile.write_bytes(saved[profile])
    retry(report)
    assert not warning.get_revealed() and win.style_id == "soft" and win.dirty
    assert win.active.get_subtitle().startswith("已应用")
    engines = ["Qt 5/6 Widgets", "GTK 3", "GTK 4", *qml]
    for engine in engines:
        assert f"{engine}　已加载“海港 晨潮”" in win._theme_report.details, win._theme_report.details
    shot("repaired-narrow")
    # 旧检查结束前切换到高对比度，不能让过期结果重新显示。
    with patch("themebridge.diagnostics.check_theme") as check:
        check.return_value.problems = "过期结果"
        win.go_to(2)
        assert win._checking
        desktop.a11y.set_boolean("high-contrast", True)
        win.update_status()
        wait_for(lambda: not win._checking)
        assert not warning.get_revealed() and not win.apply_button.get_sensitive()
        check.assert_called_once()
        desktop.write({"gtk-theme": initial["gtk-theme"]})
        desktop.a11y.set_boolean("high-contrast", False)
        wait_for(lambda: win.apply_button.get_sensitive())
        assert "海港 晨潮" in win.active.get_subtitle() and not warning.get_revealed()
        assert "当前使用其他 GTK 主题" in win.active.get_subtitle()
        assert "暂停" in win.active.get_subtitle()
        check.assert_called_once()
    win.set_default_size(930, 730)
    app.get_style_manager().set_color_scheme(Adw.ColorScheme.DEFAULT)
    win.go_to(0)
    win.commit(True)
    wait_for(lambda: not win.busy)
    assert initial == desktop.explicit() and not win.store.integrated
    check_entry()
    check_imports(applied=False)
    assert store.css.read_text() == original_css
    assert not list((win.store.data / "applications").glob("*.desktop"))
    assert app.get_active_window() == win and win.get_visible()

    # A second import also drops stale family choices and supports a single variant.
    (theme_folder() / "harbor.tbtheme").unlink()
    data = json.loads(sample.read_text())
    data.update(id="tide", name="潮汐 <&>", variants={"one": {"name": "单色"}})
    for colors in data["defaults"]["palette"].values():
        del colors["accent"], colors["ink"]
    custom = Path.home() / "tide.tbtheme"
    custom.write_text(json.dumps(data))
    choose(custom)
    assert "海港" not in library.memory and not win.fixed
    button = library.buttons["user-tide-one"][0]
    button.emit("clicked")
    assert button.get_active() and "潮汐 <&> 单色" in win.badge.get_label()
    win.reset.emit("clicked")
    assert win.style_id == "standard" and not win.dirty and initial == desktop.explicit()
    # 单独设置 GTK 主题名不会发布新选择。旧记录仍可按已保存的风格撤销草稿。
    desktop.write({"gtk-theme": "ThemeBridge-pink"})
    wait_for(lambda: "ThemeBridge-pink" in win.gnome.get_subtitle())
    assert win.style_id == "standard" and not store.integrated
    desktop.write(initial)
    store.apply(style="enhanced")
    check_entry()
    record = store.state()
    del record["selection"]
    store.marker.write_text(json.dumps(record))
    app.activate()
    wait_for(lambda: win.style_id == "enhanced")
    assert "Adwaita 染色" in win.badge.get_label() and not win.dirty
    library.select("standard")
    assert win.dirty
    win.reset.emit("clicked")
    assert win.style_id == "enhanced" and not win.dirty
    store.restore()
    check_entry()
    desktop.write({"gtk-theme": "ThemeBridge-user-missing-one-pink"})
    wait_for(lambda: win.style_id == "standard")
    assert not win.dirty and desktop.current()["gtk-theme"] == "ThemeBridge-user-missing-one-pink"
    # 子进程发布新主题。内存后端不能跨进程共享，手动送达对应的设置变更。
    subprocess.run([ROOT / "bin/themebridge", "import", paper], check=True)
    desktop.write({"accent-color": None})
    subprocess.run([ROOT / "bin/themebridge", "apply", "--style", "user-paper-reading"], check=True)
    desktop.write({"gtk-theme": store.state()["last"]["gtk-theme"]})
    wait_for(lambda: win.style_id == "user-paper-reading")
    assert library.name == "纸墨" and not win.fixed and not win.dirty
    check_entry()
    snapshot()
    store.restore()
    check_entry()
    desktop.write(initial)
    # 退出前让最后一轮后台诊断回到主线程，避免与 GTK 销毁窗口并发。
    wait_for(lambda: win.style_id == "standard" and not win._checking)
    win.close()
    assert not library.thumbnails.root.exists()
    print("导入检查通过，已验证主题与变体布局、取消、错误、重复、变体记忆、明暗预览、两类强调色、异常提示和复查、应用与恢复。")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        os.environ.update(HOME=home, GSETTINGS_BACKEND="memory", GTK_A11Y="none",
                          DBUS_SESSION_BUS_ADDRESS="disabled:", GSK_RENDERER="cairo")
        for name in ("CONFIG", "DATA", "CACHE", "STATE"):
            os.environ[f"XDG_{name}_HOME"] = home + "/" + name.lower()
        for key in ("GTK_MODULES", "GTK_THEME", "QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE",
                    "QT_PLUGIN_PATH", "QML_IMPORT_PATH"):
            os.environ.pop(key, None)
        run()
