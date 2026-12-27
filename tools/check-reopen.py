#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离的 GTK 会话中检查管理器重新激活及其他进程部署后的外观。"""
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def run():
    from themebridge.core import Desktop, ROOT, import_theme, theme_folder, theme_name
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

    def check_import():
        expected = Gtk.CssProvider()
        expected.load_from_path(str(other.css))
        assert app.user_css.to_string() == expected.to_string()

    wait(lambda: win.get_mapped() and not win._checking)
    normal = height()
    assert win.style_id == "standard" and not win.dirty
    # 先让外部部署完成，在处理排队的 GSettings 通知之前重新激活。
    other.apply("teal", "prefer-dark", auto=False, style="soft")
    app.activate()
    assert app.get_active_window() == win
    assert (win.style_id, win.accent, win.dark, win.dirty) == ("soft", "teal", True, False)
    wait(lambda: height() == normal + 6 and not win._checking)
    check_import()
    with patch.object(app, "reload_user_css", wraps=app.reload_user_css) as reload_css:
        app.activate()
        reload_css.assert_not_called()

    # 外部先改主题名，稍后同步才会改用户样式。第二步没有新的设置通知。
    other.desktop.write({"gtk-theme": theme_name("teal", True, "enhanced")})
    wait(lambda: "ThemeBridge-teal-dark" in win.gnome.get_subtitle())
    assert win.style_id == "soft" and "Adwaita 柔和" in win.active.get_subtitle()
    assert other.sync()
    wait(lambda: win.style_id == "enhanced" and height() == normal and not win._checking)
    check_import()

    # 脏草稿保留，窗口本身、桌面状态和恢复操作仍要反映最新部署。
    win.library.select("standard")
    assert win.dirty
    other.apply("pink", "prefer-light", auto=False, style="soft")
    app.activate()
    wait(lambda: height() == normal + 6 and "ThemeBridge-soft-pink" in win.gnome.get_subtitle())
    assert win.dirty and (win.style_id, win.accent, win.dark) == ("standard", "teal", True)
    win.reload()
    assert not win.dirty and (win.style_id, win.accent, win.dark) == ("soft", "pink", False)
    other.apply(auto=False, style=personal)
    app.activate()
    assert win.library.name == "海港" and win.style_id == personal
    assert "海港 晨潮" in win.active.get_subtitle() and win.fixed == "#006d70"
    marker = other.marker.read_bytes()
    win.library.select("enhanced")
    win.confirm_apply()
    dialog = win.get_visible_dialog()
    assert dialog.get_close_response() == "cancel"
    dialog.close()
    wait(lambda: win.get_visible_dialog() is None)
    other.desktop.write({"gtk-theme": "Other", "color-scheme": "prefer-dark"})
    assert not other.sync()
    app.activate()
    assert win.style_id == "enhanced" and win.dirty and not win.dark
    status = win.active.get_subtitle()
    assert "海港 晨潮" in status and "GTK 同步已暂停" in status
    assert other.marker.read_bytes() == marker
    win.reload()
    assert win.style_id == personal and win.dark and win.fixed == "#087f81" and not win.dirty
    other.apply(style=personal, auto=False)
    saved = theme_folder() / "harbor.tbtheme"
    saved.write_text(saved.read_text().replace("海港", "新港"))
    app.activate()
    assert win.library.name == "新港" and win.style_id == personal
    check_import()
    other.restore()
    app.activate()
    wait(lambda: height() == normal and not win._checking)
    assert not other.css.exists() and not app.user_css.to_string()
    assert not win.store.integrated and not win.dirty
    win.close()
    print("管理器重新激活、延迟同步、保留草稿与外部恢复通过")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        os.environ.update(HOME=home, GSETTINGS_BACKEND="memory", GTK_A11Y="none",
                          DBUS_SESSION_BUS_ADDRESS="disabled:", GSK_RENDERER="cairo")
        for name in ("CONFIG", "DATA", "CACHE", "STATE"):
            os.environ[f"XDG_{name}_HOME"] = home + "/" + name.lower()
        for key in ("GTK_MODULES", "GTK_THEME"):
            os.environ.pop(key, None)
        run()
