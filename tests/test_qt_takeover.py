# SPDX-License-Identifier: GPL-3.0-or-later
"""在临时配置中运行环境生成器和普通 Qt 子进程，核对接管、冲突与恢复。"""
from contextlib import ExitStack
from dataclasses import replace
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from themebridge import diagnostics, qt_adapter, qt_login
from themebridge.core import BUNDLE, CATALOG
from themebridge.engines import KIRIGAMI_PLUGIN
from themebridge.integration import INTEGRATION_VERSION, MARKER, change_file

GENERATOR = Path("/usr/lib/systemd/user-environment-generators/30-systemd-environment-d-generator")
SAMPLES = Path(__file__).resolve().parents[1] / "themebridge/samples"
USER = """QT_PLUGIN_PATH="/my qt/plugins:/other"
QML_IMPORT_PATH="/my qt/qml"
QML2_IMPORT_PATH="/my qt/legacy"
QT_STYLE_OVERRIDE=QtAdwaita
QT_QUICK_CONTROLS_STYLE=QtAdwaita
QT_QPA_PLATFORMTHEME=generic
QT_SCALE_FACTOR=1.5
QT_QPA_PLATFORM=offscreen
"""


@unittest.skipUnless(GENERATOR.is_file(), "需要 systemd 登录环境生成器")
class QtTakeoverTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.home / "config"
        self.folder = self.config / "environment.d"
        self.folder.mkdir(parents=True)
        self.bundle = self.home / "程序 副本"
        for item in qt_adapter.targets("deploy"):
            for path in item.paths(self.bundle, ""):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("test")
        self.env = dict(HOME=str(self.home), XDG_CONFIG_HOME=str(self.config),
                        XDG_DATA_HOME=str(self.home / "data"), XDG_RUNTIME_DIR=str(self.home),
                        LANG="C.UTF-8", DBUS_SESSION_BUS_ADDRESS="disabled:", GSETTINGS_BACKEND="memory")

    def generated(self):
        result = subprocess.check_output([GENERATOR], env=self.env, text=True, timeout=5)
        return dict(line.split("=", 1) for line in shlex.split(result) if line.startswith(("QT_", "QML")))

    def prepare(self, previous=None):
        return qt_adapter.preflight(self.bundle, self.config, self.generated(), previous=previous)

    def state(self, name):
        return dict(config=str(self.config), bundle=str(self.bundle), qt_hidpi=True, qt_login=name)

    @staticmethod
    def commit(plan):
        with ExitStack() as rollback:
            for change in plan.changes:
                change_file(*change, rollback)
            rollback.pop_all()

    def test_clean_and_third_party_configs_recovered_byte_for_byte(self):
        for file in ("80-user.conf", "99-z-user.conf"):
            with self.subTest(file=file):
                user = self.folder / file
                user.write_text(USER)
                baseline = self.generated()
                plan = self.prepare()
                self.assertTrue(plan.needs_confirmation)
                self.assertEqual({item.framework for item in plan.issues}, {"qt5", "qt6", "quick", "kirigami"})
                expected = qt_login.LOGIN_FILE if file == "80-user.conf" else qt_login.LATE_LOGIN_FILE
                self.assertEqual(plan.path.name, expected)
                self.assertEqual(list(self.folder.iterdir()), [user])
                self.commit(plan)
                state = self.state(expected)
                self.assertEqual(qt_login.managed_login(self.config, state), (plan.path, plan.text))
                active = self.generated()
                for key, value in qt_login.application_environment(self.bundle, baseline).items():
                    self.assertEqual(active[key], value)
                again = self.prepare(state)
                self.assertFalse(again.needs_confirmation)
                self.commit(again)
                self.assertEqual(self.generated(), active)
                self.assertEqual(user.read_text(), USER)
                with ExitStack() as rollback:
                    change_file(plan.path, plan.text, None, rollback)
                    self.assertEqual(self.generated(), baseline)
                    rollback.pop_all()
                user.unlink()

    def test_old_template_upgrade_late_conflict_and_rollback(self):
        old = self.folder / qt_login.LOGIN_FILE
        state = dict(config=str(self.config), bundle="/previous")
        original = qt_login.login_environment(Path("/previous"), hidpi=False)
        old.write_text(original)
        (self.folder / "99-z-user.conf").write_text(USER)
        plan = self.prepare(state)
        self.assertEqual(plan.path.name, qt_login.LATE_LOGIN_FILE)
        self.assertEqual(plan.changes[-1], (old, original, None))
        with ExitStack() as rollback:
            for change in plan.changes:
                change_file(*change, rollback)
            self.assertFalse(old.exists())
            self.assertNotIn("/previous", self.generated()["QT_PLUGIN_PATH"])
        self.assertEqual(old.read_text(), original)
        self.assertFalse(plan.path.exists())
        old.write_text("changed")
        with self.assertRaisesRegex(RuntimeError, "已改动"):
            self.prepare(state)
        self.assertEqual(old.read_text(), "changed")

    def test_collision_late_override_and_symlinks_are_not_replaced(self):
        (self.folder / "99-z-user.conf").write_text(USER)
        path = self.folder / qt_login.LATE_LOGIN_FILE
        path.write_text("personal")
        with self.assertRaisesRegex(RuntimeError, "占用"):
            self.prepare()
        self.assertEqual(path.read_text(), "personal")
        path.unlink()
        path.symlink_to(self.folder / "99-z-user.conf")
        with self.assertRaisesRegex(RuntimeError, "符号链接"):
            self.prepare()
        self.assertTrue(path.is_symlink())
        path.unlink()
        (self.folder / "zzz.conf").write_text("QT_STYLE_OVERRIDE=Fusion\n")
        with self.assertRaisesRegex(RuntimeError, "QT_STYLE_OVERRIDE"):
            self.prepare()
        self.assertFalse(path.exists())
        with self.assertRaisesRegex(RuntimeError, "记录无效"):
            qt_login.managed_login(self.config, self.state("../personal"))

    def test_unverified_or_changed_input_cannot_be_applied(self):
        with patch.object(qt_adapter, "_GENERATOR", self.home / "missing"):
            with self.assertRaisesRegex(RuntimeError, "无法核对"):
                self.prepare()
        plan = self.prepare()
        self.assertFalse(plan.needs_confirmation)
        plan.path.write_text("personal")
        with self.assertRaisesRegex(RuntimeError, "已更改"):
            self.commit(plan)
        self.assertEqual(plan.path.read_text(), "personal")

    def test_session_override_after_a_correct_login_remains_a_conflict(self):
        # 模拟后续登录脚本的覆盖。环境生成器的正确结果不能替代入口复查。
        plan = self.prepare()
        self.commit(plan)
        original = self.generated()
        session = original | dict(QT_STYLE_OVERRIDE="QtAdwaita", QT_QUICK_CONTROLS_STYLE="QtAdwaita")
        new = qt_adapter.preflight(self.bundle, self.config, session, previous=self.state(plan.path.name))
        self.assertTrue(new.needs_confirmation)
        self.assertEqual({issue.source for issue in new.issues}, {"session"})
        target = diagnostics.TakeoverTarget("quick", "terminal", "adwaita", "soft", str(self.bundle), "s1")
        self.assertEqual(qt_login.entry_evidence(target, original).outcome, "match")
        self.assertEqual(qt_login.entry_evidence(target, session, after_login=True).outcome, "conflict")
        self.assertEqual(session["QT_STYLE_OVERRIDE"], "QtAdwaita")

    def test_late_user_style_change_requires_a_choice_before_reapplying(self):
        plan = self.prepare()
        self.commit(plan)
        first_session = self.generated()
        (self.folder / "99-z-user.conf").write_text("QT_STYLE_OVERRIDE=Fusion\n")
        new = qt_adapter.preflight(self.bundle, self.config, first_session, previous=self.state(plan.path.name))
        self.assertEqual(new.path.name, qt_login.LATE_LOGIN_FILE)
        self.assertTrue(new.needs_confirmation)
        self.assertEqual(plan.path.read_text(), plan.text)
        self.assertFalse(new.path.exists())

    def test_missing_optional_component_does_not_disable_quick(self):
        plugin = self.bundle / KIRIGAMI_PLUGIN
        plugin.unlink()
        plan = self.prepare()
        self.assertEqual([(x.framework, x.action) for x in plan.issues], [("kirigami", "absent")])
        plugin.touch()
        with self.assertRaisesRegex(RuntimeError, "Kirigami"):
            self.prepare()
        plugin.unlink()
        (self.bundle / "qt/qml/ThemeBridgeQt/Button.qml").unlink()
        with self.assertRaisesRegex(RuntimeError, "Quick"):
            self.prepare()

    @unittest.skipUnless(shutil.which("qml6") and (BUNDLE / KIRIGAMI_PLUGIN).is_file()
                         and (BUNDLE / "samples/qt5").is_file(), "需要 Qt 完整构建和 qml6")
    def test_normal_inherited_launch_with_legacy_qml_shadow_and_recovery(self):
        # 旧 QML2 路径中的同名模块会先于普通 QML 导入目录取用。
        legacy = self.home / "older"
        shadow = legacy / "ThemeBridgeQt"
        shutil.copytree(BUNDLE / "qt/qml/ThemeBridgeQt", shadow, ignore=shutil.ignore_patterns("*.so"))
        (shadow / "Button.qml").write_text("invalid")
        existing = self.folder / "99-z-existing.conf"
        existing.write_text(USER.replace("/my qt/legacy", str(legacy)))
        baseline = self.generated()
        marker = self.home / "data/themebridge" / MARKER
        marker.parent.mkdir(parents=True)
        marker.write_text(json.dumps({"version": INTEGRATION_VERSION, "selection": CATALOG.selection("soft")}))
        self.bundle = BUNDLE
        plan = self.prepare()
        self.commit(plan)
        # 不调用 application_environment、独立探针的 environment 或 themebridge run。
        logging = {"QT_FORCE_STDERR_LOGGING": "1", "QT_LOGGING_RULES": "qml.info=true"}
        child = self.env | self.generated() | logging
        for framework in ("qt5", "qt6", "quick", "kirigami"):
            with self.subTest(framework=framework):
                if framework in ("qt5", "qt6"):
                    command = [BUNDLE / "samples" / framework, "--diagnose"]
                else:
                    sample = "Diagnose.qml" if framework == "quick" else "DiagnoseKirigami.qml"
                    command = [shutil.which("qml6"), SAMPLES / sample]
                result = subprocess.run(command, env=child, capture_output=True, text=True, timeout=12)
                self.assertEqual(result.returncode, 0, result.stderr)
                if framework in ("qt5", "qt6"):
                    data = json.loads(result.stdout)
                else:
                    self.assertIn("ThemeBridge:", result.stderr)
                    data = json.loads(result.stderr.split("ThemeBridge:", 1)[1].splitlines()[0])
                    self.assertTrue(data["loaded"])
                self.assertEqual((data["styleId"], data["fallbackReason"]), ("soft", ""))
        with ExitStack() as rollback:
            change_file(plan.path, plan.text, None, rollback)
            self.assertEqual(self.generated(), baseline)
            rollback.pop_all()


class QtEntryTests(unittest.TestCase):
    def setUp(self):
        self.target = diagnostics.TakeoverTarget("qt5", "terminal", "adwaita", "soft", "/tmp/bundle", "s1")
        self.env = qt_login.application_environment(Path(self.target.bundle), dict(QML2_IMPORT_PATH="/user"))

    def test_combined_conflicts_only_affect_dependent_frameworks(self):
        for key, affected in (
                ("QT_STYLE_OVERRIDE", {"qt5", "qt6"}), ("QT_PLUGIN_PATH", {"qt5", "qt6", "kirigami"}),
                ("QML_IMPORT_PATH", {"quick", "kirigami"}), ("QML2_IMPORT_PATH", {"quick", "kirigami"}),
                ("QT_QUICK_CONTROLS_STYLE", {"quick", "kirigami"})):
            for framework in ("qt5", "qt6", "quick", "kirigami"):
                with self.subTest(key=key, framework=framework):
                    target = replace(self.target, framework=framework)
                    bad = self.env | {key: "/old:" + self.env[key]}
                    item = qt_login.entry_evidence(target, bad)
                    self.assertEqual(item.outcome, "conflict" if framework in affected else "match")
                    self.assertNotIn("/old", item.detail)
                    self.assertEqual(qt_login.entry_evidence(target, self.env).outcome, "match")
        bad = self.env | dict(QT_STYLE_OVERRIDE="QtAdwaita", QT_PLUGIN_PATH="/other")
        item = qt_login.entry_evidence(self.target, bad)
        self.assertIn("QT_STYLE_OVERRIDE", item.detail)
        self.assertIn("QT_PLUGIN_PATH", item.detail)

    def test_no_entry_evidence_or_no_session_yet(self):
        target = self.target
        self.assertEqual(qt_login.entry_evidence(target, None).outcome, "unknown")
        self.assertEqual(qt_login.entry_evidence(replace(target, entry="unknown"), self.env).outcome, "unknown")
        self.assertEqual(qt_login.entry_evidence(target, {}).outcome, "relogin")
        self.assertEqual(qt_login.entry_evidence(target, {}, after_login=True).outcome, "conflict")


class QtActivationTests(unittest.TestCase):
    def test_only_future_manager_service_keys_and_conditional_restore(self):
        original = dict(QT_STYLE_OVERRIDE="QtAdwaita", QT_QPA_PLATFORMTHEME="gtk3",
                        QML2_IMPORT_PATH="/legacy", QT_PLUGIN_PATH="/user", QT_SCALE_FACTOR="2",
                        UNRELATED="private")
        scope = "login1/bus1/manager1"
        bundle = Path("/opt/bundle")
        plan = qt_login.activation_plan(bundle, scope, original)
        self.assertNotIn("private", repr(plan))
        with self.assertRaisesRegex(RuntimeError, "会话"):
            plan.parameters("other", original)
        with self.assertRaisesRegex(RuntimeError, "已改变"):
            plan.parameters(scope, original | dict(QT_STYLE_OVERRIDE="Fusion"))

        def update(env, *, restore=False):
            unset, assignments = plan.parameters(scope, env, restore=restore)
            result = env.copy()
            for key in unset:
                del result[key]
            result.update(item.split("=", 1) for item in assignments)
            return result

        current = update(original)
        self.assertEqual(current, qt_login.application_environment(bundle, original))
        self.assertFalse(qt_login.activation_plan(bundle, scope, current).changes)
        self.assertEqual(update(current, restore=True), original)
        changed = current | dict(QT_STYLE_OVERRIDE="Fusion")
        self.assertEqual(update(changed, restore=True), original | dict(QT_STYLE_OVERRIDE="Fusion"))
