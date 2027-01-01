# SPDX-License-Identifier: GPL-3.0-or-later
"""供隔离 GTK 宿主通过专用 PYTHONPATH 加载，桌面安装不导入本目录。"""
import os


def start():
    version = os.environ.get("THEMEBRIDGE_GTK_API")
    payload = os.environ.get("THEMEBRIDGE_NAVIGATION")
    columns = version == "4" and os.environ.get("THEMEBRIDGE_GTK_COLUMNS") == "1"
    if version not in ("3", "4") or not (payload or columns):
        return
    import json
    try:
        import gi
        gi.require_version("Gtk", version + ".0")
        gi.require_version("Gdk", version + ".0")
        if columns:
            from gtk_columns import install as install_columns
            install_columns()
        if not payload:
            return
        from gtk_navigation import install
        layout = os.environ.get("THEMEBRIDGE_SETTINGS_LAYOUT")
        install(json.loads(payload), json.loads(layout) if layout else None)
    except (ImportError, ValueError) as error:
        import warnings
        warnings.warn(f"GTK {version} 适配入口不可用，沿用原生布局，原因 {error}")


start()
