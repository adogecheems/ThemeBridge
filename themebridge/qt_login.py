# SPDX-License-Identifier: GPL-3.0-or-later
"""按原始来源重建受管登录文件，移除插件后也能核对并恢复。"""
from pathlib import Path

from .engines import QT_QML, QT_STYLE, REGISTRY, plan

# 发行包由核心保存登录文件模板，卸载 Qt 适配器后仍可验证并恢复。
_ROOT = Path(__file__).resolve().parents[1]
_HIDPI = (_ROOT / "engines/themebridge-qt" if (_ROOT / "engines").is_dir() else _ROOT) / "hidpi.conf"


def _widgets_path(bundle, target):
    return (bundle / target.files[0]).parent.parent


def login_environment(bundle, *, hidpi=True):
    """保留旧部署的路径顺序及字节内容，交接时可按原来源核对归属。"""
    keys = plan("deploy").get("qt", ())
    items = [REGISTRY[key] for key in keys]
    paths = [_widgets_path(bundle, item) for item in reversed(items) if item.preview == "widgets"]
    lines = ["# Managed by ThemeBridge"]
    if paths:
        widgets = ":".join(map(str, paths))
        lines.append(f'QT_PLUGIN_PATH="{widgets}${{QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}}"')
    quick = any(item.preview == "quick" for item in items)
    if quick:
        lines.append(f'QML_IMPORT_PATH="{(bundle / QT_QML).parent}${{QML_IMPORT_PATH:+:$QML_IMPORT_PATH}}"')
    if paths:
        lines.append(f"QT_STYLE_OVERRIDE={QT_STYLE}")
    if quick:
        lines.append(f"QT_QUICK_CONTROLS_STYLE={QT_STYLE}")
    if hidpi and "qt5" in keys:
        lines.extend(_HIDPI.read_text().splitlines())
    return "\n".join(lines) + "\n"
