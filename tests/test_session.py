# SPDX-License-Identifier: GPL-3.0-or-later
"""以隔离家目录和模拟的双层用户服务环境验证快速重登，禁止连接宿主总线。"""
from dataclasses import asdict
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from gi.repository import GLib

from themebridge import core, feedback, integration, session
from themebridge.engines import GTK3_MODULE, GTK4_LOADER


class Manager:
    """模拟 systemd 的生成器环境和覆盖层。完整重登开启新实例，快速重登保留两层。"""
    def __init__(self, store, scope="first"):
        self.store = store
        self.scope = scope
        self.client = {"UNRELATED": "keep"}
        self.reloads = 0
        self.writes = []
        self.generated = self.files()

    def files(self):
        return session._generated(integration._login_snapshot(self.store.config))

    def connect(self, config, data):
        self.initial = self.read()
        return self

    def read(self):
        return {k: v for k, v in (self.generated | self.client).items() if k in session._KEYS}

    def reload(self):
        self.reloads += 1
        self.generated = self.files()

    def update(self, unset, assignments):
        self.writes.append((unset, assignments))
        for key in unset:
            self.client.pop(key, None)
        self.client.update(item.split("=", 1) for item in assignments)


class SessionScopeTests(unittest.TestCase):
    def test_local_scope_rejects_test_settings_and_nonstandard_bus_before_connecting(self):
        uid = os.getuid()
        runtime = f"/run/user/{uid}"
        env = dict(HOME="/isolated", XDG_RUNTIME_DIR=runtime, DBUS_SESSION_BUS_ADDRESS=f"unix:path={runtime}/bus")
        with patch.object(session.Gio.DBusConnection, "new_for_address_sync") as connect:
            for other in (dict(GSETTINGS_BACKEND="memory"), dict(GSETTINGS_BACKEND="keyfile"),
                          dict(DBUS_SESSION_BUS_ADDRESS="disabled:"), dict(XDG_RUNTIME_DIR="/isolated"),
                          dict(DBUS_SESSION_BUS_ADDRESS="unix:path=/private/bus"), {}):
                with self.subTest(other=other), patch.dict(os.environ, env | other, clear=True):
                    self.assertIsNone(session.connect(Path("/config"), Path("/data")))
            connect.assert_not_called()

    def test_bus_binds_owner_user_and_xdg_paths_and_filters_result(self):
        bus = Mock()
        owner = ":1.17"
        uid = os.getuid()
        home = Path("/isolated")
        env = ["HOME=/isolated", "XDG_RUNTIME_DIR=/private", "QT_PLUGIN_PATH=/a b:/c=d", "UNRELATED=private"]

        def reply(*args):
            method = args[3]
            if method == "GetNameOwner":
                return GLib.Variant("(s)", (owner,))
            if method == "GetConnectionUnixUser":
                return GLib.Variant("(u)", (uid,))
            if method == "GetId":
                self.assertIsNone(args[4])
                return GLib.Variant("(s)", ("bus",))
            if method == "Get":
                return GLib.Variant("(v)", (GLib.Variant("as", env),))
            return GLib.Variant("()", ())

        with patch.dict(os.environ, HOME=str(home), XDG_RUNTIME_DIR="/private"):
            bus.call_sync.side_effect = reply
            manager = session.UserManager(bus, home / ".config", home / ".local/share")
            self.assertEqual(manager.initial, {"QT_PLUGIN_PATH": "/a b:/c=d"})
            manager.update(["GTK_THEME"], ["QT_PLUGIN_PATH=/test"])
            call = bus.call_sync.call_args.args
            self.assertEqual((call[0], call[3]), (owner, "UnsetAndSetEnvironment"))
            self.assertEqual(call[4].unpack(), (["GTK_THEME"], ["QT_PLUGIN_PATH=/test"]))
            with self.assertRaisesRegex(RuntimeError, "目录"):
                session.UserManager(bus, home / "other", home / ".local/share")
            self.assertEqual(manager.scope, "bus:1.17")
            with self.assertRaisesRegex(ValueError, "无关"):
                manager.update(["PATH"], [])
            uid += 1
            with self.assertRaisesRegex(RuntimeError, "归属"):
                session.UserManager(bus, home / ".config", home / ".local/share")
            owner = ":1.19"
            with self.assertRaisesRegex(RuntimeError, "更换"):
                manager.reload()
            self.assertNotIn("Reload", [x.args[3] for x in bus.call_sync.call_args_list])


@unittest.skipUnless((core.BUNDLE / "tokens.json").is_file(), "请先构建主题包")
class SessionTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        env = dict(HOME=str(home), GSETTINGS_BACKEND="memory", DBUS_SESSION_BUS_ADDRESS="disabled:",
                   XDG_CONFIG_HOME=str(home / "config"), XDG_DATA_HOME=str(home / "data"),
                   XDG_CACHE_HOME=str(home / "cache"), XDG_RUNTIME_DIR=str(home))
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.assertEqual(core.Gio.SettingsBackend.get_default().__gtype__.name, "GMemorySettingsBackend")
        self.store = integration.DesktopIntegration(core.Desktop())
        self.addCleanup(self.store.desktop.write, self.store.desktop.explicit())
        self.manager = Manager(self.store)
        self.connect = self.enterContext(patch.object(session, "connect", side_effect=self.manager.connect))
        self.external = self.store.environment.with_name("80-existing.conf")
        self.module = str(core.BUNDLE / GTK3_MODULE)

    def existing(self):
        self.external.parent.mkdir(parents=True, exist_ok=True)
        self.external.write_text('QT_PLUGIN_PATH="/my qt/plugins:/other"\nQML_IMPORT_PATH="/my qt/qml"\n'
                                 'QT_STYLE_OVERRIDE=Fusion\nQT_QUICK_CONTROLS_STYLE=Basic\n')
        self.manager.generated = self.manager.files()

    def apply(self, style="soft"):
        plan = self.store.preflight(style=style)
        self.store.apply(style=style, confirmation=plan.token)
        return plan

    def test_gio_override_and_later_additions_are_reversible(self):
        self.manager.client["GIO_EXTRA_MODULES"] = "/third party:/local"
        self.apply()
        prefix = str((core.BUNDLE / GTK4_LOADER).parent)
        self.assertEqual(self.manager.read()["GIO_EXTRA_MODULES"], prefix + ":/third party:/local")
        self.apply("enhanced")
        self.assertEqual(self.manager.read()["GIO_EXTRA_MODULES"], prefix + ":/third party:/local")
        self.manager.client["GIO_EXTRA_MODULES"] += ":/later"
        self.store.restore()
        self.assertEqual(self.manager.read()["GIO_EXTRA_MODULES"], "/third party:/local:/later")

    def test_missing_settings_no_spurious_confirmation_no_residue(self):
        plan = self.apply()
        self.assertFalse(plan.needs_confirmation)
        self.assertEqual(plan.activation, "refresh")
        self.assertEqual(self.manager.read()["GTK3_MODULES"], self.module)
        self.assertEqual(self.manager.read()["QT_STYLE_OVERRIDE"], "ThemeBridgeQt")
        self.assertNotIn("UNRELATED", self.store.marker.read_text())
        self.assertEqual(self.apply("enhanced").activation, "unchanged")
        self.assertEqual(self.manager.reloads, 1)
        self.store.restore()
        self.assertEqual(self.manager.read(), {})
        self.assertEqual(self.manager.client, {"UNRELATED": "keep"})

    def test_quick_apply_full_login_switch_and_quick_restore_with_shadowing(self):
        self.existing()
        original = self.manager.read()
        plan = self.store.preflight(style="soft")
        self.assertTrue(plan.needs_confirmation)
        self.assertIn("用户服务管理器", feedback.plan_text(plan))
        self.assertNotIn("/my qt", json.dumps(asdict(plan)))
        self.assertEqual(self.manager.reloads, 0)
        with self.assertRaises(integration.ConfirmationRequired):
            self.store.apply(style="soft")
        self.assertEqual(self.manager.read(), original)
        self.manager.client.update(original)
        self.store.apply(style="soft", confirmation=plan.token)
        active = self.manager.read()
        self.assertEqual(active["QT_PLUGIN_PATH"], f"{core.BUNDLE}/qt/qt6:{core.BUNDLE}/qt/qt5:/my qt/plugins:/other")
        self.assertEqual(active["QML_IMPORT_PATH"], f"{core.BUNDLE}/qt/qml:/my qt/qml")
        self.assertEqual(active["QT_QUICK_CONTROLS_STYLE"], "ThemeBridgeQt")
        self.assertEqual(active["GTK3_MODULES"], self.module)
        self.assertTrue(self.manager.writes)
        self.manager = Manager(self.store, "second")
        self.connect.side_effect = self.manager.connect
        self.assertEqual(self.manager.read(), active)
        self.manager.client.update(active)
        self.apply("enhanced")
        self.store.restore()
        self.assertEqual(self.manager.read(), original)
        self.assertNotIn("GTK3_MODULES", self.manager.client)
        self.assertEqual(self.manager.client["UNRELATED"], "keep")

    def test_manager_only_overrides_survive_reapply_and_restore(self):
        self.manager.client.update(QT_STYLE_OVERRIDE="Fusion", GTK_THEME="External", GTK3_MODULES="other",
                                   QML2_IMPORT_PATH="/older path", QT_PLUGIN_PATH="/first:/extra")
        original = self.manager.read()
        plan = self.apply()
        self.assertTrue(plan.needs_confirmation)
        self.assertEqual({i.source for i in plan.issues if i.action == "confirm"}, {"manager"})
        self.assertEqual(self.manager.read()["GTK_THEME"], "")
        self.assertEqual(self.manager.read()["GTK3_MODULES"], self.module + ":other")
        self.assertTrue(self.manager.read()["QML2_IMPORT_PATH"].endswith(":/older path"))
        self.assertFalse(self.apply("enhanced").needs_confirmation)
        self.store.restore()
        self.assertEqual(self.manager.read(), original)

    def test_full_login_does_not_replay_another_managers_private_values(self):
        self.manager.client.update(QT_STYLE_OVERRIDE="Fusion", QML_IMPORT_PATH="/private")
        self.apply()
        self.manager = Manager(self.store, "another")
        self.connect.side_effect = self.manager.connect
        self.store.restore()
        self.assertEqual(self.manager.read(), {})

    def test_preserve_later_preferences_and_edits_to_generated_and_runtime_values(self):
        self.existing()
        self.apply()
        self.external.write_text(self.external.read_text().replace("Fusion", "Other"))
        self.manager.client.update(QT_QUICK_CONTROLS_STYLE="Material", GTK3_MODULES=self.module + ":later",
                                   QT_PLUGIN_PATH="/my-choice")
        self.store.desktop.write({"gtk-theme": "External"})
        self.store.restore()
        expected = self.manager.files() | dict(QT_QUICK_CONTROLS_STYLE="Material", GTK3_MODULES="later",
                                               QT_PLUGIN_PATH="/my-choice")
        self.assertEqual(self.manager.read(), expected)
        self.assertEqual(self.manager.read()["QT_STYLE_OVERRIDE"], "Other")
        self.assertEqual(self.store.desktop.current()["gtk-theme"], "External")

    def test_conflict_token_binds_manager_and_preflight_never_writes(self):
        self.manager.client["QT_STYLE_OVERRIDE"] = "Fusion"
        plan = self.store.preflight(style="soft")
        for key, value in (("QT_STYLE_OVERRIDE", "Other"), ("QT_PLUGIN_PATH", "/second")):
            self.manager.client[key] = value
            with self.assertRaises(integration.ConfirmationRequired) as raised:
                self.store.apply(style="soft", confirmation=plan.token)
            self.assertTrue(raised.exception.changed)
        plan = self.store.preflight(style="soft")
        self.manager.scope = "replacement"
        with self.assertRaises(integration.ConfirmationRequired):
            self.store.apply(style="soft", confirmation=plan.token)
        self.assertEqual(self.manager.reloads, 0)
        self.assertFalse(self.store.integrated)

    def test_failed_publish_reverts_generated_and_client_values(self):
        self.manager.client.update(QT_STYLE_OVERRIDE="Fusion", GTK3_MODULES="extra")
        original = self.manager.read()
        with patch.object(self.store, "_publish", side_effect=RuntimeError("写入失败")):
            with self.assertRaisesRegex(RuntimeError, "写入失败"):
                self.apply()
        self.assertEqual(self.manager.read(), original)
        self.assertEqual(self.manager.reloads, 2)
        self.assertFalse(self.store.integrated)
        self.assertFalse(self.store.environment.exists())

    def test_restore_failed_write_rolls_back_and_allows_retry(self):
        self.existing()
        self.apply()
        self.manager.client.update(self.manager.read())
        original = self.manager.read()
        record = self.store.state()
        with patch.object(self.manager, "update", side_effect=RuntimeError("写入失败")):
            with self.assertRaisesRegex(RuntimeError, "写入失败"):
                self.store.restore()
        self.assertEqual(self.manager.read(), original)
        self.assertEqual(self.store.state(), record)
        self.assertTrue(self.store.restore())
        self.assertEqual(self.manager.read()["QT_STYLE_OVERRIDE"], "Fusion")

    def test_provider_removal_and_reinstallation_refresh_only_owned_keys(self):
        self.existing()
        self.apply()
        with patch.object(integration, "INSTALLED", ("gtk",)):
            self.apply()
            self.assertEqual(self.manager.read()["QT_STYLE_OVERRIDE"], "Fusion")
            self.assertEqual(self.manager.read()["GTK3_MODULES"], self.module)
        with patch.object(integration, "INSTALLED", ("qt",)):
            self.apply()
            self.assertEqual(self.manager.read()["QT_STYLE_OVERRIDE"], "ThemeBridgeQt")
            self.assertNotIn("GTK3_MODULES", self.manager.read())
        with patch.object(integration, "INSTALLED", ()):
            self.store.restore()
        self.assertEqual(self.manager.read()["QT_STYLE_OVERRIDE"], "Fusion")

    def test_unavailable_manager_warns_without_claiming_entry_or_rewriting_record(self):
        self.connect.side_effect = None
        self.connect.return_value = None
        plan = self.apply()
        self.assertEqual(plan.activation, "unavailable")
        self.assertIn("完整注销", feedback.configured_scope(plan)[1])
        self.assertNotIn("activation", self.store.state())
        self.assertTrue(self.store.restore())
        self.assertEqual(self.store.activation, "unavailable")

    def test_reject_injected_unrelated_key_before_restore(self):
        self.apply()
        data = self.store.state()
        data["activation"]["overrides"]["PATH"] = "/untrusted"
        self.store.marker.write_text(json.dumps(data))
        with self.assertRaisesRegex(RuntimeError, "恢复记录无效"):
            self.store.restore()
        self.assertEqual(self.manager.reloads, 1)

    def test_reapply_without_a_bus_keeps_original_owner_until_it_can_be_verified(self):
        self.manager.client.update(QT_STYLE_OVERRIDE="Other", GTK_THEME="Forced")
        initial = self.manager.read()
        self.apply()
        self.connect.side_effect = None
        self.connect.return_value = None
        self.assertEqual(self.apply("enhanced").activation, "unavailable")
        self.connect.side_effect = self.manager.connect
        self.store.restore()
        self.assertEqual(self.manager.read(), initial)

    def test_stop_if_manager_changes_after_last_preflight(self):
        original = self.store._write_preferences

        def external(*args):
            original(*args)
            self.manager.client["QT_STYLE_OVERRIDE"] = "Changed"

        with patch.object(self.store, "_write_preferences", side_effect=external):
            with self.assertRaisesRegex(RuntimeError, "环境已改变"):
                self.apply()
        self.assertFalse(self.store.integrated)
        self.assertEqual(self.manager.read(), {"QT_STYLE_OVERRIDE": "Changed"})
        self.assertEqual(self.manager.reloads, 0)

    def test_post_publish_change_is_not_reverted_with_this_transaction(self):
        original = self.store._publish

        def external(*args):
            original(*args)
            self.manager.client["QT_STYLE_OVERRIDE"] = "Changed"

        with patch.object(self.store, "_publish", side_effect=external):
            with self.assertRaisesRegex(RuntimeError, "未按预期更新"):
                self.apply()
        self.assertFalse(self.store.integrated)
        self.assertEqual(self.manager.read(), {"QT_STYLE_OVERRIDE": "Changed"})

    def test_preserve_change_while_reloading_the_rollback(self):
        reload = self.manager.reload

        def external():
            reload()
            if self.manager.reloads == 2:
                self.manager.client["QT_STYLE_OVERRIDE"] = "Changed"

        with patch.object(self.manager, "reload", side_effect=external), \
                patch.object(self.store, "_publish", side_effect=RuntimeError("写入失败")):
            with self.assertRaisesRegex(RuntimeError, "写入失败"):
                self.apply()
        self.assertFalse(self.store.integrated)
        self.assertEqual(self.manager.read(), {"QT_STYLE_OVERRIDE": "Changed"})

    def test_failed_reload_reverts_the_file_and_noop_sync_does_not_connect(self):
        reload = self.manager.reload

        def fail_once():
            reload()
            if self.manager.reloads == 1:
                raise RuntimeError("刷新失败")

        with patch.object(self.manager, "reload", side_effect=fail_once):
            with self.assertRaisesRegex(RuntimeError, "刷新失败"):
                self.apply()
        self.assertFalse(self.store.integrated)
        self.assertEqual(self.manager.read(), {})
        self.apply()
        self.connect.reset_mock()
        self.store.sync(automatic=True)
        self.connect.assert_not_called()

    def test_noop_update_is_not_mistaken_for_success(self):
        self.manager.client.update(QT_STYLE_OVERRIDE="Fusion")
        with patch.object(self.manager, "update", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "未按预期更新"):
                self.apply()
        self.assertFalse(self.store.integrated)
        self.assertEqual(self.manager.read(), {"QT_STYLE_OVERRIDE": "Fusion"})

    def test_full_login_then_file_edit_uses_new_file_on_restore(self):
        self.existing()
        self.apply()
        self.manager = Manager(self.store, "next")
        self.connect.side_effect = self.manager.connect
        self.external.write_text(self.external.read_text().replace("/my qt", "/new qt"))
        self.external.with_name("zz-last.conf").write_text("QT_STYLE_OVERRIDE=Other\n")
        self.store.restore()
        self.assertEqual(self.manager.read(), self.manager.files())
