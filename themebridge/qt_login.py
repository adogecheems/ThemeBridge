# SPDX-License-Identifier: GPL-3.0-or-later
"""按原始来源重建受管登录文件，移除插件后也能核对并恢复。"""
from .engines import QT_QML, QT_STYLE, REGISTRY, plan


def _widgets_path(bundle, target):
    return (bundle / target.files[0]).parent.parent


def login_environment(bundle):
    """保留旧部署的路径顺序及字节内容，交接时可按原来源核对归属。"""
    items = [REGISTRY[key] for key in plan("deploy").get("qt", ())]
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
    return "\n".join(lines) + "\n"
