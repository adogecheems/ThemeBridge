# SPDX-License-Identifier: GPL-3.0-or-later
"""引擎 API 的静态契约。查询不需要主题包、图形会话或桌面设置。"""
from .engines import ENGINES
from .rules import VERSION as API_VERSION

NATIVE_DRAWINGS = ("native", "relaxed", "tinted")
DRAWING_STYLES = ("standard", "enhanced", "soft", *NATIVE_DRAWINGS)
DEFAULT_DRAWING = "enhanced"

# 只列引擎提供的控件效果。主题文件可配置的字段由主题格式单独规定。
_COMMON = ("button.background", "button.radius", "button.hover", "button.pressed", "entry.focus",
           "row.selected", "slider.accent", "switch.accent", "search.translucent")
_TARGETS = {key: (engine, name) for engine, group in ENGINES.items() for key, name in group.items()}
_TARGETS["libadwaita"] = (_TARGETS["gtk4"][0], "libadwaita")
_GTK_EFFECTS = ("search.inset", "switch.animation")
_TARGET_RULES = {
    "gtk3": (_GTK_EFFECTS, "保留 GTK 3 模板的默认效果"),
    "gtk4": (_GTK_EFFECTS, "保留 GTK 4 模板的默认效果"),
    "libadwaita": (_GTK_EFFECTS, "保留 libadwaita 原生效果"),
    "qt5": ((), "保留 Widgets 样式的默认效果"),
    "qt6": ((), "保留 Widgets 样式的默认效果"),
    "quick": (("switch.animation",), "保留 Quick 样式的默认效果"),
}
FRAMEWORKS = tuple(_TARGETS)


def drawing_style(profile):
    # 未声明绘制模板时，搜索框使用普通输入框底色。
    requested = profile.get("drawingStyle", "standard")
    return requested if requested in DRAWING_STYLES else DEFAULT_DRAWING


def query(profile, framework=None, effects=()):
    """返回拟使用的模板和各框架对指定效果的回退，保留原始请求。"""
    requested = profile.get("drawingStyle", "")
    actual = drawing_style(profile)
    checks = tuple(effects)
    if actual == "soft":
        checks += ("search.inset",)
    targets = {}
    for key in (framework,) if framework else FRAMEWORKS:
        engine, name = _TARGETS[key]
        extra, fallback = _TARGET_RULES[key]
        supported = _COMMON + extra
        targets[key] = dict(engine=engine, name=name, effects=list(supported), fallback=fallback,
                            unsupportedEffects={effect: "unsupported-effect"
                                                for effect in checks if effect not in supported})
    return dict(apiVersion=API_VERSION, styleId=profile["style"], drawingStyles=list(DRAWING_STYLES),
                requestedDrawingStyle=requested, drawingStyle=actual,
                drawingFallbackReason="unknown-drawing-style" if requested and requested != actual else "",
                frameworks=targets)


def describe(report):
    lines = [f"引擎 API 版本 {report['apiVersion']}，变体 {report['styleId']}",
             "支持的绘制风格　" + "、".join(report["drawingStyles"])]
    if report["drawingFallbackReason"]:
        lines.append(f"未知绘制风格 {report['requestedDrawingStyle']}，回退到 {report['drawingStyle']}，保留主题参数")
    else:
        lines.append(f"绘制风格　{report['drawingStyle']}")
    for target in report["frameworks"].values():
        lines.append(f"{target['engine']}　{target['name']}　" + "、".join(target["effects"]))
        if target["unsupportedEffects"]:
            lines.append("  不支持 " + "、".join(target["unsupportedEffects"]))
        lines.append(f"  效果不受支持时，{target['fallback']}")
    return "\n".join(lines)
