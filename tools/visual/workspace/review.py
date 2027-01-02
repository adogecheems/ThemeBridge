# SPDX-License-Identifier: GPL-3.0-or-later
"""独立读取实测对象与原图。旧版偏差不会写回设计值。"""
from collections import defaultdict
from fnmatch import fnmatchcase

from . import chooser, measure
from .replay.session import ROOT
from .replay.journeys import PAGES
from .spec import validate


def settings_profile(case):
    """只从本次请求恢复个人或独立设置定义，不读取被测窗口的计算结果。"""
    if "catalogSource" in case:
        from .replay.catalog import imported_selection
        return imported_selection(case)["profile"]
    if "navigation" in case:
        from ..navigation_profile import resolve
        return resolve(**case["navigation"])[0]
    return None


def navigation_metrics(profile, orientation):
    if profile is None:
        return dict(gap=8, minHeight=36, iconSize=16, paddingX=14, focusWidth=2)
    if "navigation" not in profile.get("controls", {}):
        return None
    from themebridge.navigation_runtime import navigation_rows
    return navigation_rows(profile)[orientation]["values"]


def sidebar_rgb(case):
    # 与文件管理器实窗对照采用同一独立取样。每种变体只混色一次。
    token = validate.read_json(ROOT / "tokens.json")["accents"][case["accent"]]["fill"]
    dark = case["scheme"] == "prefer-dark"
    base = "2e2e32" if dark else "ebebed"
    if "catalogSource" in case:
        from themebridge.capabilities import drawing_style, NATIVE_DRAWINGS
        from themebridge.visual import NATIVE_PALETTE, surface_weight
        profile = settings_profile(case)
        colors = profile["palette"]["dark" if dark else "light"]
        drawing = drawing_style(profile)
        if drawing not in NATIVE_DRAWINGS or colors["window"].lower() != NATIVE_PALETTE[dark]["window"]:
            base = colors["window"][1:]
        token = colors.get("accent", token)
        strength = profile["mix"]["surface"]
        if drawing in ("relaxed", "tinted"):
            strength = surface_weight(strength, "sidebar", dark)
    else:
        strength = {"standard": 0, "soft": 5, "enhanced": 18}[case["style"]]
    return [(int(base[i:i+2], 16) * (100 - strength) + int(token[i+1:i+3], 16) * strength + 50) // 100
            for i in (0, 2, 4)]


def sidebar_samples(rect, case):
    x, y, w, h = rect
    if w <= 24 or h <= 56:
        return {}
    # 取空白带三段，不根据颜色寻找与预期相符的点。
    column = x + w * (.82 if case["rtl"] else .18)
    rgb = sidebar_rgb(case)
    return {f"sidebar.{name}": dict(point=[column, y + h * fraction], rgb=rgb)
            for name, fraction in (("middle", .6), ("lower", .78), ("bottom", .94))}


def geometry(obj, container, direction, expected):
    actual = measure.layout_metrics(obj, container, direction=direction)
    return dict(measure.check_geometry(expected, actual), metrics=actual)


def focus_pair(path, before, after, key, case):
    """仅在同窗、同选区和同一排列内取差，另一项失焦不应触发当前项的反馈。"""
    old, new = before["state"], after["state"]
    a, b = old["objects"].get(key), new["objects"].get(key)
    if not a or not b:
        return dict(status="missing", reason="焦点切换前后未观察到同一对象")
    ignored = {"normal", "focused", "pointer"}
    if (case["animations"] or before["sizePx"] != after["sizePx"] or old["window"] != new["window"]
            or before.get("xid") != after.get("xid") or old["page"] != new["page"]
            or old["focus"] == key or new["focus"] != key
            or any(a.get(k) != b.get(k) for k in ("rect", "clip", "icon", "text"))
            or set(a["states"]) - ignored != set(b["states"]) - ignored):
        return dict(status="missing", reason="两帧的窗口、选区、位置或动画条件无法固定")
    x, y, w, h = a["rect"]
    canvas = [old["window"][k] for k in ("width", "height")]
    if (min(x, y) < 0 or x+w > canvas[0] or y+h > canvas[1] or a.get("clip", a["rect"]) != a["rect"]):
        return dict(status="missing", reason="导航项已裁剪，四边无法完整取样")
    metrics = navigation_metrics(settings_profile(case), "vertical" if key.startswith("stacked.") else "horizontal")
    if metrics is None:
        return dict(status="missing", reason="主题未声明导航焦点规则")
    result = measure.check_focus(path / before["screenshot"], path / after["screenshot"],
                                 canvas, case["scale"], a["rect"], metrics["focusWidth"])
    return dict(result, before=before["step"], after=after["step"], target=key)


def review(path, result):
    """记录观察值。原生对照、非标准字体和高对比度不套用默认主题尺寸断言。"""
    case = result["options"]
    steps = {s["step"]: s for s in result["steps"]}
    scale = case["scale"]
    records = {}
    if "choose" in steps:
        dialog = steps["choose"]["state"]
        records.update(chooser.review(dialog))
    if case["native"] or case["high_contrast"] or case["large_text"]:
        return records
    snapshot = steps.get("open") or steps["ready"]
    state = snapshot["state"]
    objects = state["objects"]
    canvas = [state["window"][k] for k in ("width", "height")]
    area = [0, 0, *canvas]
    direction = "rtl" if case["rtl"] else "ltr"
    if state["page"] == "preferences":
        profile = settings_profile(case)
        for key in ("nav.general", "stacked.general", "apply", "cancel"):
            if key not in objects:
                records[key] = dict(status="missing", reason="没有可见对象")
                continue
            if key in ("nav.general", "stacked.general"):
                metrics = navigation_metrics(profile, "vertical" if key == "stacked.general" else "horizontal")
                if metrics is None:
                    records[key] = dict(status="missing", reason="主题未声明导航尺寸")
                    continue
                expected = {"icon.width": metrics["iconSize"]}
                if key == "nav.general":
                    expected.update({"gap": metrics["gap"], "rect.height": metrics["minHeight"],
                                     "padding.right" if case["rtl"] else "padding.left": metrics["paddingX"]})
            else:
                height = profile["metrics"]["controlHeight"] if profile else (40 if case["style"] == "soft" else 34)
                expected = {"rect.height": height}
            records[key] = geometry(objects[key], area, "vertical" if key == "stacked.general" else direction,
                                    expected)
    if "keyboard" in steps:
        records["focus"] = focus_pair(path, snapshot, steps["keyboard"], "nav.general", case)
    if "horizontal" in steps and "vertical" in steps:
        records["focus.horizontal"] = focus_pair(path, steps.get("window-wide", snapshot),
                                                 steps["horizontal"], "nav.general", case)
        records["focus.vertical"] = focus_pair(path, steps["horizontal"], steps["vertical"],
                                               "stacked.general", case)
    first = steps["ready"]
    side = first["state"]["objects"].get("sidebar")
    if side and first["page"] in ("transfers", "devices"):
        samples = sidebar_samples(side["rect"], case)
        size = [first["state"]["window"][k] for k in ("width", "height")]
        if samples and all(0 <= s["point"][i] < size[i] for s in samples.values() for i in (0, 1)):
            records["sidebar"] = measure.check_colors(path / first["screenshot"], size, scale, samples)
        else:
            records["sidebar"] = dict(status="missing", reason="侧栏没有足够的可见取样区域")
    # 只有底部横排按钮适用页脚检查。顶部和侧边操作保留真实方位与各边距离。
    if records.get("chooserButtons", {}).get("position") == "bottom":
        cancel = dialog["objects"]["chooserCancel"]
        bounds = dialog["objects"]["chooser"]["rect"]
        records["chooserCancel"] = geometry(cancel, bounds, direction, {"outer.bottom": 24})
    return records


class Coverage:
    """记录已见状态的首个证据，不把控件存在、建议命中点或测试替身视作已操作。"""

    def __init__(self, manifest):
        self.manifest = manifest
        self.observed = defaultdict(dict)
        self.expected = set()
        self.pages = set()
        self.planned = set()

    def plan(self, case):
        if case["native"]:
            return
        group = (case["framework"], case["layout"])
        page = case["page"] or PAGES.get(case["scenario"]) or self.manifest["scenarios"][case["scenario"]]["start"]
        self.planned.add((*group, page))
        self.expected.update([(*group, page), (*group, "layout")])

    def observe(self, case, result, location):
        if case["native"]:
            return
        group = (case["framework"], case["layout"])
        for step in result["steps"]:
            state, page = step["state"], step["page"]
            self.pages.add((*group, page))
            for section, mapping in (("layout", self.manifest["layouts"][case["layout"]]),
                                     (page, self.manifest["pages"][page]["objects"])):
                for name, obj in state["objects"].items():
                    pattern = next((p for p in mapping if fnmatchcase(name, p)), None)
                    if not pattern:
                        continue
                    observed = self.observed[(*group, section, pattern)]
                    for flag in obj["states"]:
                        observed.setdefault(flag, f'{location}/{step["screenshot"]}')

    def rows(self):
        for f, layout, page in sorted(self.expected):
            objects = (self.manifest["layouts"][layout] if page == "layout"
                       else self.manifest["pages"][page]["objects"])
            checks = (self.manifest["layoutChecks"][layout] if page == "layout"
                      else self.manifest["pages"][page]["checks"])
            for obj, profile in objects.items():
                evidence = self.observed[f, layout, page, obj]
                yield dict(framework=f, layout=layout, page=page, object=obj, evidence=evidence,
                           check=checks.get(obj), missing=[x for x in self.manifest["profiles"][profile]
                                                          if x not in evidence])
