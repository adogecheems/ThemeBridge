# SPDX-License-Identifier: GPL-3.0-or-later
"""同一个主题请求的预览、诊断预期与截图参照。"""
from contextlib import contextmanager
from dataclasses import dataclass
import json

from themebridge.engines import REGISTRY

QT_FRAMEWORKS = {key for key, target in REGISTRY.items() if target.provider == "qt"}
VARIANTS = ("standard", "soft", "enhanced")
DEFAULT = (*VARIANTS, "contrast", "fallback")
GROUPS = (*DEFAULT, "copies", "profiles", "drawings", "examples", "examples-contrast", "layers", "layers-contrast")
DRAWINGS = ("standard", "enhanced", "soft", "future")
HARBOR = "user-harbor-daybreak"
EXAMPLES = {"harbor": HARBOR, "swell": "user-harbor-swell", "paper": "user-paper-reading"}


@dataclass(frozen=True)
class Case:
    name: str
    style: str
    contrast: bool = False
    fault: str = ""
    equivalent: str = ""
    drawing: str = ""
    layer_width: int = 0

    def drawing_info(self):
        unknown = self.drawing == "future"
        return dict(apiVersion=2, styleId=self.style, requestedDrawingStyle=self.drawing,
                    drawingStyle="enhanced" if unknown else self.drawing,
                    drawingFallbackReason="unknown-drawing-style" if unknown else "")

    def drawing_reference(self, framework):
        if self.drawing == "standard":
            return None
        if self.drawing == "enhanced":
            return "distinct", "drawing-standard"
        inset = self.drawing == "soft" and framework in ("gtk3", "gtk4", "adw")
        return ("distinct" if inset else "equivalent"), "drawing-enhanced"

    def expected(self, framework, theme, dark, *, fields=False):
        if framework in QT_FRAMEWORKS:
            reason = "invalid" if self.fault == "invalid-field" else self.fault
            if self.contrast:
                reason = "high-contrast"
            requested = "" if self.fault in ("missing", "invalid") else self.style
            result = dict(requestedTheme=requested, highContrast=self.contrast, fallbackReason=reason,
                          styleId="standard" if reason else self.style)
            if self.drawing:
                result.update(self.drawing_info())
            if fields:
                paths = {"missing": "selection", "unsupported-version": "version", "mismatch": "style", "invalid-field": "palette.dark.ink"}
                result["validationField"] = "" if self.contrast else paths.get(self.fault, "")
            return result
        result = dict(highContrast=self.contrast, dark=dark)
        if framework in ("gtk3", "gtk4") and not self.contrast:
            result["css"] = "ok"
            if self.fault == "missing":
                result["css"] = "adwaita" if framework == "gtk3" else "invalid"
        return result

    def window_tint(self):
        # 独立于引擎的验收目标，改名副本使用同一底色。
        if self.contrast or self.drawing or self.layer_width:
            return 0
        return {"soft": 2, "enhanced": 6}.get(self.equivalent or self.style, 0)

    def libadwaita_reference(self, control):
        # 对照同一原生画布。未指定改动的区域必须保持逐像素一致。
        variant = self.equivalent or self.style
        if self.contrast or variant == "standard":
            return "official"
        if variant not in VARIANTS:
            return "native"
        changed = {"header", "toolbar", "selected", "toggle", "sidebar", "tabs", "columns"}
        if variant == "soft":
            changed.update({"entry", "button", "suggested"})
        return "distinct" if control in changed else "canvas"

    def reference(self, framework):
        if self.fault and not self.contrast and framework in QT_FRAMEWORKS:
            return "standard"
        return self.equivalent


def check_kirigami(probe, *, with_card=True):
    # 即使 Quick 样式正确，平台配色和尺寸也可能各自回退。
    platform = probe.get("kirigami")
    if not isinstance(platform, dict) or platform.get("loaded") is not True:
        raise ValueError("缺少 Kirigami 平台配色和尺寸的加载记录")
    if with_card and platform.get("cardWidth") != 224:
        raise ValueError("Kirigami 卡片未覆盖选中行")
    style = probe.get("styleId")
    if style in VARIANTS:
        expected = (14, 15) if style == "soft" else (12, 12)
        if (platform.get("radius"), platform.get("padding")) != expected:
            raise ValueError(f"Kirigami 卡片圆角和间距预期 {expected}，实测 {platform}")


def scenarios(groups):
    # 按依赖排序。每次修改海港的临时部署副本后恢复原字节，再启动新的进程。
    for variant in VARIANTS:
        if variant in groups or "copies" in groups or (
                variant == "standard" and {"fallback", "profiles"}.intersection(groups)):
            yield Case(variant, variant)
        if "copies" in groups:
            yield Case("copy-" + variant, "user-copy-" + variant, equivalent=variant)
    if "contrast" in groups:
        for variant in VARIANTS:
            yield Case("contrast-" + variant, variant, contrast=True)
    if {"fallback", "profiles", "examples"}.intersection(groups):
        yield Case("harbor", HARBOR)
    if "examples" in groups:
        for name, style in EXAMPLES.items():
            if style != HARBOR:
                yield Case(name, style)
    if "examples-contrast" in groups:
        for name, style in EXAMPLES.items():
            yield Case("contrast-" + name, style, contrast=True)
        if "copies" in groups:
            for variant in VARIANTS:
                yield Case("contrast-copy-" + variant, "user-copy-" + variant, contrast=True)
    if {"fallback", "profiles"}.intersection(groups):
        if "fallback" in groups:
            yield Case("missing", HARBOR, fault="missing")
        if "profiles" in groups:
            for reason in ("invalid", "invalid-field", "unsupported-version", "mismatch"):
                yield Case(reason, HARBOR, fault=reason)
            yield Case("covered", HARBOR, contrast=True, fault="invalid")
        yield Case("recovered", HARBOR, equivalent="harbor")
    for group in ("layers", "layers-contrast"):
        if group in groups:
            for width in (760, 620):
                for style in VARIANTS:
                    yield Case(f"{group}-{width}-{style}", style, contrast=group == "layers-contrast",
                               layer_width=width)
    if "drawings" in groups:
        for i, drawing in enumerate(DRAWINGS):
            yield Case("drawing-" + drawing, f"user-drawings-v{i}", drawing=drawing)


def drawing_theme(source):
    # 普通按钮底色与半透明叠色至少相差数十级，避免浅色下相差一档被容差抵消。
    colors = {"light": "#c8d2e8", "dark": "#475775"}
    palette = {mode: dict(scheme, button=colors[mode]) for mode, scheme in source["defaults"]["palette"].items()}
    variants = {f"v{i}": dict(source["variants"]["soft"], name=str(i), drawingStyle=key)
                for i, key in enumerate(DRAWINGS)}
    return dict(source, id="drawings", name="绘制标识对照",
                defaults=source["defaults"] | {"palette": palette}, variants=variants)


@contextmanager
def inject(case, folder, data):
    if not case.fault:
        yield
        return
    if case.style != HARBOR or folder.resolve().parent != data.resolve() / "themes":
        raise ValueError("故障注入仅限临时海港主题")
    from themebridge.integration import MARKER
    profile = data / "themebridge" / MARKER
    if profile.is_symlink() or profile.parent.is_symlink():
        raise ValueError("禁止修改外部选择记录")
    files = {profile: profile.read_bytes()}
    record = json.loads(files[profile])
    values = record["selection"]["profile"]
    try:
        if case.fault == "missing":
            # 与 check-import-manager.py 同时覆盖三个互不相同的部署错误。
            gtk3, gtk4 = (folder / f"gtk-{n}.0/gtk.css" for n in (3, 4))
            files.update({gtk3: gtk3.read_bytes(), gtk4: gtk4.read_bytes()})
            del record["selection"]
            profile.write_text(json.dumps(record))
            gtk3.unlink()
            gtk4.write_bytes(files[gtk4] + b"\nbutton { broken-property: 1; }\n")
        elif case.fault == "invalid":
            profile.write_text("{")
        elif case.fault == "invalid-field":
            values["palette"]["dark"]["ink"] = "red"
            profile.write_text(json.dumps(record))
        else:
            patch = {"unsupported-version": {"version": 1},
                     "mismatch": {"style": "user-harbor-swell"}}[case.fault]
            values.update(patch)
            profile.write_text(json.dumps(record))
        yield
    finally:
        for path, original in files.items():
            path.write_bytes(original)
