# SPDX-License-Identifier: GPL-3.0-or-later
"""引擎 API 的静态契约。查询不需要主题包、图形会话或桌面设置。"""
from .engines import REGISTRY
from .rules import VERSION as API_VERSION

NATIVE_DRAWINGS = ("native", "relaxed", "tinted")
DRAWING_STYLES = ("standard", "enhanced", "soft", *NATIVE_DRAWINGS)
DEFAULT_DRAWING = "enhanced"

FRAMEWORKS = tuple(REGISTRY)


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
        target = REGISTRY[key]
        supported = target.effects
        targets[key] = dict(engine=target.engine, name=target.name, effects=list(supported),
                            fallback=target.fallback, actions=list(target.actions),
                            unsupportedEffects={effect: "unsupported-effect"
                                                for effect in checks if effect not in supported})
        if target.provider == "gtk":
            targets[key]["transitionLimits"] = {"switch.transition": "只控制轨道底色，原生滑块使用系统时序"}
        targets[key]["transitionFallback"] = "系统关闭动画时回退到静态终态，保留底色与光影"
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
        for effect, limit in target.get("transitionLimits", {}).items():
            lines.append(f"  {effect} {limit}")
        lines.append("  " + target["transitionFallback"])
        lines.append(f"  效果不受支持时，{target['fallback']}")
    return "\n".join(lines)
