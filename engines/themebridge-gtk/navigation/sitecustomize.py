# SPDX-License-Identifier: GPL-3.0-or-later
"""供隔离 GTK 宿主通过专用 PYTHONPATH 加载，桌面安装不导入本目录。"""
import os


def start():
    version = os.environ.get("THEMEBRIDGE_GTK_API")
    payload = os.environ.get("THEMEBRIDGE_NAVIGATION")
    if version not in ("3", "4") or not payload:
        return
    import gi
    import json
    gi.require_version("Gtk", version + ".0")
    gi.require_version("Gdk", version + ".0")
    from gtk_navigation import install
    layout = os.environ.get("THEMEBRIDGE_SETTINGS_LAYOUT")
    install(json.loads(payload), json.loads(layout) if layout else None)


start()
