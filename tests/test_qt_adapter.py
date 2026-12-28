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

from themebridge import diagnostics, qt_adapter
from themebridge.engines import REGISTRY

GENERATOR = Path("/usr/lib/systemd/user-environment-generators/30-systemd-environment-d-generator")


class QtAdapterTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.bundle = self.home / "新的 安装目录"
        self.targets = qt_adapter.targets("deploy")
        self.quick = REGISTRY["quick"]

    def test_environment_is_per_target_and_keeps_parent_unchanged(self):
        self.assertEqual([t.key for t in self.targets], ["qt5", "qt6", "quick"])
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

    @unittest.skipUnless(GENERATOR.is_file(), "未安装 systemd 环境生成器")
    def test_login_paths_extend_user_settings_without_empty_entries(self):
        config = self.home / "config"
        folder = config / "environment.d"
        folder.mkdir(parents=True)
        (folder / "99-themebridge.conf").write_text(qt_adapter.login_environment(self.bundle))
        for plugins, qml in (("", ""), ("/my qt/plugins:/other", "/my qt/qml")):
            with self.subTest(plugins=plugins):
                (folder / "80-existing.conf").write_text(
                    f'QT_PLUGIN_PATH="{plugins}"\nQML_IMPORT_PATH="{qml}"\n' if plugins else "")
                output = subprocess.check_output([GENERATOR], text=True, timeout=10,
                                                 env=dict(HOME=str(self.home), XDG_CONFIG_HOME=str(config)))
                values = dict(line.split("=", 1) for line in shlex.split(output)
                              if line.startswith(("QT_", "QML_")))
                expected = [str(self.bundle / "qt" / version) for version in ("qt6", "qt5")]
                self.assertEqual(values["QT_PLUGIN_PATH"].split(":"), expected + (plugins.split(":") if plugins else []))
                self.assertEqual(values["QML_IMPORT_PATH"], str(self.bundle / "qt/qml") + (":" + qml if qml else ""))
                self.assertEqual(values["QT_STYLE_OVERRIDE"], "ThemeBridgeQt")
                self.assertEqual(values["QT_QUICK_CONTROLS_STYLE"], "ThemeBridgeQt")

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
                        with self.assertRaisesRegex(RuntimeError, "预览文件不完整"):
                            qt_adapter.preview_command(self.bundle, target)
                        check = qt_adapter.diagnose(self.bundle, target, {}, None, probe, str)
                        self.assertTrue(check.has_problem)
                        self.assertIn(str(path.relative_to(self.bundle)), check.details)
                        path.write_text("plugin")
        probe.assert_not_called()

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
