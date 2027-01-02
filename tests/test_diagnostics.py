# SPDX-License-Identifier: GPL-3.0-or-later
"""检查主题诊断的隔离、回退说明和修复后的实测结果。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from themebridge import diagnostics
from themebridge.catalog import load_catalog
from themebridge.engines import REGISTRY
from themebridge.packages import read_theme, register

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/harbor.tbtheme"


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        # 模拟探针时不依赖本地构建，真实应用通过独立进程测试。
        self.enterContext(patch.object(diagnostics.qt_adapter, "present", return_value=True))

    def test_optional_validation_field_is_safe_to_display(self):
        name = "ThemeBridge-external"
        report = {"requestedTheme": name, "styleId": "standard", "fallbackReason": "invalid"}

        def read(**extra):
            with patch.object(diagnostics, "_probe", return_value=json.dumps(report | extra)):
                return diagnostics.diagnose({"gtk-theme": name}, False)

        legacy = read()
        self.assertIn("格式或字段无效", legacy)
        self.assertEqual(read(validationField=""), legacy)
        self.assertIn("未返回有效的诊断信息", read(validationField=[]))
        unsafe = read(validationField="mix.extra\n\x1b[31m" + "x" * 256)
        self.assertIn("mix.extra", unsafe)
        self.assertEqual(unsafe.count("\n"), legacy.count("\n"))
        self.assertNotIn("\x1b", unsafe)
        self.assertNotIn("x" * 81, unsafe)

    def test_drawing_fallback_keeps_loaded_theme(self):
        result = dict(requestedTheme="standard", styleId="standard", fallbackReason="",
                      requestedDrawingStyle="future", drawingStyle="enhanced",
                      drawingFallbackReason="unknown-drawing-style")
        with patch.object(diagnostics, "_probe", return_value=json.dumps(result)):
            check = diagnostics._qt(result["requestedTheme"], {}, "qt6")
        self.assertFalse(check.has_problem)
        self.assertIn("已加载“Adwaita 标准”", check.details)
        self.assertIn("未知绘制风格 future，模板回退到 enhanced", check.details)

    def test_incomplete_reports_are_not_success(self):
        theme = "ThemeBridge-soft-blue"
        current = {"gtk-theme": theme, "accent-color": "blue", "color-scheme": "default"}
        homes = set()

        def probe(cmd, env, *, stderr=False):
            if stderr:
                return None
            homes.add(env["XDG_CONFIG_HOME"])
            if cmd[-1] == "--diagnose":
                if cmd[0].name == "qt5":
                    return None
                return json.dumps({"requestedTheme": "Other"})
            return "adwaita" if cmd[2] == "3" else "invalid"

        data = self.enterContext(tempfile.TemporaryDirectory())
        with patch.dict(os.environ, XDG_DATA_HOME=data), patch.object(diagnostics, "_probe", side_effect=probe):
            report = diagnostics.check_theme(current, False)
        self.assertIn("GTK 3", report.problems)
        self.assertNotIn("Qt", report.problems)
        result = report.details
        self.assertIn("Qt 5 Widgets　无法实测", result)
        self.assertIn("未返回有效的诊断信息", result)
        self.assertIn("GTK 3　回退到系统 Adwaita", result)
        self.assertIn("GTK 4　样式表不完整", result)
        self.assertNotIn("已加载", result)
        self.assertEqual(len(homes), 1)
        self.assertFalse(Path(homes.pop()).exists())

    def test_slow_gtk_does_not_hide_other_results(self):
        theme = "ThemeBridge-blue"

        def run(cmd, **kwargs):
            if cmd[-1] == "--diagnose":
                return subprocess.CompletedProcess(cmd, 0, json.dumps({
                    "requestedTheme": theme, "styleId": "enhanced", "fallbackReason": ""}))
            if len(cmd) == 2:
                return subprocess.CompletedProcess(cmd, 0, "", "")
            if cmd[2] == "3":
                raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
            return subprocess.CompletedProcess(cmd, 0, "ok")

        data = self.enterContext(tempfile.TemporaryDirectory())
        with patch.dict(os.environ, XDG_DATA_HOME=data), patch("subprocess.run", side_effect=run):
            report = diagnostics.check_theme({"gtk-theme": theme}, False)
        self.assertFalse(report.problems)
        result = report.details
        self.assertIn("GTK 3　检查超时", result)
        self.assertIn("GTK 4　已加载", result)
        self.assertIn("Qt 5/6 Widgets　已加载", result)

    def test_link_to_another_variant_is_not_a_match(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "themes").mkdir()
        name = "ThemeBridge-blue"
        (root / "themes" / name).symlink_to(root / "themebridge/themes/ThemeBridge-soft-blue")
        with patch.object(diagnostics, "_probe") as probe:
            report = diagnostics._gtk("4", name, "Adwaita 染色", root, {})
            self.assertTrue(report.has_problem)
            self.assertIn("主题链接指向其他目录", report.details)
            probe.assert_not_called()

    def test_only_confirmed_load_problems_trigger_feedback(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=data))
        theme = "ThemeBridge-blue"

        def probe(cmd, env, *, stderr=False):
            if stderr:
                return None
            if cmd[-1] == "--diagnose":
                if reason is None:
                    return None
                return json.dumps({"requestedTheme": name, "styleId": "enhanced",
                                   "fallbackReason": reason if cmd[0].name == "qt5" else ""})
            return gtk if cmd[2] == "4" else "ok"

        for name, contrast, reason, gtk, problem in (
                (theme, False, "", "ok", False),
                (theme, False, None, "no-display", False),
                (theme, True, "high-contrast", "invalid", False),
                ("Adwaita", False, "not-applied", "missing", False),
                ("Adwaita", False, "invalid", "missing", True),
                (theme, False, "missing", "ok", True),
                (theme, False, "invalid", "no-display", True),
                (theme, False, "", "missing", True),
                (theme, False, "", "mismatch", True)):
            with self.subTest(name=name, contrast=contrast, reason=reason, gtk=gtk):
                with patch.object(diagnostics, "_probe", side_effect=probe):
                    current = {"gtk-theme": name}
                    report = diagnostics.check_theme(current, contrast)
                    self.assertEqual(bool(report.problems), problem, report.details)
                    self.assertNotIn("已加载", report.problems)
                    self.assertEqual(report.details, diagnostics.diagnose(current, contrast))

    @unittest.skipUnless((ROOT / "build/bundle/samples/qt6").is_file(), "请先构建主题包")
    def test_status_probes_real_plugins_without_repairing_the_profile(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        env = dict(os.environ, HOME=str(home), GSETTINGS_BACKEND="keyfile",
                   DBUS_SESSION_BUS_ADDRESS="disabled:", XDG_RUNTIME_DIR=str(home))
        for folder in ("CONFIG", "DATA", "CACHE", "STATE"):
            env[f"XDG_{folder}_HOME"] = str(home / folder.lower())
        for key in ("DISPLAY", "WAYLAND_DISPLAY"):
            env.pop(key, None)

        def run(*args):
            return subprocess.check_output(args, env=env, cwd=home, text=True, timeout=20)

        cli = ROOT / "bin/themebridge"
        qml = []
        if shutil.which("qml6"):
            qml = [REGISTRY[key].name for key in ("quick", "kirigami")
                   if not REGISTRY[key].uninstalled(diagnostics.BUNDLE)]
        run(cli, "import", SAMPLE)
        catalog = load_catalog(ROOT)
        style = register(catalog, read_theme(SAMPLE))
        name = catalog.theme_name("blue", False, style)
        run("gsettings", "set", "org.gnome.desktop.interface", "gtk-theme", name)
        settings = home / "config/glib-2.0/settings/keyfile"
        self.assertEqual(run(cli, "status").count("尚未应用主题"), 1)
        run(cli, "apply", "--style", style)
        profile = home / "data/themebridge" / diagnostics.MARKER
        original = settings.read_bytes()
        record = json.loads(profile.read_text())
        valid = record["selection"]["profile"]

        def snapshot(values):
            return json.dumps(record | {"selection": record["selection"] | {"profile": values}})

        invalid = valid | {"mix": valid["mix"] | {"hover": True}}
        for content, explanation in (
                (json.dumps({k: v for k, v in record.items() if k != "selection"}), "缺少变体"),
                (snapshot("bad"), "格式或字段无效"),
                (snapshot(invalid), "请检查字段 mix.hover")):
            with self.subTest(explanation=explanation):
                profile.write_text(content)
                report = run(cli, "status")
                self.assertIn("请求主题　“海港 晨潮”", report)
                self.assertIn("Qt 5/6 Widgets　回退到“Adwaita 标准”", report)
                for target in qml:
                    self.assertIn(f"{target}　回退到“Adwaita 标准”", report)
                self.assertIn(explanation, report)
                self.assertEqual(profile.read_text(), content)
                self.assertEqual(settings.read_bytes(), original)

        contrast = ("gsettings", "set", "org.gnome.desktop.a11y.interface", "high-contrast")
        run(*contrast, "true")
        report = run(cli, "status")
        self.assertIn("系统高对比度覆盖配色", report)
        for target in qml:
            self.assertIn(f"{target}　系统高对比度覆盖配色", report)
        self.assertNotIn("不支持此版本", report)
        self.assertNotIn("请检查字段", report)
        run(*contrast, "false")
        profile.write_text(snapshot(valid | {"drawingStyle": "future"}))
        detail = run(cli, "status")
        self.assertIn("Qt 5/6 Widgets　已加载“海港 晨潮”，未知绘制风格 future，模板回退到 enhanced", detail)
        for target in qml:
            self.assertIn(f"{target}　已加载“海港 晨潮”，未知绘制风格 future，模板回退到 enhanced", detail)
        profile.write_text(snapshot(valid))
        run("gsettings", "set", "org.gnome.desktop.interface", "gtk-theme", "Adwaita")
        report = run(cli, "status")
        self.assertIn("Qt 5/6 Widgets　已加载“海港 晨潮”", report)
        for target in qml:
            self.assertIn(f"{target}　已加载“海港 晨潮”", report)
        self.assertNotIn("回退到", report)
        self.assertNotIn("请检查字段", report)
