# SPDX-License-Identifier: GPL-3.0-or-later
"""仅在用户显式迁移时识别旧版自动安装的副本。"""
import json
from pathlib import Path

from . import APP_ID
from .core import CATALOG, is_imported
from .integration import LEGACY_MARKER, check_restore_data, manifest, read


def migration_plan(app):
    runtime = app.runtime
    if runtime.is_symlink() or app.integrated or app.executable.resolve().is_relative_to(runtime.resolve()):
        raise RuntimeError("旧版安装目录冲突，请从独立的新版程序迁移。")
    record = read(runtime / LEGACY_MARKER)
    old = json.loads(record) if record is not None else None
    if not isinstance(old, dict) or old.get("version") != 2:
        raise RuntimeError("无法迁移此安装记录版本，请先用原管理器恢复桌面集成。")
    check_restore_data(old, app.config)
    files = manifest(runtime, LEGACY_MARKER)
    if files != old.get("files") or "bin/themebridge" not in files:
        raise RuntimeError("旧版程序或主题文件已更改，已保留旧版安装")
    style = old.get("style")
    if style not in CATALOG.styles or (is_imported(style) and old.get("profile") != CATALOG.profiles[style]):
        raise RuntimeError("旧版主题已更改或不可用，请用原管理器恢复桌面集成。")

    # 旧版未将菜单入口放进文件清单，仅移除逐字匹配的那一个。
    launcher = app.data / "applications" / (APP_ID + ".desktop")
    expected = (
        "[Desktop Entry]\nType=Application\nName=ThemeBridge\nName[zh_CN]=ThemeBridge 主题桥\n"
        f'Exec="{runtime}/bin/themebridge" gui\nIcon={runtime}/assets/{APP_ID}.svg\n'
        "Categories=Settings;DesktopSettings;\n"
    )
    if read(launcher) != expected:
        raise RuntimeError(f"旧版菜单入口有改动，已停止迁移并保留 {launcher}")
    themes = {parts[1] for path in files if len(parts := Path(path).parts) >= 3
              and parts[0] == "themes" and parts[1].startswith("ThemeBridge-")}
    old.update(root=str(runtime), bundle=str(runtime), themes=sorted(themes), legacy_record=record)
    return old, (launcher, expected, None)
