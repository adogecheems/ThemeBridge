# SPDX-License-Identifier: GPL-3.0-or-later
"""临时用户配置、登录生成器及隔离的 GTK 实例。"""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from themebridge import diagnostics, gtk_adapter, gtk_login, gtk_state
from themebridge.catalog import load_catalog
from themebridge.core import BUNDLE, CATALOG, KEYS, ROOT
from themebridge.custom_gtk import render_tokens
from themebridge.engines import GTK3_MODULE, GTK4_LOADER, GTK4_MODULE
from themebridge.integration import INTEGRATION_VERSION, MARKER, change_file
from themebridge.packages import read_theme, register
from tools.visual.workspace.replay.session import private_desktop

GENERATOR = Path("/usr/lib/systemd/user-environment-generators/30-systemd-environment-d-generator")
FRAMEWORKS = ("gtk3", "gtk4", "libadwaita")
USER = 'GTK_THEME=Adwaita:dark\nGTK3_MODULES="canberra-gtk-module:/my modules/test.so"\nGTK_MODULES=other\n'


class GtkHome(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.config = self.home / "config"
        self.folder = self.config / "environment.d"
        self.folder.mkdir(parents=True)
        self.data = self.home / "data"
        self.bundle = self.home / "程序 目录"
        self.module = self.bundle / GTK3_MODULE
        self.put(self.module, "测试")
        self.css = gtk_state.css_path(self.config)
        self.theme = "ThemeBridge-soft-blue"
        self.current = {"gtk-theme": self.theme}
        self.state = dict(version=INTEGRATION_VERSION, providers=["gtk"], gtk3_module=True, style="soft",
                          bundle=str(self.bundle), root=str(self.home), config=str(self.config),
                          before=dict.fromkeys(KEYS), last=self.current, themes=[self.theme], files={},
                          css_existed=False, selection=CATALOG.selection("soft"))
        self.sheet = gtk_state.recorded_overlay(self.state, self.data)
        self.state["block"] = gtk_state.overlay_block(self.sheet)

    @staticmethod
    def put(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())

    def target(self, framework, entry="menu"):
        return diagnostics.TakeoverTarget(framework, entry, "adwaita", "soft", str(self.bundle), "login1")


@unittest.skipUnless(GENERATOR.is_file(), "需要 systemd 环境生成器")
class GtkLoginTests(GtkHome):
    def generated(self):
        env = dict(HOME=str(self.home), XDG_CONFIG_HOME=str(self.config))
        output = subprocess.check_output([GENERATOR], text=True, timeout=5, env=env)
        return dict(item.split("=", 1) for item in shlex.split(output) if item.startswith(("GTK", "GIO_EXTRA_MODULES=")))

    def prepare(self, previous=None, current=None):
        return gtk_adapter.preflight(self.bundle, self.config, self.generated(),
                                     previous=previous, current=current)

    @staticmethod
    def commit(changes):
        with ExitStack() as rollback:
            for change in changes:
                change_file(*change, rollback)
            rollback.pop_all()

    def test_gtk4_upgrade_keeps_third_party_paths_and_recovers_old_bytes(self):
        path, legacy = gtk_login.managed_login(self.config, self.state)
        user = self.folder / "80-user.conf"
        self.put(user, 'GIO_EXTRA_MODULES="/third party:/other"\n')
        self.put(path, legacy)
        for part in (GTK4_MODULE, GTK4_LOADER):
            self.put(self.bundle / part, "已安装")
        plan = self.prepare(self.state, self.current)
        self.assertIn("gtk4_module", plan.record)
        self.assertNotIn("GIO_EXTRA_MODULES", legacy)
        self.assertEqual(plan.changes[0][1], legacy)
        self.commit(plan.changes)
        current = gtk_adapter._generated(self.config)
        folder = str((self.bundle / GTK4_LOADER).parent)
        self.assertEqual(current["GIO_EXTRA_MODULES"], folder + ":/third party:/other")
        self.assertEqual(gtk_login.entry_mismatch(self.bundle, "gtk4", current), ())
        self.assertEqual(gtk_login.entry_mismatch(self.bundle, "libadwaita",
                                                  dict(GIO_EXTRA_MODULES=folder + ":" + folder)),
                         ("GIO_EXTRA_MODULES",))
        self.assertEqual(gtk_login.managed_login(self.config, self.state | plan.record), (path, plan.text))
        self.commit([(path, plan.text, None)])
        self.assertEqual(gtk_adapter._generated(self.config)["GIO_EXTRA_MODULES"], "/third party:/other")

    def test_gtk4_missing_or_extra_module_cannot_enter_login(self):
        self.put(self.bundle / GTK4_MODULE, "已安装")
        with self.assertRaisesRegex(RuntimeError, "GTK 4 设置模块"):
            self.prepare()
        self.put(self.bundle / GTK4_LOADER, "已安装")
        self.put((self.bundle / GTK4_LOADER).with_name("other.so"), "其他库")
        with self.assertRaisesRegex(RuntimeError, "其他扩展"):
            self.prepare()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_clean_login_never_sets_a_theme_or_touches_third_party_modules(self):
        plan = self.prepare()
        self.assertFalse(plan.needs_confirmation)
        self.assertNotIn("GTK_THEME", plan.text)
        self.assertEqual(plan.record, dict(gtk_login=gtk_login.LOGIN_FILE, gtk3_module=True))
        self.assertFalse(plan.path.exists())
        self.commit(plan.changes)
        self.assertEqual(self.generated().get("GTK3_MODULES"), str(self.module))
        external = {"gtk-theme": "ThemeBridge-unowned"}
        again = self.prepare(self.state | plan.record, external)
        self.assertTrue(again.needs_confirmation)
        self.assertEqual({issue.source for issue in again.issues}, {"desktop"})
        self.assertEqual(gtk_state.restore_preferences(self.state, external), {})
        self.assertEqual(gtk_state.restore_preferences(self.state, self.current), {"gtk-theme": None})

    def test_early_and_late_override_confirm_then_restore(self):
        for file, expected in (("80-other.conf", gtk_login.LOGIN_FILE),
                               ("99-z-other.conf", gtk_login.LATE_LOGIN_FILE)):
            with self.subTest(file=file):
                user = self.folder / file
                self.put(user, USER)
                before = self.generated()
                plan = self.prepare()
                self.assertTrue(plan.needs_confirmation)
                self.assertEqual({x.framework for x in plan.issues if x.action == "confirm"}, set(FRAMEWORKS))
                self.assertEqual(plan.path.name, expected)
                self.assertTrue(plan.record["gtk_clear_theme"])
                self.assertEqual(self.generated(), before)
                self.commit(plan.changes)
                self.assertEqual(self.generated(), before | dict(GTK_THEME="",
                                 GTK3_MODULES=str(self.module) + ":" + before["GTK3_MODULES"]))
                state = self.state | plan.record
                again = self.prepare(state, self.current)
                self.assertFalse(again.needs_confirmation)
                self.assertEqual(again.changes, ((plan.path, plan.text, plan.text),))
                self.commit(again.changes)
                self.assertEqual(gtk_login.managed_login(self.config, state), (plan.path, plan.text))
                self.commit([(plan.path, plan.text, None)])
                self.assertEqual(self.generated(), before)
                self.assertEqual(user.read_text(), USER)
                user.unlink()

    def test_later_script_wins_even_if_the_generator_is_correct(self):
        plan = self.prepare()
        self.commit(plan.changes)
        actual = self.generated() | dict(GTK_THEME="Forced")
        other = gtk_adapter.preflight(self.bundle, self.config, actual, previous=self.state | plan.record)
        self.assertTrue(other.needs_confirmation)
        self.assertEqual({x.source for x in other.issues}, {"session"})
        for framework in FRAMEWORKS:
            item = gtk_login.entry_evidence(self.target(framework), actual, after_login=True)
            self.assertEqual(item.outcome, "conflict")
            self.assertNotIn("Forced", item.detail)

    def test_old_path_upgrade_rollback_and_manual_edit(self):
        old = self.state | dict(bundle="/old")
        path, text = gtk_login.managed_login(self.config, old)
        self.put(path, text)
        self.put(self.folder / "99-z-other.conf", USER)
        plan = self.prepare(old)
        self.assertEqual(plan.path.name, gtk_login.LATE_LOGIN_FILE)
        self.assertEqual(plan.changes[-1], (path, text, None))
        with ExitStack() as rollback:
            for change in plan.changes:
                change_file(*change, rollback)
            self.assertFalse(path.exists())
            self.assertNotIn("/old", self.generated()["GTK3_MODULES"])
        self.assertEqual(path.read_text(), text)
        self.assertFalse(plan.path.exists())
        self.put(path, "edited")
        with self.assertRaisesRegex(RuntimeError, "已改动"):
            self.prepare(old)
        old.pop("gtk3_module")
        self.assertIsNone(gtk_login.managed_login(self.config, old))
        with self.assertRaisesRegex(RuntimeError, "占用"):
            self.prepare(old)
        self.assertEqual(path.read_text(), "edited")

    def test_reject_unsafe_record_or_files(self):
        for fields in ({"gtk_login": "../other"}, {"gtk_clear_theme": True}, {"providers": ["qt"]},
                       {"bundle": "/tmp/$not-a-bundle"}, {"bundle": "relative"}):
            with self.subTest(fields=fields), self.assertRaises(RuntimeError):
                gtk_login.managed_login(self.config, self.state | fields)
        plan = self.prepare()
        self.put(plan.path, "changed")
        with self.assertRaisesRegex(RuntimeError, "已更改"):
            self.commit(plan.changes)
        self.assertEqual(plan.path.read_text(), "changed")
        plan.path.unlink()
        plan.path.symlink_to(self.module)
        with self.assertRaisesRegex(RuntimeError, "符号链接"):
            self.prepare()
        self.assertTrue(plan.path.is_symlink())

    def test_missing_module_conflicting_modules_and_unresolved_overrides(self):
        for text, key in (("GTK_THEME=Forced", "GTK_THEME"), ("GTK3_MODULES=late", "GTK3_MODULES"),
                          ("GTK3_MODULES=/old/" + GTK3_MODULE, "GTK3_MODULES"),
                          ("GTK_MODULES=themebridge-gtk3", "GTK_MODULES")):
            with self.subTest(text=text):
                path = self.folder / ("80.conf" if "themebridge" in text else "zzz.conf")
                self.put(path, text + "\n")
                with self.assertRaisesRegex(RuntimeError, key):
                    self.prepare()
                self.assertEqual(list(self.folder.iterdir()), [path])
                path.unlink()
        with patch.object(gtk_adapter, "_GENERATOR", self.home / "missing"):
            with self.assertRaisesRegex(RuntimeError, "无法核对"):
                self.prepare()
        self.module.unlink()
        with self.assertRaisesRegex(RuntimeError, "按住反馈"):
            self.prepare()
        self.module.symlink_to(Path(__file__))
        with self.assertRaisesRegex(RuntimeError, "按住反馈"):
            self.prepare()

    @unittest.skipUnless(shutil.which("xvfb-run") and shutil.which("dbus-run-session")
                         and all((BUNDLE / part).is_file() for part in (GTK3_MODULE, GTK4_MODULE, GTK4_LOADER)),
                         "需要 Xvfb、独立总线和 GTK 完整构建")
    def test_inherited_module_named_theme_and_overlay_on_real_widgets(self):
        # Xvfb 没有 GNOME XSettings 服务。由两版 GTK 的配置文件提供同一主题名。
        self.bundle = BUNDLE
        link = self.data / "themes" / self.theme
        link.parent.mkdir(parents=True)
        link.symlink_to(BUNDLE / "themes" / self.theme)
        for version in ("3", "4"):
            self.put(self.config / f"gtk-{version}.0/settings.ini", f"[Settings]\ngtk-theme-name={self.theme}\n")
        self.put(self.config / "glib-2.0/settings/keyfile",
                 f"[org/gnome/desktop/interface]\ngtk-theme='{self.theme}'\n")
        self.put(self.folder / "99-z-other.conf", "GTK_THEME=Adwaita\n")
        original = self.generated()
        plan = self.prepare()
        self.assertTrue(plan.needs_confirmation)
        env = dict(HOME=str(self.home), XDG_CONFIG_HOME=str(self.config), XDG_DATA_HOME=str(self.data),
                   XDG_CACHE_HOME=str(self.home / "cache"), XDG_RUNTIME_DIR=str(self.home), TMPDIR=str(self.home),
                   PATH=os.environ["PATH"], LANG="C.UTF-8", GTK_A11Y="none", NO_AT_BRIDGE="1",
                   GDK_BACKEND="x11", GSK_RENDERER="cairo", GIO_USE_VFS="local", GSETTINGS_BACKEND="keyfile")
        script = """
import gi, json, sys
from pathlib import Path
framework, module = sys.argv[1:]
legacy = framework == "gtk3"
gi.require_version("Gtk", "3.0" if legacy else "4.0")
from gi.repository import GLib, Gtk
if framework == "libadwaita":
    gi.require_version("Adw", "1")
    from gi.repository import Adw
    Adw.init()
window = Gtk.Window()
group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=23)
group.get_style_context().add_class("navigation-sidebar")
button = Gtk.ToggleButton()
content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=29)
icon = (Gtk.Image.new_from_icon_name("folder-symbolic", Gtk.IconSize.BUTTON) if legacy
        else Gtk.Image.new_from_icon_name("folder-symbolic"))
icon.set_pixel_size(27)
for parent, child in ((content, icon), (content, Gtk.Label(label="偏好")), (button, content),
                      (group, button), (window, group)):
    if legacy:
        parent.add(child)
    elif isinstance(parent, Gtk.Box):
        parent.append(child)
    else:
        parent.set_child(child)
if legacy:
    window.show_all()
window.present()
loop = GLib.MainLoop()
GLib.timeout_add(125, loop.quit)
loop.run()
marker = "tb_browse" if legacy else "tb_profile_loaded"
loaded = button.get_style_context().lookup_color(marker)[0]
print(json.dumps([Gtk.Settings.get_default().props.gtk_theme_name, loaded,
                  module in Path("/proc/self/maps").read_text(), content.get_spacing(),
                  icon.get_pixel_size(), group.get_spacing()]))
"""

        def inspect(framework):
            # 每个实例独占显示和总线，保留测试账号的登录环境及同一份 keyfile。
            with private_desktop() as (session, prefix):
                command = [*prefix, sys.executable, "-c", script, framework,
                           str(self.bundle / (GTK3_MODULE if framework == "gtk3" else GTK4_MODULE))]
                result = subprocess.run(command, text=True, env=session | env | self.generated(),
                                        capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        original_values = [False, False, 29, 27, 23]
        managed = [True, True, 8, 16, 2]
        self.assertEqual(inspect("gtk3"), [self.theme, *original_values])
        self.commit(plan.changes)
        self.assertEqual(inspect("gtk3"), [self.theme, *managed])
        self.assertEqual(inspect("gtk4"), [self.theme, *managed])
        # 单独移除具名主题，确认 libadwaita 的标记确实来自用户导入。
        link.unlink()
        sheet = self.bundle / "themes" / self.theme / "gtk-4.0/accent-widgets.css"
        self.commit([(self.css, None, gtk_state.overlay_block(sheet))])
        self.assertEqual(inspect("libadwaita")[1:], managed)
        self.commit([(self.css, gtk_state.overlay_block(sheet), None), (plan.path, plan.text, None)])
        self.assertEqual(self.generated(), original)
        self.assertEqual(inspect("libadwaita")[1:], original_values)
        link.symlink_to(BUNDLE / "themes" / self.theme)
        self.assertEqual(inspect("gtk4"), [self.theme, *original_values])
        self.assertEqual(inspect("gtk3"), [self.theme, *original_values])


class GtkImportTests(GtkHome):
    def test_duplicate_old_imports_are_paused_once_and_reinstated_after_handoff(self):
        previous = self.sheet.parents[2] / "ThemeBridge-standard-blue/gtk-4.0/accent-widgets.css"
        user = '@import "user.css";\r\nlabel { color: red; }\n'
        unrelated = f'@import "{self.home}/other/themes/{self.theme}/gtk-4.0/accent-widgets.css";'
        duplicate = f'@import url("{self.sheet.as_uri()}");'
        original = duplicate * 2 + f"\n@import '{previous}';\r\n" + unrelated + user
        active = gtk_state.stylesheet(original, self.css, self.data, None, self.state)
        self.assertEqual(active.count("ThemeBridge paused-profile"), 3)
        self.assertEqual(active.count(self.state["block"]), 1)
        self.assertTrue(active.endswith(unrelated + user))
        again = gtk_state.stylesheet(active, self.css, self.data, self.state, self.state)
        self.assertEqual(active, again)
        new = self.state | dict(bundle="/new", style="enhanced")
        new["block"] = gtk_state.overlay_block(gtk_state.recorded_overlay(new, self.data))
        edit = "/* 用户追加 */\r\n"
        switched = gtk_state.stylesheet(active + edit, self.css, self.data, self.state, new)
        self.assertEqual(gtk_state.stylesheet(switched, self.css, self.data, new, None), original + edit)
        edited = switched.replace(previous.as_posix(), self.sheet.as_posix())
        restored = gtk_state.stylesheet(edited, self.css, self.data, new, None)
        self.assertEqual(restored.count("ThemeBridge paused-profile"), 1)
        self.assertFalse(self.css.exists())

    def test_only_tracked_public_names_are_paused_and_orphans_have_no_owner(self):
        public = self.data / "themes"
        direct = f'@import "{public}/{self.theme}/gtk-4.0/accent-widgets.css";'
        other = direct.replace(self.theme, "ThemeBridge-local")
        active = gtk_state.stylesheet(direct + other, self.css, self.data, None, self.state)
        self.assertTrue(active.endswith(other))
        self.assertEqual(active.count("paused-profile"), 1)
        orphan = active.removeprefix(self.state["block"])
        with self.assertRaisesRegex(RuntimeError, "未登记"):
            gtk_state.stylesheet(orphan, self.css, self.data, None, self.state)
        self.assertEqual(gtk_state.stylesheet(active, self.css, self.data, self.state, None), direct + other)

    def test_duplicate_hidden_or_tampered_managed_blocks_never_take_ownership(self):
        block = self.state["block"]
        stale = gtk_state.overlay_block(Path("/old/themes/ThemeBridge-blue/gtk-4.0/accent-widgets.css"))
        for css in (block + block, block + stale, "@media (prefers-color-scheme: dark) {" + block + "}",
                    "/* example " + block, "/* ThemeBridge begin */\n" + block, block[2:]):
            with self.subTest(css=css), self.assertRaisesRegex(RuntimeError, "导入规则"):
                gtk_state.stylesheet(css, self.css, self.data, self.state, None)
        bad = block.replace("@import", "label { color: blue; }\n@import")
        with self.assertRaisesRegex(RuntimeError, "部署记录"):
            gtk_state.stylesheet(bad, self.css, self.data, self.state | dict(block=bad), None)
        self.css.parent.symlink_to(self.home)
        with self.assertRaisesRegex(RuntimeError, "符号链接"):
            gtk_state.stylesheet(None, self.css, self.data, None, self.state)


class GtkEvidenceTests(GtkHome):
    def setUp(self):
        super().setUp()
        self.marker = self.data / "themebridge" / MARKER
        self.state.update(gtk4_module=True, gtk_login=gtk_login.LOGIN_FILE)
        self.put(self.marker, json.dumps(self.state))
        self.put(*gtk_login.managed_login(self.config, self.state))
        self.put(self.css, self.state["block"])
        self.link = self.data / "themes" / self.theme
        self.link.parent.mkdir(parents=True)
        self.link.symlink_to(self.bundle / "themes" / self.theme)
        for item in gtk_adapter.targets("deploy"):
            for path in item.paths(self.bundle, self.theme):
                self.put(path, "/* 测试 */")
        self.put(self.sheet, '@import url("tokens.css");\n')
        self.put(self.sheet.with_name("tokens.css"), render_tokens(CATALOG.profiles["soft"]))
        self.env = dict(GTK3_MODULES="other:" + str(self.module),
                        GIO_EXTRA_MODULES=str((self.bundle / GTK4_LOADER).parent))

    def report(self, target, *, current=None, contrast=False, env=None, after_login=True):
        config = gtk_adapter.config_evidence(target, self.data, self.config, current or self.current,
                                             high_contrast=contrast)
        entry = gtk_login.entry_evidence(target, self.env if env is None else env, after_login=after_login)
        return diagnostics.assess_takeover(target, [config, entry])

    def test_configuration_and_matching_name_cannot_prove_loading(self):
        for key in FRAMEWORKS:
            with self.subTest(key=key):
                target = self.target(key)
                self.assertEqual(self.report(target).status, "configured")
                self.assertEqual(self.report(target, contrast=True).status, "unknown")
                external = self.report(target, current={"gtk-theme": "ThemeBridge-external"})
                self.assertEqual(external.evidence[0].outcome, "external")
                self.assertEqual(external.status, "unknown")
                terminal = self.target(key, "terminal")
                self.assertEqual(self.report(terminal, env=self.env | dict(GTK_THEME="other")).status, "conflict")
                self.assertEqual(gtk_login.entry_evidence(target, None).outcome, "unknown")
                self.assertEqual(gtk_login.entry_evidence(self.target(key, "unknown"), {}).outcome, "unknown")
                self.assertEqual(self.report(self.target(key, "run")).status, "unknown")
        self.put(self.marker, json.dumps(self.state | dict(bundle="/other")))
        self.assertEqual(self.report(self.target("gtk4")).status, "conflict")
        self.marker.unlink()
        self.assertEqual(self.report(self.target("gtk4")).status, "unknown")

    def test_module_and_css_failures_are_reported_separately(self):
        gtk3, gtk4, adw = map(self.target, FRAMEWORKS)
        self.assertEqual(self.report(gtk3, env={}, after_login=False).status, "pending")
        self.assertEqual(self.report(gtk3, env={}).status, "conflict")
        for target in (gtk4, adw):
            self.assertEqual(self.report(target, env={}).status, "conflict")
            self.assertEqual(self.report(target, env={}, after_login=False).status, "pending")
            self.assertEqual(self.report(target, env=dict(GIO_EXTRA_MODULES=self.env["GIO_EXTRA_MODULES"])).status,
                             "configured")
        for value in (str(self.module) + ":" + str(self.module), "/another/" + GTK3_MODULE):
            self.assertEqual(self.report(gtk3, env=dict(GTK3_MODULES=value)).status, "conflict")
        self.module.unlink()
        self.assertEqual(self.report(gtk3).status, "conflict")
        self.assertEqual(self.report(gtk4).status, "configured")
        (self.link / "gtk-4.0/gtk.css").unlink()
        self.assertEqual(self.report(gtk4).status, "conflict")
        self.assertEqual(self.report(adw).status, "configured")
        self.put(self.css, self.state["block"] + f'@import "{self.sheet}";')
        self.assertEqual(self.report(adw).status, "conflict")
        self.put(self.css, "/* 用户 */\n")
        self.assertEqual(self.report(adw).status, "conflict")

    def test_libadwaita_requires_the_selected_profile_even_with_a_valid_marker(self):
        self.put(self.sheet.with_name("tokens.css"), render_tokens(CATALOG.profiles["standard"]))
        self.assertEqual(self.report(self.target("libadwaita")).status, "conflict")
        self.assertEqual(self.report(self.target("gtk3")).status, "configured")

    def test_profile_checks_for_native_standard_and_personal_theme(self):
        catalog = load_catalog(ROOT)
        imported = register(catalog, read_theme(ROOT / "examples/harbor.tbtheme"))
        for style in ("standard", imported):
            with self.subTest(style=style):
                selection = catalog.selection(style)
                theme = catalog.theme_name("blue", False, style)
                current = {"gtk-theme": theme}
                state = self.state | dict(selection=selection, style=style, last=current, themes=[theme])
                sheet = gtk_state.recorded_overlay(state, self.data)
                self.put(sheet, '@import url("tokens.css");\n')
                self.put(sheet.with_name("tokens.css"), render_tokens(selection["profile"]))
                for name in ("profile.css", "surfaces.css", "relaxed.css", "tinted.css"):
                    self.put(sheet.with_name(name), "/* 已安装 */")
                state["block"] = gtk_state.overlay_block(sheet)
                self.put(self.marker, json.dumps(state))
                self.put(self.css, state["block"])
                target = diagnostics.TakeoverTarget("libadwaita", "menu", selection["theme"],
                                                    selection["variant"], str(self.bundle), "login1")
                self.assertEqual(self.report(target, current=current).status, "configured")

    def test_absent_gtk_does_not_claim_other_login_files(self):
        state = self.state | dict(providers=["qt"], last={}, block="", themes=[])
        for field in ("gtk3_module", "gtk4_module", "gtk_login"):
            state.pop(field)
        self.put(self.marker, json.dumps(state))
        self.assertIsNone(gtk_login.managed_login(self.config, state))
        for key in FRAMEWORKS:
            report = self.report(self.target(key))
            self.assertEqual(report.status, "unknown")
            self.assertEqual(report.evidence[0].outcome, "absent")
