#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离的 GTK 会话中检查管理器重新激活及其他进程部署后的外观。"""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def run():
    from themebridge.core import BUNDLE, Desktop, ROOT, THEMES, import_theme, theme_folder, theme_name
    from themebridge.integration import DesktopIntegration
    from themebridge.gui import Gio, GLib, Gtk, Manager

    assert Gio.SettingsBackend.get_default().__gtype__.name == "GMemorySettingsBackend"
    other = DesktopIntegration(Desktop())
    assert other.config.is_relative_to(Path.home()) and other.data.is_relative_to(Path.home())
    personal = import_theme(ROOT / "examples/harbor.tbtheme")
    other.apply("pink", "prefer-light", auto=False, style="standard")
    app = Manager()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register()
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    app.activate()
    win = app.get_active_window()
    assert app.user_css is not None

    def wait(condition):
        context = GLib.MainContext.default()
        deadline = time.monotonic() + 30
        while not condition():
            assert time.monotonic() < deadline, (win.style_id, win.accent, win.scheme, win.dirty)
            context.iteration(False)
            time.sleep(.002)

    def height():
        return win.library.next.measure(Gtk.Orientation.VERTICAL, -1).minimum

    def check_entry(name):
        link = other.data / "themes" / name
        assert list(link.parent.glob("ThemeBridge-*")) == [link]
        state = other.state()
        assert state["themes"] == [name] and state["last"]["gtk-theme"] == name
        entries = other.runtime / "gtk"
        assert Path(state["bundle"]) == BUNDLE
        if name.startswith("ThemeBridge-user-"):
            assert not entries.exists()
            assert link.readlink() == other.runtime / "themes" / name
            assert len(list((other.runtime / "themes").glob("*/themebridge.json"))) == 18
        else:
            assert list(entries.iterdir()) == [entries / name]
            assert link.readlink() == entries / name
            for version in ("gtk-3.0", "gtk-4.0"):
                for sheet in ("gtk.css", "gtk-dark.css"):
                    path = BUNDLE / "themes" / name / version / sheet
                    assert path.is_file()
                    assert (link / version / sheet).read_text() == f'@import url("{path.as_uri()}");\n'

    def check_import():
        check_entry(other.desktop.current()["gtk-theme"])
        expected = Gtk.CssProvider()
        expected.load_from_path(str(other.css))
        assert app.user_css.to_string() == expected.to_string()

    wait(lambda: win.get_mapped() and not win._checking)
    normal = height()
    assert win.style_id == "standard" and not win.dirty
    check_entry(theme_name("pink", False, "standard"))
    # 先让外部部署完成，在处理排队的 GSettings 通知之前重新激活。
    other.apply("teal", "prefer-dark", auto=True, style="soft")
    app.activate()
    assert app.get_active_window() == win
    assert (win.style_id, win.accent, win.dark, win.dirty) == ("soft", "teal", True, False)
    wait(lambda: height() == normal + 6 and not win._checking)
    check_import()
    with patch.object(app, "reload_user_css", wraps=app.reload_user_css) as reload_css:
        app.activate()
        reload_css.assert_not_called()

    # 外部选择另一个内置名称不会发布新变体。随后显式应用同名主题，可能没有新的设置通知。
    previous = other.marker.read_bytes(), other.css.read_bytes()
    other.desktop.write({"gtk-theme": theme_name("teal", True, "enhanced")})
    wait(lambda: "ThemeBridge-teal-dark" in win.gnome.get_subtitle())
    assert win.style_id == "soft" and "Adwaita 柔和" in win.active.get_subtitle()
    assert "已暂停跟随系统配色" in win.active.get_subtitle()
    assert not other.sync()
    assert previous == (other.marker.read_bytes(), other.css.read_bytes())
    check_entry(theme_name("teal", True, "soft"))
    other.apply(auto=False, style="enhanced")
    app.activate()
    wait(lambda: win.style_id == "enhanced" and height() == normal and not win._checking)
    check_import()

    # 外部明确关闭跟随后，管理器只在用户再次应用时恢复默认跟随。
    assert not other.autostart.exists() and not other.state()["auto"]
    assert "GTK 主题不跟随系统配色" in win.active.get_subtitle()
    other.desktop.write({"gtk-theme": "Other"})
    wait(lambda: "当前使用其他 GTK 主题" in win.active.get_subtitle())
    assert "暂停" not in win.active.get_subtitle()
    win.commit(False)
    wait(lambda: not win.busy and not win._checking)
    assert other.autostart.is_file() and other.state()["auto"]
    win.library.select("standard")
    assert win.dirty
    other.desktop.write({"accent-color": "green"})
    assert other.sync(automatic=True)
    wait(lambda: win.accent == "green" and "ThemeBridge-green-dark" in win.gnome.get_subtitle())
    assert win.style_id == "standard" and win.dirty
    check_entry(theme_name("green", True, "enhanced"))

    # 保留未应用的变体，但配色和窗口样式要跟上最新部署。
    other.apply("pink", "prefer-light", auto=False, style="soft")
    app.activate()
    wait(lambda: height() == normal + 6 and "ThemeBridge-soft-pink" in win.gnome.get_subtitle())
    assert win.dirty and (win.style_id, win.accent, win.dark) == ("standard", "pink", False)
    assert win.library.thumbnails.key == ("pink", False)
    win.reload()
    assert not win.dirty and (win.style_id, win.accent, win.dark) == ("soft", "pink", False)
    other.apply(auto=True, style=personal)
    app.activate()
    assert win.library.name == "海港" and win.style_id == personal
    assert "海港 晨潮" in win.active.get_subtitle() and win.fixed == "#006d70"
    check_entry(theme_name("pink", False, personal))
    marker = other.marker.read_bytes()
    win.library.select("enhanced")
    win.go_to(2)
    assert "海港 晨潮" in win.active.get_subtitle() and "Adwaita 染色" in win.badge.get_label()
    assert "GTK 主题" not in win.active.get_subtitle()
    win.confirm_apply()
    dialog = win.get_visible_dialog()
    assert dialog.get_close_response() == "cancel"
    dialog.close()
    wait(lambda: win.get_visible_dialog() is None)
    other.desktop.write({"gtk-theme": "Other", "color-scheme": "prefer-dark"})
    assert not other.sync()
    app.activate()
    assert win.style_id == "enhanced" and win.dirty and win.dark
    status = win.active.get_subtitle()
    assert "上次应用　海港 晨潮" in status and "已暂停跟随系统配色" in status
    assert "染色" not in status
    assert other.marker.read_bytes() == marker
    check_entry(theme_name("pink", False, personal))
    win.reload()
    assert win.style_id == personal and win.dark and win.fixed == "#087f81" and not win.dirty
    other.apply(style=personal, auto=False)
    saved = theme_folder() / "harbor.tbtheme"
    saved.write_text(saved.read_text().replace("海港", "新港"))
    app.activate()
    assert win.library.name == "新港" and win.style_id == personal
    check_import()
    # 旧版公开内置主题和当前个人变体的全部配色。迁移提示不能隐藏恢复入口或丢失选择。
    state = other.state()
    for folder in [*(BUNDLE / "themes" / name for name in THEMES), *(other.runtime / "themes").iterdir()]:
        if folder.name not in state["themes"]:
            (other.data / "themes" / folder.name).symlink_to(folder)
            state["themes"].append(folder.name)
    assert len(state["themes"]) == 72
    other.marker.write_text(json.dumps(state))
    app.activate()
    assert win.restore_button.get_visible() and "新港 晨潮" in win.active.get_subtitle()
    assert "themebridge migrate" in win.active.get_subtitle()
    assert other.migrate() and not other.migrate()
    app.activate()
    assert "themebridge migrate" not in win.active.get_subtitle() and win.style_id == personal
    check_import()
    other.restore()
    app.activate()
    wait(lambda: height() == normal and not win._checking)
    assert not other.css.exists() and not app.user_css.to_string()
    assert not win.store.integrated and not win.dirty
    assert not list((other.data / "themes").glob("ThemeBridge-*"))
    assert not (other.runtime / "gtk").exists()
    win.close()
    print("管理器重新激活、外部换主题暂停同步、同名应用、保留草稿与恢复通过")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        os.environ.update(HOME=home, GSETTINGS_BACKEND="memory", GTK_A11Y="none",
                          DBUS_SESSION_BUS_ADDRESS="disabled:", GSK_RENDERER="cairo")
        for name in ("CONFIG", "DATA", "CACHE", "STATE"):
            os.environ[f"XDG_{name}_HOME"] = home + "/" + name.lower()
        for key in ("GTK_MODULES", "GTK_THEME"):
            os.environ.pop(key, None)
        run()
