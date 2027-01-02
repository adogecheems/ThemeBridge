# SPDX-License-Identifier: GPL-3.0-or-later
"""实际触发控件。入口没有登记时保留缺项，不猜坐标。"""

PICTURES = {"file.lake", "fileCheck.lake"}


def directory(state):
    values = state["values"]
    return values.get("directory", values.get("folder"))


def tip_source(framework):
    return {"gtk3": "menuButton", "gtk4": "infoTrigger", "libadwaita": "infoTrigger",
            "qt5": "action", "qt6": "action", "quick": "action", "kirigami": "action"}[framework]


def trigger(name, framework):
    if name == "tooltip":
        return "hover", tip_source(framework)
    if name in PICTURES:
        return "double-click", "file.photos"
    if name == "denied":
        return "double-click", "file.private"
    return None
