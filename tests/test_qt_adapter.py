# SPDX-License-Identifier: GPL-3.0-or-later
"""在临时目录复核 Qt 插件、独立预览、登录搜索路径和真实 Controls 加载。"""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from themebridge import diagnostics, qt_adapter, qt_login
from themebridge.engines import KIRIGAMI_PLUGIN, REGISTRY

GENERATOR = Path("/usr/lib/systemd/user-environment-generators/30-systemd-environment-d-generator")


class QtAdapterTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.bundle = self.home / "新的 安装目录"
        self.targets = qt_adapter.targets("deploy")
        self.quick = REGISTRY["quick"]
        self.kirigami = REGISTRY["kirigami"]

    def test_environment_is_per_target_and_keeps_parent_unchanged(self):
        self.assertEqual([t.key for t in self.targets], ["qt5", "qt6", "quick", "kirigami"])
        self.assertEqual(self.targets, qt_adapter.targets("diagnose"))
        self.assertEqual(self.targets, qt_adapter.targets("preview"))
        self.assertFalse(qt_adapter.targets("generate"))
        parent = dict(QT_STYLE_OVERRIDE="Fusion", QT_PLUGIN_PATH="/old/widgets",
                      QT_QUICK_CONTROLS_STYLE="Basic", QML_IMPORT_PATH="/old/qml",
                      QML2_IMPORT_PATH="/old/qml2", QT_QUICK_CONTROLS_CONF="old.conf")
        before = parent.copy()
        for target in self.targets:
            with self.subTest(target=target.key):
                child = qt_adapter.environment(self.bundle, target, parent)
                version = "qt5" if target.key == "qt5" else "qt6"
                self.assertEqual(child["QT_PLUGIN_PATH"], str(self.bundle / "qt" / version))
                self.assertEqual(child["QML_IMPORT_PATH"], str(self.bundle / "qt/qml"))
                self.assertEqual(child["QT_STYLE_OVERRIDE"], "ThemeBridgeQt")
                self.assertEqual(child["QT_QUICK_CONTROLS_STYLE"], "ThemeBridgeQt")
                self.assertNotIn("QML2_IMPORT_PATH", child)
                self.assertNotIn("QT_QUICK_CONTROLS_CONF", child)
                self.assertEqual(parent, before)

    def login_values(self, existing):
        config = self.home / "config"
        folder = config / "environment.d"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "99-themebridge.conf").write_text(qt_adapter.login_environment(self.bundle))
        (folder / "80-existing.conf").write_text(existing)
        output = subprocess.check_output([GENERATOR], text=True, timeout=10,
                                         env=dict(HOME=str(self.home), XDG_CONFIG_HOME=str(config)))
        return dict(line.split("=", 1) for line in shlex.split(output)
                    if line.startswith(("QT_", "QML_")))

    @unittest.skipUnless(GENERATOR.is_file(), "未安装 systemd 环境生成器")
    def test_login_paths_extend_user_settings_without_empty_entries(self):
        for plugins, qml in (("", ""), ("/my qt/plugins:/other", "/my qt/qml")):
            with self.subTest(plugins=plugins):
                values = self.login_values(
                    f'QT_PLUGIN_PATH="{plugins}"\nQML_IMPORT_PATH="{qml}"\n' if plugins else "")
                expected = [str(self.bundle / "qt" / version) for version in ("qt6", "qt5")]
                self.assertEqual(values["QT_PLUGIN_PATH"].split(":"), expected + (plugins.split(":") if plugins else []))
                self.assertEqual(values["QML_IMPORT_PATH"], str(self.bundle / "qt/qml") + (":" + qml if qml else ""))
                self.assertEqual(values["QT_STYLE_OVERRIDE"], "ThemeBridgeQt")
                self.assertEqual(values["QT_QUICK_CONTROLS_STYLE"], "ThemeBridgeQt")

    @unittest.skipUnless(GENERATOR.is_file(), "未安装 systemd 环境生成器")
    def test_login_scaling_preserves_explicit_choices(self):
        values = self.login_values("")
        self.assertEqual(values["QT_ENABLE_HIGHDPI_SCALING"], "1")
        self.assertEqual(values["QT_SCALE_FACTOR_ROUNDING_POLICY"], "PassThrough")
        self.assertFalse(values.get("QT_AUTO_SCREEN_SCALE_FACTOR"))
        for key in ("QT_FONT_DPI", "QT_SCALE_FACTOR", "QT_SCREEN_SCALE_FACTORS", "QT_DEVICE_PIXEL_RATIO"):
            self.assertNotIn(key, values)

        for key, value in (("QT_AUTO_SCREEN_SCALE_FACTOR", "0"), ("QT_ENABLE_HIGHDPI_SCALING", "0"),
                           ("QT_SCALE_FACTOR_ROUNDING_POLICY", "Floor"), ("QT_SCREEN_SCALE_FACTORS", "1.5;2"),
                           ("QT_SCALE_FACTOR", "2"), ("QT_DEVICE_PIXEL_RATIO", "2")):
            with self.subTest(key=key):
                values = self.login_values(f'{key}="{value}"\n')
                self.assertEqual(values[key], value)
                if key in ("QT_SCALE_FACTOR", "QT_SCREEN_SCALE_FACTORS", "QT_DEVICE_PIXEL_RATIO"):
                    self.assertEqual(values["QT_AUTO_SCREEN_SCALE_FACTOR"], "0")
                    self.assertEqual(values["QT_ENABLE_HIGHDPI_SCALING"], "1")

    def test_no_scaling_settings_without_qt5(self):
        with patch("themebridge.qt_login.plan", return_value={"qt": ("qt6", "quick")}):
            login = qt_adapter.login_environment(self.bundle)
            self.assertEqual(login, qt_adapter.login_environment(self.bundle, hidpi=False))
            self.assertIn("QT_STYLE_OVERRIDE", login)

    def test_launch_prepends_both_plugins_and_preserves_platform_and_scaling(self):
        parent = dict(QT_STYLE_OVERRIDE="Fusion", QT_QUICK_CONTROLS_STYLE="Basic",
                      QT_PLUGIN_PATH=f"/old:{self.bundle}/qt/qt6:/old", QML_IMPORT_PATH="/other",
                      QT_QPA_PLATFORMTHEME="gtk3", QT_SCALE_FACTOR="1.5", QT_QPA_PLATFORM="wayland")
        with self.assertRaisesRegex(RuntimeError, "文件不完整"):
            qt_adapter.launch_environment(self.bundle, parent)
        with patch.object(qt_adapter, "present", return_value=True):
            child = qt_adapter.launch_environment(self.bundle, parent)
        self.assertEqual(child["QT_PLUGIN_PATH"], f"{self.bundle}/qt/qt6:{self.bundle}/qt/qt5:/old")
        self.assertEqual(child["QML_IMPORT_PATH"], f"{self.bundle}/qt/qml:/other")
        self.assertEqual(parent["QT_STYLE_OVERRIDE"], "Fusion")
        for key in ("QT_QPA_PLATFORMTHEME", "QT_SCALE_FACTOR", "QT_QPA_PLATFORM"):
            self.assertEqual(child[key], parent[key])
        self.assertEqual(child, qt_login.application_environment(self.bundle, child))
        self.assertFalse(qt_login.session_check(self.bundle, child).has_problem)

    def test_overridden_login_is_separate_from_a_successful_probe(self):
        correct = qt_login.application_environment(self.bundle, {})
        self.assertFalse(qt_login.session_check(self.bundle, {}).has_problem)
        self.assertIn("重新登录", qt_login.session_check(self.bundle, {}).details)
        for key in ("QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE", "QT_PLUGIN_PATH", "QML_IMPORT_PATH"):
            for value in ("", "Other", "/other:" + correct[key]):
                with self.subTest(key=key, value=value):
                    report = qt_login.session_check(self.bundle, correct | {key: value})
                    self.assertTrue(report.has_problem)
                    self.assertIn(key, report.details)
                    self.assertIn("themebridge run", report.details)
                    self.assertNotIn(value or "已加载", report.details)

    def test_missing_plugin_stops_preview_and_diagnosis_before_launch(self):
        probe = Mock()
        with patch.object(qt_adapter.shutil, "which", return_value="qml6"):
            for target in self.targets:
                files = target.paths(self.bundle, "")
                if target.sample:
                    sample = self.bundle / target.sample
                    sample.parent.mkdir(parents=True, exist_ok=True)
                    sample.write_text("sample")
                for path in files:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("plugin")
                for path in files:
                    with self.subTest(target=target.key, missing=path.name):
                        path.unlink()
                        optional = path == self.bundle / KIRIGAMI_PLUGIN
                        with self.assertRaisesRegex(RuntimeError, "未安装" if optional else "预览文件不完整"):
                            qt_adapter.preview_command(self.bundle, target)
                        check = qt_adapter.diagnose(self.bundle, target, {}, None, probe, str)
                        self.assertEqual(check.has_problem, not optional)
                        self.assertIn("未安装可选插件" if optional else str(path.relative_to(self.bundle)), check.details)
                        path.write_text("plugin")
        probe.assert_not_called()

    def test_kirigami_missing_broken_or_fallback_is_independent_of_quick(self):
        probe = Mock()
        def check():
            return qt_adapter.diagnose(self.bundle, self.kirigami, {}, "soft", probe, str)

        plugin = self.bundle / KIRIGAMI_PLUGIN
        plugin.parent.mkdir(parents=True)
        self.assertFalse(check().has_problem)
        plugin.touch()
        self.assertTrue(check().has_problem)
        probe.assert_not_called()
        plugin.write_bytes(b"test")
        for path in self.quick.paths(self.bundle, ""):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"test")
        with patch("shutil.which", return_value=None):
            self.assertIn("未找到 qml6", check().details)
        with patch("shutil.which", return_value="qml6"):
            probe.return_value = 'ThemeBridge:{"loaded":false}'
            fallback = check()
            self.assertTrue(fallback.has_problem)
            self.assertIn("回退到 Kirigami", fallback.details)
            self.assertEqual(probe.call_args.args[1]["QT_PLUGIN_PATH"], str(self.bundle / "qt/qt6"))
            probe.return_value = 'ThemeBridge:{"loaded":true}'
            self.assertIn("未返回有效", check().details)

    @unittest.skipUnless(shutil.which("qml6") and (diagnostics.BUNDLE / KIRIGAMI_PLUGIN).is_file(),
                         "需要 qml6 和已构建的 Kirigami 平台插件")
    def test_real_kirigami_detects_platform_fallback_with_working_quick(self):
        env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.home),
                   XDG_CACHE_HOME=str(self.home), XDG_DATA_HOME=str(self.home),
                   XDG_RUNTIME_DIR=str(self.home), GSETTINGS_BACKEND="memory",
                   DBUS_SESSION_BUS_ADDRESS="disabled:")
        # 只让 Qt 看见常规 Quick 控件及其主题，验证探针不会把默认平台误报为成功。
        def without_platform(command, child, **kwargs):
            child["QT_PLUGIN_PATH"] = str(self.bundle)
            return diagnostics._probe(command, child, **kwargs)

        bundle = diagnostics.BUNDLE
        normal = qt_adapter.diagnose(bundle, self.kirigami, env, None, diagnostics._probe, str)
        self.assertIn("尚未应用主题", normal.details)
        quick = qt_adapter.diagnose(bundle, self.quick, env, None, without_platform, str)
        self.assertIn("尚未应用主题", quick.details)
        fallback = qt_adapter.diagnose(bundle, self.kirigami, env, None, without_platform, str)
        self.assertTrue(fallback.has_problem)
        self.assertIn("回退到 Kirigami", fallback.details)

    def test_missing_qml_runner_is_inconclusive(self):
        with patch.object(qt_adapter, "present", return_value=True), patch("shutil.which", return_value=None):
            check = qt_adapter.diagnose(self.bundle, self.quick, {}, None, None, str)
        self.assertFalse(check.has_problem)
        self.assertIn("未找到 qml6", check.details)

    @unittest.skipUnless(shutil.which("qml6") and (diagnostics.BUNDLE / "qt/qml").is_dir(),
                         "需要 qml6 和已构建的 Quick 样式")
    def test_real_quick_controls_detects_basic_even_with_theme_plugin(self):
        env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.home),
                   XDG_CACHE_HOME=str(self.home), XDG_DATA_HOME=str(self.home),
                   XDG_RUNTIME_DIR=str(self.home), GSETTINGS_BACKEND="memory",
                   DBUS_SESSION_BUS_ADDRESS="disabled:", QT_QUICK_CONTROLS_STYLE="Basic")
        for key in ("DISPLAY", "WAYLAND_DISPLAY"):
            env.pop(key, None)

        def basic(command, child, **kwargs):
            child["QT_QUICK_CONTROLS_STYLE"] = "Basic"
            return diagnostics._probe(command, child, **kwargs)

        loaded = qt_adapter.diagnose(diagnostics.BUNDLE, self.quick, env, None, diagnostics._probe, str)
        self.assertIn("尚未应用主题", loaded.details)
        fallback = qt_adapter.diagnose(diagnostics.BUNDLE, self.quick, env, None, basic, str)
        self.assertTrue(fallback.has_problem)
        self.assertIn("Controls 未使用 ThemeBridgeQt", fallback.details)
