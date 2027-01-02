# SPDX-License-Identifier: GPL-3.0-or-later
"""用相同的版本 2 配置核对导入、运行时校验和实际 Qt 插件的字段诊断。"""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from themebridge.catalog import load_catalog
from themebridge.engines import QT_STYLE
from themebridge.packages import read_theme, save_theme
from themebridge.rules import validate_profile

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "build/bundle"
STYLE = "user-harbor-swell"
DELETE = object()

# 涌浪是第二个变体。导入失败时也不能发布前面的晨潮。
INVALID = (
    ("metrics.radius", 3), ("metrics.radius", 16.0), ("metrics.radius", False),
    ("metrics.radius", 21), ("metrics.controlHeight", 25),
    ("metrics.controlHeight", 55), ("metrics.barHeight", 257),
    ("mix.surface", -1), ("mix.hover", True), ("mix.selected", 101),
    ("mix.selectedHover", 36.0), ("mix.typo", 1), ("mix", None), ("metrics", []),
    ("palette.light.text", "#abc"), ("palette.dark.ink", DELETE),
    ("palette.dark.view", "#10272e\n"), ("palette.light.extra", "#ffffff"),
    ("drawingStyle", None), ("drawingStyle", 2), ("drawingStyle", "soft\n"),
    ("drawingStyle", "bad--id"), ("drawingStyle", "a" * 33),
    ("version", 1), ("version", 3), ("version", 2.0), ("version", True),
)


def changed(data, path, value):
    result = deepcopy(data)
    *groups, key = path.split(".")
    target = result
    for group in groups:
        target = target[group]
    if value is DELETE:
        del target[key]
    else:
        target[key] = value
    return result


def duplicate_ink(data):
    # 两个键在 JSON 反转义后同名。后一个值合法，不能覆盖前一个后放行。
    return json.dumps(data).replace('"ink":', r'"\u0069nk":"#000000","ink":', 1)


class ThemeValidationTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.builtins = load_catalog(ROOT)
        self.harbor = read_theme(ROOT / "examples/harbor.tbtheme")
        self.source = self.home / "test.tbtheme"
        self.profile = self.import_profile(self.harbor, STYLE)

    def import_profile(self, data, style):
        self.source.write_text(json.dumps(data))
        with tempfile.TemporaryDirectory(dir=self.home) as folder:
            catalog, _ = save_theme(self.builtins, Path(folder), self.source)
            return catalog.profiles[style]

    def test_rejected_theme_reports_source_field_and_publishes_nothing(self):
        library = self.home / "themes"
        for field, value in INVALID:
            path = "variants.swell." + field if field.startswith(("metrics", "mix", "drawingStyle")) else field
            if field.startswith("palette."):
                path = "defaults." + field
            with self.subTest(path=path, value=value):
                self.source.write_text(json.dumps(changed(self.harbor, path, value)))
                with self.assertRaisesRegex(ValueError, re.escape(path)):
                    save_theme(self.builtins, library, self.source)
        self.source.write_text(duplicate_ink(self.harbor))
        with self.assertRaisesRegex(ValueError, r"palette\.light\.ink"):
            save_theme(self.builtins, library, self.source)
        self.assertFalse(list(library.glob("*.tbtheme")))

    def profiles(self):
        # 通过真实导入补齐纸墨的稀疏参数，并覆盖两端合法尺寸及混色比例。
        paper = read_theme(ROOT / "examples/paper.tbtheme")
        yield "user-paper-reading", self.import_profile(paper, "user-paper-reading"), "", ""
        profile = self.profile
        yield STYLE, profile, "", ""
        for radius, card, height, percent in ((4, 4, 26, 0), (128, 256, 256, 100)):
            data = deepcopy(self.harbor)
            variant = data["variants"]["swell"]
            variant["metrics"] = dict(radius=radius, cardRadius=card, controlHeight=height, barHeight=height)
            variant["mix"] = dict.fromkeys(variant["mix"], percent)
            yield STYLE, self.import_profile(data, STYLE), "", ""

        for field, value in (*INVALID, ("mix.hover", DELETE), ("metrics", DELETE), ("extra", 0)):
            reason = "unsupported-version" if field == "version" else "invalid"
            yield STYLE, changed(profile, field, value), reason, field
        yield STYLE, changed(profile, "metrics.controlHeight", 31), "invalid", "metrics.radius"
        for bad_id in ("user-0bad-name", "user-hello-1bad", "user-" + "a" * 33 + "-valid"):
            yield STYLE, dict(profile, style=bad_id), "invalid", "style"
        long_id = "user-" + "a" * 32 + "-" + "b" * 32
        yield long_id, dict(profile, style=long_id), "", ""
        yield STYLE, dict(profile, style="user-harbor-daybreak"), "mismatch", "style"
        for drawing in ("soft", "future", "a" * 32):
            yield STYLE, dict(profile, drawingStyle=drawing), "", ""
        yield STYLE, changed(profile, "version", DELETE), "unsupported-version", "version"
        for override in ({"light": "#aBBcCe"}, {"dark": "#123456"}, {"light": "#000000", "dark": "#ffffff"}):
            yield STYLE, dict(profile, controls={"button": {"background": override}}), "", ""
        for field, value in (("horizontal.minHeight", 0), ("horizontal.gap", "@margin"),
                             ("vertical.margin", False), ("vertical.iconSize", DELETE),
                             ("horizontal.priv", 4), ("vertical.focusWidth", 1.0),
                             ("states.focus", {}), ("states.hover+selected", {"fill": "#ffffff"}),
                             ("states.hover", {"icon": "@unknown"}), ("states.selected", {"fill": 5}),
                             ("base", "adwaita-1"), ("states", DELETE)):
            path = "controls.navigation." + field
            expected = path + {"states.hover": ".icon", "states.selected": ".fill"}.get(field, "")
            yield STYLE, changed(profile, path, value), "invalid", expected
        transitions = dict(profile, controls={"button": {"transition": 0}, "switch": {"transition": 2000}})
        yield STYLE, transitions, "", ""
        yield STYLE, dict(profile, controls={"switch": {"transition": 100}}), "", ""
        for field, value in (("button.transition", -1), ("button.transition", 1.0),
                             ("switch.transition", False), ("switch.transition", 2001),
                             ("switch.transition", None), ("switch.timing", 1)):
            path = "controls." + field
            yield STYLE, changed(transitions, path, value), "invalid", path
        gradient = {"direction": "up", "from": "#abcdef", "to": "#123456", "opacity": 100}
        shadow = {"x": -8, "y": 8, "blur": 12, "color": "#012345", "opacity": 0}
        effects = dict(profile, controls={"button": {"gradient": {"light": gradient}, "outerShadow": {"dark": shadow}},
                                         "entry": {"innerShadow": {"light": shadow.copy()}}})
        yield STYLE, effects, "", ""
        yield STYLE, dict(profile, controls={"entry": effects["controls"]["entry"]}), "", ""
        for field, value in (("button.gradient.light.from", "#bad"), ("button.gradient.light.to", DELETE),
                             ("button.gradient.light.direction", "north"), ("button.gradient.light.opacity", False),
                             ("button.outerShadow.dark.blur", 13), ("button.outerShadow.dark.x", -9),
                             ("entry.innerShadow.light.opacity", 95.0), ("entry.innerShadow.light.color", 0),
                             ("entry.innerShadow.light.y", 9), ("entry.innerShadow.dark", {}),
                             ("entry.innerShadow.dim", shadow), ("entry.innerShadow", {})):
            path = "controls." + field
            expected = path + ".color" if field == "entry.innerShadow.dark" else path
            yield STYLE, changed(effects, path, value), "invalid", expected
        controls = dict(profile, controls={"button": {"background": {"light": "#abcdef"}}})
        for field, value in (("controls", []), ("controls.button", DELETE), ("controls.button", None),
                             ("controls.button.background", DELETE), ("controls.button.background", []),
                             ("controls.button.background.light", "#gggggg"),
                             ("controls.button.background.dark", 1), ("controls.button.background.dim", "#abc123"),
                             ("controls.button.text", "#001122"), ("controls.entry", {})):
            yield STYLE, changed(controls, field, value), "invalid", field

    def test_resolved_profiles(self):
        for style, profile, reason, field in self.profiles():
            with self.subTest(style=style, field=field):
                if reason:
                    with self.assertRaisesRegex(ValueError, re.escape(field)):
                        validate_profile(profile, expected_style=style)
                else:
                    validate_profile(profile, expected_style=style)

    @unittest.skipUnless((BUNDLE / "samples/qt6").is_file(), "请先构建主题包")
    def test_real_qt_plugins_report_the_same_fields_and_recover(self):
        env = dict(os.environ, HOME=str(self.home), XDG_RUNTIME_DIR=str(self.home),
                   DBUS_SESSION_BUS_ADDRESS="disabled:", GSETTINGS_BACKEND="keyfile",
                   QT_QPA_PLATFORM="offscreen", QT_QPA_PLATFORMTHEME="generic", QT_STYLE_OVERRIDE=QT_STYLE)
        for folder in ("CONFIG", "CACHE", "STATE", "DATA"):
            env[f"XDG_{folder}_HOME"] = str(self.home / folder.lower())
        path = self.home / "data/themebridge/.themebridge-integration.json"
        path.parent.mkdir(parents=True)

        def check(style, content, reason, field):
            theme, variant = style[5:].split("-", 1)
            # 保留原始 JSON 数字和重复键，避免测试先在 Python 中将错误清除。
            selection = json.dumps(dict(theme=theme, variant=variant, style=style))[:-1]
            path.write_text('{"version":1,"selection":' + selection + ',"profile":' + content + '}}')
            for qt in ("qt5", "qt6"):
                with self.subTest(qt=qt, style=style, field=field):
                    env["QT_PLUGIN_PATH"] = str(BUNDLE / "qt" / qt)
                    result = subprocess.check_output([BUNDLE / "samples" / qt, "--diagnose"],
                                                     env=env, cwd=self.home, timeout=15)
                    report = json.loads(result)
                    self.assertEqual(report["requestedTheme"], style)
                    self.assertEqual(report["fallbackReason"], reason)
                    self.assertEqual(report["validationField"], field)
                    self.assertEqual(report["styleId"], self.builtins.default if reason else style)

        for style, profile, reason, field in self.profiles():
            check(style, json.dumps(profile), reason, field)
        check(STYLE, "{" + " " * 16384 + json.dumps(self.profile)[1:], "invalid", "")
        check(STYLE, duplicate_ink(self.profile), "invalid", "palette.light.ink")
        body = json.dumps(changed(self.profile, "version", DELETE))[1:]
        check(STYLE, '{"version": 1, "version": 2, ' + body, "invalid", "version")
        check(STYLE, '{"version": 2e0, ' + body, "unsupported-version", "version")
        check(STYLE, '{"version": 2, "": 1, ' + body, "invalid", "''")
        check(STYLE, json.dumps(self.profile), "", "")
