# SPDX-License-Identifier: GPL-3.0-or-later
"""同一个主题请求的预览、诊断预期与截图参照。"""
from contextlib import contextmanager
from dataclasses import dataclass
import json

VARIANTS = ("standard", "enhanced", "soft")
DEFAULT = (*VARIANTS, "contrast", "fallback")
GROUPS = (*DEFAULT, "copies", "profiles")
HARBOR = "user-harbor-daybreak"


@dataclass(frozen=True)
class Case:
    name: str
    style: str
    contrast: bool = False
    fault: str = ""
    equivalent: str = ""

    def expected(self, framework, theme, dark, *, fields=False):
        if framework.startswith("qt") or framework == "quick":
            reason = "invalid" if self.fault == "invalid-field" else self.fault
            if self.contrast:
                reason = "high-contrast"
            result = dict(requestedTheme=theme, highContrast=self.contrast, fallbackReason=reason,
                          styleId="enhanced" if reason else self.style)
            if fields:
                paths = {"unsupported-version": "version", "mismatch": "style", "invalid-field": "palette.dark.ink"}
                result["validationField"] = "" if self.contrast else paths.get(self.fault, "")
            return result
        result = dict(highContrast=self.contrast, dark=dark)
        if framework != "adw" and not self.contrast:
            result["css"] = "ok"
            if self.fault == "missing":
                result["css"] = "adwaita" if framework == "gtk3" else "invalid"
        return result

    def reference(self, framework):
        if self.fault and not self.contrast and framework in ("qt5", "qt6", "quick"):
            return "enhanced"
        return self.equivalent


def scenarios(groups):
    # 按依赖排序。每次修改海港的临时部署副本后恢复原字节，再启动新的进程。
    for variant in VARIANTS:
        if variant in groups or "copies" in groups or (
                variant == "enhanced" and {"fallback", "profiles"}.intersection(groups)):
            yield Case(variant, variant)
        if "copies" in groups:
            yield Case("copy-" + variant, "user-copy-" + variant, equivalent=variant)
    if "contrast" in groups:
        yield Case("contrast", "enhanced", contrast=True)
    if {"fallback", "profiles"}.intersection(groups):
        yield Case("harbor", HARBOR)
        if "fallback" in groups:
            yield Case("missing", HARBOR, fault="missing")
        if "profiles" in groups:
            for reason in ("invalid", "invalid-field", "unsupported-version", "mismatch"):
                yield Case(reason, HARBOR, fault=reason)
            yield Case("covered", HARBOR, contrast=True, fault="invalid")
        yield Case("recovered", HARBOR, equivalent="harbor")


@contextmanager
def inject(case, folder, data):
    if not case.fault:
        yield
        return
    if case.style != HARBOR or folder.resolve().parent != data.resolve() / "themes":
        raise ValueError("故障注入仅限临时海港主题")
    profile = folder / "themebridge.json"
    files = {profile: profile.read_bytes()}
    try:
        if case.fault == "missing":
            # 与 check-import-manager.py 同时覆盖三个互不相同的部署错误。
            gtk3, gtk4 = (folder / f"gtk-{n}.0/gtk.css" for n in (3, 4))
            files.update({gtk3: gtk3.read_bytes(), gtk4: gtk4.read_bytes()})
            profile.unlink()
            gtk3.unlink()
            gtk4.write_bytes(files[gtk4] + b"\nbutton { broken-property: 1; }\n")
        elif case.fault == "invalid":
            profile.write_text("{")
        elif case.fault == "invalid-field":
            values = json.loads(files[profile])
            values["palette"]["dark"]["ink"] = "red"
            profile.write_text(json.dumps(values))
        else:
            patch = {"unsupported-version": {"version": 2},
                     "mismatch": {"style": "user-harbor-swell"}}[case.fault]
            profile.write_text(json.dumps(json.loads(files[profile]) | patch))
        yield
    finally:
        for path, original in files.items():
            path.write_bytes(original)
