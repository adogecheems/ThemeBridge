#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""在私有显示和共享的临时键文件中核对管理器、命令行及配色同步。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def check():
    from gi.repository import Gio, GLib
    from themebridge import core, gtk_login
    from themebridge.gui import Manager, Gtk
    from themebridge.gtk_settings_css import settings_resource
    from tools.visual.x11 import connect

    # 只允许父进程新建的临时目录，且显示服务器确为当前用户的 Xvfb。
    home = Path.home().resolve()
    if (home.parent != (ROOT / "build").resolve() or not home.name.startswith("deployment-")
            or home.stat().st_mode & 0o077 or os.getenv("DBUS_SESSION_BUS_ADDRESS") != "disabled:"
            or any(Path(os.environ["XDG_" + key + "_HOME"]).resolve() != home / key.lower()
                   for key in ("CONFIG", "DATA", "CACHE", "STATE"))
            or Gio.SettingsBackend.get_default().__gtype__.name != "GKeyfileSettingsBackend"):
        raise RuntimeError("需要隔离的用户目录和键文件后端")
    x11, display, _ = connect()
    x11.XCloseDisplay(display)
    desktop = core.Desktop()
    original = {"accent-color": "pink", "color-scheme": "default", "gtk-theme": "Original"}
    desktop.write(original)
    Gio.Settings.sync()

    def command(*args):
        process = subprocess.run([ROOT / "bin/themebridge", *args], cwd=home, text=True,
                                 capture_output=True, timeout=90)
        if process.returncode:
            raise RuntimeError(process.stdout + process.stderr)
        return process.stdout

    command("import", ROOT / "tests/fixtures/settings.tbtheme")
    core.reload_themes()
    app = Manager()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register()
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    app.activate()
    win = app.get_active_window()
    store = win.store
    links = store.data / "themes"
    marker = store.marker
    ctx = GLib.MainContext.default()

    def wait_for(predicate, step):
        deadline = time.monotonic() + 90
        while not predicate():
            if time.monotonic() >= deadline:
                raise RuntimeError(f"等待{step}超时，当前选择 {win.style_id}")
            ctx.iteration(False)
            time.sleep(.005)

    def click(button):
        button.emit("clicked")
        wait_for(lambda: not win.busy and win.get_visible_dialog() is not None, "管理器确认")
        dialog = win.get_visible_dialog()
        assert dialog.get_response_label("ok")
        dialog.set_close_response("ok")
        dialog.close()
        wait_for(lambda: not win.busy and win.get_visible_dialog() is None, "管理器提交")

    def verify(style, accent, dark):
        name = core.theme_name(accent, dark, style)
        state = store.state()
        assert state["themes"] == [name] and state["style"] == style
        assert state["selection"] == core.CATALOG.selection(style)
        assert desktop.current()["gtk-theme"] == name
        link = links / name
        assert list(links.iterdir()) == [link] and link.is_symlink()
        profile = state["selection"]["profile"]
        path, text = gtk_login.managed_login(store.config, state)
        assert path.read_text() == text and text.count("GIO_EXTRA_MODULES=") == 1
        accent_data = core.CATALOG.tokens["accents"][accent]
        if style in core.BUILTINS.styles:
            source = core.BUNDLE / "themes" / name
        else:
            source = link.resolve()
            assert json.loads((source / "themebridge.json").read_text()) == profile
        for version in (3, 4):
            toolkit = f"gtk-{version}.0"
            assert (link / toolkit / "gtk.css").is_file()
            actual = (source / toolkit / "navigation.ini").read_text()
            assert actual == settings_resource(profile, accent_data, version == 4)
            if style.startswith("user-settings-"):
                gap = 12 if state["selection"]["variant"] == "wide" else 8
                assert f"horizontal-gap={gap}\n" in actual
        win.external_change(activated=True)
        wait_for(lambda: win.applied.style == style and win.style_id == style, "管理器重读当前变体")
        assert not win.dirty
        print("已核对", style, name, flush=True)
        return state.get("resources")

    wide, standard = "user-settings-wide", "user-settings-standard"
    win.library.select(wide)
    assert win.style_id == wide and win.dirty
    assert not marker.exists() and desktop.current() == original
    click(win.apply_button)
    first = verify(wide, "pink", False)
    assert first
    saved = marker.read_bytes()
    win.library.select(standard)
    assert win.dirty and marker.read_bytes() == saved
    win.reset.emit("clicked")
    assert not win.dirty and win.style_id == wide
    desktop.write({"accent-color": "teal", "color-scheme": "prefer-dark"})
    Gio.Settings.sync()
    command("sync")
    assert verify(wide, "teal", True) == first
    command("apply", "--style", standard)
    assert verify(standard, "teal", True) != first
    command("apply", "--style", "soft")
    verify("soft", "teal", True)
    win.library.select(wide)
    click(win.apply_button)
    assert verify(wide, "teal", True) == first
    assert json.loads(command("status", "--json"))["style"] == wide
    click(win.restore_button)
    assert not marker.exists() and not list(links.iterdir())
    assert desktop.current() == original | {"accent-color": "teal", "color-scheme": "prefer-dark"}
    assert (core.theme_folder() / "settings.tbtheme").is_file()
    wait_for(lambda: not win._checking, "完成后台检查")
    win.close()
    print("恢复后保留个人主题、用户配色与原有桌面选择。")


def main():
    if sys.argv[1:] == ["--private"]:
        sys.path.insert(0, str(ROOT))
        check()
        return
    with tempfile.TemporaryDirectory(prefix="deployment-", dir=ROOT / "build") as folder:
        env = dict(PATH=os.environ["PATH"], HOME=folder, LANG="C.UTF-8", TMPDIR=folder,
                   GSETTINGS_BACKEND="keyfile", DBUS_SESSION_BUS_ADDRESS="disabled:", GTK_A11Y="none",
                   XDG_RUNTIME_DIR=folder, GDK_BACKEND="x11", GSK_RENDERER="cairo", GDK_DISABLE="gl,vulkan",
                   QT_QUICK_BACKEND="software", QT_QPA_PLATFORM="xcb", OMP_NUM_THREADS="1")
        for key in ("CONFIG", "DATA", "CACHE", "STATE"):
            env["XDG_" + key + "_HOME"] = str(Path(folder) / key.lower())
        subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1600x1100x24 -noreset",
                        sys.executable, "-IB", Path(__file__).resolve(), "--private"], env=env, check=True)


if __name__ == "__main__":
    main()
