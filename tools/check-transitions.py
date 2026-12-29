#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离的桌面反复切换变体，对照管理器、独立命令和真实控件加载结果。"""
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


def check(home):
    from themebridge import core, theme_cache
    from themebridge.engines import REGISTRY, available_frameworks
    from themebridge.gui import Gio, GLib, Gtk, Manager

    app = Manager()
    store = app.store
    assert Gio.SettingsBackend.get_default().__gtype__.name == "GKeyfileSettingsBackend"
    assert store.config == home / "config" and store.data == home / "data"
    store.desktop.write({"gtk-theme": "Original", "accent-color": "pink", "color-scheme": "prefer-light"})
    initial = store.desktop.explicit()
    harbor = core.import_theme(ROOT / "examples/harbor.tbtheme")
    saved = core.theme_folder() / "harbor.tbtheme"
    original = saved.read_bytes()
    store.apply(style="standard")
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register()
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    app.activate()
    win = app.get_active_window()
    context = GLib.MainContext.default()

    def command(*args):
        return subprocess.check_output([store.executable, *args], text=True, timeout=60)

    def wait(condition):
        deadline = time.monotonic() + 60
        while not condition():
            dialog = win.get_visible_dialog()
            if dialog and dialog.get_heading() == "操作未完成":
                raise RuntimeError(dialog.get_body())
            if time.monotonic() > deadline:
                raise TimeoutError((win.style_id, win.busy, win.dirty, win.active.get_subtitle()))
            context.iteration(False)
            time.sleep(.003)

    def ready():
        return (win.get_mapped() and not win.busy and not win._checking
                and not win.get_visible_dialog() and not win.library.thumbnails.source)

    def respond(confirm):
        win.apply_button.emit("clicked")
        wait(lambda: win.get_visible_dialog() is not None)
        dialog = win.get_visible_dialog()
        assert dialog.get_heading() == "切换主题？"
        if confirm:
            dialog.set_close_response("ok")
        dialog.close()
        wait(ready)

    def check_entry(name):
        link = store.data / "themes" / name
        assert list(link.parent.glob("ThemeBridge-*")) == [link]
        state = store.state()
        assert state["themes"] == [name] and state["last"] == {"gtk-theme": name}
        assert store.autostart.is_file()
        entries = store.runtime / "gtk"
        assert Path(state["bundle"]) == core.BUNDLE
        if name.startswith("ThemeBridge-user-"):
            assert not entries.exists()
            assert link.readlink() == store.runtime / "themes" / name
            assert len(list((store.runtime / "themes").glob("*/themebridge.json"))) == 18
        else:
            assert list(entries.iterdir()) == [entries / name]
            assert link.readlink() == entries / name
            for version in ("gtk-3.0", "gtk-4.0"):
                for sheet in ("gtk.css", "gtk-dark.css"):
                    path = core.BUNDLE / "themes" / name / version / sheet
                    assert path.is_file()
                    assert (link / version / sheet).read_text() == f'@import url("{path.as_uri()}");\n'
        return state

    def inspect(style, accent="pink", dark=False):
        wait(ready)
        title = core.STYLES[style]["name"]
        status = command("status")
        assert "已应用　" + title in win.active.get_subtitle(), win.active.get_subtitle()
        assert "已应用　" + title in status.splitlines(), status
        engines = ["GTK 3", "GTK 4", "Qt 5/6 Widgets"]
        if shutil.which("qml6"):
            engines.extend(REGISTRY[key].name for key in available_frameworks(core.BUNDLE)
                           if REGISTRY[key].preview == "quick")
        for engine in engines:
            assert f"{engine}　已加载“{title}”" in status, status
        target = core.theme_name(accent, dark, style)
        assert "GTK " + target in status.splitlines(), status
        assert store.desktop.current()["gtk-theme"] == target
        state = check_entry(target)
        assert state["before"] == initial and state["selection"] == core.CATALOG.selection(style)
        assert not win.theme_warning.get_revealed()
        provider = Gtk.CssProvider()
        provider.load_from_path(str(store.css))
        assert app.user_css.to_string() == provider.to_string()
        print("已核对", title, target, flush=True)

    wait(ready)
    inspect("standard")
    # 独立检查能加载时，仍须报告启动环境被其他样式覆盖。
    with patch.dict(os.environ, QT_STYLE_OVERRIDE="Fusion", QT_QUICK_CONTROLS_STYLE="Basic"):
        win.update_status(recheck=True)
        wait(ready)
        assert win.theme_warning.get_revealed()
        assert "QT_QUICK_CONTROLS_STYLE" in win._theme_report.problems
        assert "themebridge run" in win._theme_report.problems
        assert "Qt 5/6 Widgets　已加载" in win._theme_report.details
    win.update_status(recheck=True)
    wait(ready)
    assert not win.theme_warning.get_revealed()
    take = theme_cache.take
    hits = []

    def reuse(*args, **kwargs):
        result = take(*args, **kwargs)
        hits.append(result is not None)
        return result

    with patch.object(theme_cache, "take", side_effect=reuse):
        for cycle in range(2):
            for style in ("soft", "enhanced", "standard", harbor, "standard"):
                win.library.select(style)
                assert win.style_id == style and win.dirty
                wait(ready)
                respond(True)
                assert not win.dirty and win.style_id == style
                assert "未更改" in command("sync")
                inspect(style)
                if style == harbor:
                    assert hits == [False, True][:cycle + 1], hits
                    if not cycle:
                        first = store.state()["resources"]
                    else:
                        assert store.state()["resources"] == first

    # 跨进程复用缓存，确认取消切换后未发布草稿。
    command("apply", "--style", harbor)
    wait(lambda: store.desktop.current()["gtk-theme"] == core.theme_name("pink", False, harbor))
    app.activate()
    wait(lambda: win.style_id == harbor and ready())
    inspect(harbor)
    before = store.marker.read_bytes()
    win.library.select("soft")
    respond(False)
    assert win.dirty and store.marker.read_bytes() == before
    check_entry(core.theme_name("pink", False, harbor))
    cache = home / "cache/themebridge"
    if cache.exists():
        shutil.rmtree(cache)
    store.desktop.write({"accent-color": "green", "color-scheme": "prefer-dark"})
    assert "已更新" in command("sync")
    target = core.theme_name("green", True, harbor)
    wait(lambda: store.desktop.current()["gtk-theme"] == target)
    app.activate()
    assert app.get_active_window() is win and win.dirty and win.style_id == "soft"
    inspect(harbor, "green", True)
    win.reload()
    assert not win.dirty and win.style_id == harbor and win.dark and win.fixed
    command("restore")
    wait(lambda: store.desktop.current()["gtk-theme"] == "Original")
    app.activate()
    wait(ready)
    assert not store.integrated and store.state() is None and not store.autostart.exists()
    assert not list((store.data / "themes").glob("ThemeBridge-*"))
    assert not (store.runtime / "gtk").exists()
    assert store.desktop.explicit() == initial | {"accent-color": "green", "color-scheme": "prefer-dark"}
    assert saved.read_bytes() == original
    assert not win.dirty and win.style_id == "standard"
    win.close()
    print("单入口切换、取消、缓存复用与清理、重新激活、外部同步和恢复通过")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(HOME=tmp, GSETTINGS_BACKEND="keyfile", GTK_A11Y="none",
                          DBUS_SESSION_BUS_ADDRESS="disabled:", GSK_RENDERER="cairo")
        for key in ("GTK_THEME", "GTK_MODULES", "GTK3_MODULES", "QT_STYLE_OVERRIDE",
                    "QT_QUICK_CONTROLS_STYLE", "QT_PLUGIN_PATH", "QML_IMPORT_PATH"):
            os.environ.pop(key, None)
        for name in ("CONFIG", "DATA", "CACHE", "STATE"):
            os.environ[f"XDG_{name}_HOME"] = tmp + "/" + name.lower()
        check(Path(tmp))
