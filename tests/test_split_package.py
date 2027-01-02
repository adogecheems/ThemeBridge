# SPDX-License-Identifier: GPL-3.0-or-later
"""按发行包文件归属模拟安装、增减适配器和交接，不接触用户桌面。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from themebridge.engines import KIRIGAMI_PLUGIN
from tools import build, stage_package


def inventory(root):
    return {p.relative_to(root): (p.readlink() if p.is_symlink() else p.read_bytes())
            for p in root.rglob("*") if p.is_symlink() or p.is_file()}


@unittest.skipUnless((build.TARGET / "tokens.json").is_file(), "请先构建主题包")
class SplitPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(tempfile.TemporaryDirectory(dir=build.BUILD)))
        for component in stage_package.default_components():
            stage_package.stage_package(cls.root / component, [component])

    def setUp(self):
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=self.root)))
        self.home = self.work / "home"
        self.home.mkdir()
        self.prefix = self.work / "发行包"
        self.cli = self.prefix / "usr/bin/themebridge"
        self.env = dict(os.environ, HOME=str(self.home), GSETTINGS_BACKEND="keyfile",
                        DBUS_SESSION_BUS_ADDRESS="disabled:", PYTHONPATH="")
        for key in ("CONFIG", "CACHE", "DATA", "STATE"):
            self.env[f"XDG_{key}_HOME"] = str(self.home / key.lower())
        self.data = self.home / "data"
        self.config = self.home / "config"
        self.login = self.config / "environment.d/99-themebridge.conf"
        self.gtk_login = self.config / "environment.d/99-themebridge-gtk3.conf"
        self.autostart = self.config / "autostart/themebridge-sync.desktop"
        self.css = self.config / "gtk-4.0/gtk.css"
        self.record = self.data / "themebridge/.themebridge-integration.json"
        self.install("core")

    def install(self, component):
        shutil.copytree(self.root / component, self.prefix, symlinks=True, dirs_exist_ok=True)

    def remove(self, component):
        for path in inventory(self.root / component):
            (self.prefix / path).unlink()

    def command(self, *args, fail=False):
        p = subprocess.run(args, cwd=self.home, env=self.env, text=True, timeout=30, capture_output=True)
        self.assertEqual(p.returncode, int(fail), (args, p.stdout, p.stderr))
        self.assertNotIn("Traceback", p.stderr)
        return p.stderr if fail else p.stdout

    def setting(self, action, *args):
        return self.command("gsettings", action, "org.gnome.desktop.interface", "gtk-theme", *args).strip()

    def check_active(self, *providers):
        record = json.loads(self.record.read_text())
        self.assertEqual(record["providers"], list(providers))
        self.assertEqual(self.login.is_file(), "qt" in providers)
        self.assertEqual(self.gtk_login.is_file(), "gtk" in providers)
        self.assertEqual(self.autostart.is_file(), "gtk" in providers)
        self.assertEqual(sorted(p.name for p in (self.data / "themes").glob("ThemeBridge-*")), record["themes"])
        self.assertEqual(len(record["themes"]), int("gtk" in providers))
        self.assertNotIn("auto", record)
        self.assertEqual(set(record["last"]), {"gtk-theme"} if "gtk" in providers else set())
        self.assertEqual(self.css.exists(), "gtk" in providers)

    def test_disjoint_components_reproduce_default_package(self):
        files = {}
        for key in stage_package.default_components():
            component = inventory(self.root / key)
            self.assertTrue(files.keys().isdisjoint(component))
            files.update(component)
        stage_package.stage_package(self.work / "all")
        self.assertEqual(files, inventory(self.work / "all"))
        modules = {p.stem for p in (build.ROOT / "themebridge").glob("*.py")}
        self.assertEqual(modules, {p.stem for p in files if p.parent == Path("usr/lib/themebridge/themebridge")})
        self.assertFalse(list(self.home.iterdir()))
        for bad in ([], ["core", "core"], ["unknown"]):
            with self.assertRaises(ValueError):
                stage_package.stage_package(self.work / "invalid", bad)

    def test_optional_kirigami_does_not_gate_qt(self):
        def frameworks():
            return json.loads(self.command(self.cli, "frameworks", "--json"))

        options = self.command(self.cli, "capabilities", "--framework", "kirigami",
                               "--effect", "card.radius", "--effect", "unknown", "--json")
        targets = json.loads(options)["frameworks"]
        self.assertEqual(list(targets), ["kirigami"])
        self.assertEqual(targets["kirigami"]["unsupportedEffects"], {"unknown": "unsupported-effect"})
        self.install("qt")
        qt = frameworks()
        self.assertEqual(qt["quick"]["status"], "ready")
        self.assertEqual(qt["kirigami"]["status"], "absent")
        self.assertEqual(qt["kirigami"]["actions"], [])
        self.assertIn("未安装", self.command(self.cli, "preview", "kirigami", fail=True))
        self.command(self.cli, "apply", "--style", "soft")
        self.check_active("qt")
        original = self.login.read_bytes()
        report = self.command(self.cli, "status")
        self.assertIn("Kirigami　未安装可选插件", report)
        if shutil.which("qml6"):
            self.assertIn("Qt Quick 6　已加载“Adwaita 柔和”", report)
        if (build.TARGET / KIRIGAMI_PLUGIN).exists():
            package = Path("usr/lib/themebridge")
            self.assertEqual(set(inventory(self.root / "kirigami")),
                             {package / KIRIGAMI_PLUGIN, package / "themebridge/samples/ReadingKirigami.qml"})
            self.install("kirigami")
            info = frameworks()["kirigami"]
            self.assertEqual(info["status"], "ready")
            self.assertIn("preview", info["actions"])
            if shutil.which("qml6"):
                report = self.command(self.cli, "status")
                self.assertEqual(report.count("Kirigami　已加载“Adwaita 柔和”"), 1)
            (self.prefix / package / KIRIGAMI_PLUGIN).write_bytes(b"")
            damaged = frameworks()
            self.assertEqual(damaged["kirigami"]["status"], "missing")
            self.assertEqual(damaged["quick"], qt["quick"])
            self.assertIn("Kirigami　平台插件文件损坏", self.command(self.cli, "status"))
            self.remove("kirigami")
            self.assertEqual(frameworks(), qt)
        self.command(self.cli, "apply", "--style", "enhanced")
        self.assertEqual(self.login.read_bytes(), original)
        self.command(self.cli, "restore")
        self.assertFalse(self.login.exists())
        self.assertFalse(self.record.exists())

    def test_core_preserves_desktop_and_restores_after_uninstall(self):
        self.assertIn("适配器", self.command(self.cli, "apply", fail=True))
        self.assertIn("管理器", self.command(self.cli, "gui", fail=True))
        self.assertFalse(self.record.exists())
        self.install("gtk")
        self.install("qt")
        self.command(self.cli, "apply", "--style", "enhanced")
        self.check_active("gtk", "qt")
        self.assertIn("QT_ENABLE_HIGHDPI_SCALING", self.login.read_text())
        self.remove("gtk")
        self.remove("qt")
        self.assertIn("适配器", self.command(self.cli, "status"))
        self.command(self.cli, "restore")
        for f in (self.record, self.css, self.autostart, self.login, self.gtk_login):
            self.assertFalse(f.exists(), f)
        self.assertFalse(list((self.data / "themes").iterdir()))

    def test_confirm_in_another_process_and_restore_late_login_files_with_core_only(self):
        self.install("gtk")
        self.install("qt")
        self.login.parent.mkdir(parents=True)
        user = self.login.parent / "99-z-user.conf"
        user.write_text("GTK_THEME=Adwaita\nQT_STYLE_OVERRIDE=Fusion\nQT_QUICK_CONTROLS_STYLE=Basic\n")
        saved = user.read_bytes()
        script = """
import sys
sys.path.insert(0, sys.argv[1])
from themebridge.core import Desktop
from themebridge.integration import DesktopIntegration
store = DesktopIntegration(Desktop())
if len(sys.argv) == 2:
    review = store.preflight(style="soft")
    assert review.needs_confirmation
    print(review.token)
else:
    store.apply(style="soft", confirmation=sys.argv[2])
"""
        request = [sys.executable, "-c", script, self.prefix / "usr/lib/themebridge"]
        token = self.command(*request).strip()
        self.assertFalse(self.record.exists())
        self.command(*request, token)
        state = json.loads(self.record.read_text())
        self.assertEqual((state["qt_login"], state["gtk_login"]),
                         ("zz-themebridge.conf", "zz-themebridge-gtk3.conf"))
        self.assertTrue(state["gtk_clear_theme"])
        self.assertNotIn(token, self.record.read_text())
        self.remove("gtk")
        self.remove("qt")
        self.command(self.cli, "restore")
        self.assertEqual(list(user.parent.iterdir()), [user])
        self.assertEqual(user.read_bytes(), saved)
        self.assertFalse(self.record.exists())
        self.assertFalse(self.css.exists())
        self.assertFalse(list((self.data / "themes").iterdir()))

    def test_default_apply_after_removing_gtk_from_multi_entry_install(self):
        self.setting("set", "Original")
        self.install("qt")
        self.install("gtk")
        self.command(self.cli, "apply", "--style", "soft")
        # 还原旧版的直连入口与清单。旧同步服务只改了桌面上的变体名。
        record = json.loads(self.record.read_text())
        names = sorted(p.name for p in (Path(record["bundle"]) / "themes").iterdir() if p.is_dir())
        self.assertEqual(len(names), 54)
        public = self.data / "themes"
        (public / record["themes"][0]).unlink()
        shutil.rmtree(self.record.parent / "gtk")
        for name in names:
            (public / name).symlink_to(Path(record["bundle"]) / "themes" / name)
        for key in ("providers", "gtk_entry", "gtk3_module", "gtk4_module", "gtk_login", "gtk_clear_theme"):
            record.pop(key, None)
        (self.config / "environment.d/99-themebridge-gtk3.conf").unlink(missing_ok=True)
        self.record.write_text(json.dumps(record | {"themes": names, "files": {}}))
        self.setting("set", "ThemeBridge-pink-dark")
        self.remove("gtk")
        self.remove("qt")
        # 新版模块信息残留在旧清单中时无法确定文件归属，不允许覆盖桌面设置。
        legacy = self.record.read_bytes()
        broken = json.loads(legacy) | {"gtk4_module": True}
        self.record.write_text(json.dumps(broken))
        self.assertIn("恢复记录不完整", self.command(self.cli, "apply", fail=True))
        self.assertEqual(json.loads(self.record.read_text()), broken)
        self.assertEqual(self.setting("get"), "'ThemeBridge-pink-dark'")
        self.assertEqual(len(list(public.iterdir())), 54)
        self.record.write_bytes(legacy)
        self.assertIn("适配器", self.command(self.cli, "apply", fail=True))
        self.assertEqual(len(list(public.iterdir())), 54)
        self.install("qt")
        self.command(self.cli, "apply")
        self.check_active("qt")
        self.assertEqual(json.loads(self.record.read_text())["style"], "enhanced")
        self.assertEqual(self.setting("get"), "'Original'")
        self.command(self.cli, "restore")
        self.assertFalse(self.record.exists())
        self.assertFalse(self.login.exists())
        self.assertEqual(self.setting("get"), "'Original'")

    def test_adapter_changes_keep_external_preferences_and_personal_theme(self):
        self.setting("set", "Original")
        self.install("qt")
        self.command(self.cli, "import", build.ROOT / "examples/harbor.tbtheme")
        self.command(self.cli, "apply", "--style", "user-harbor-daybreak")
        self.check_active("qt")
        self.assertNotIn("GTK 主题", self.command(self.cli, "status"))
        self.assertEqual(self.setting("get"), "'Original'")
        self.assertIn("未安装", self.command(self.cli, "preview", "gtk4", fail=True))
        self.assertIn("未更改", self.command(self.cli, "sync"))
        self.setting("set", "External")
        self.install("gtk")
        self.command(self.cli, "apply")
        self.check_active("gtk", "qt")
        self.remove("qt")
        self.command(self.cli, "apply")
        self.check_active("gtk")
        self.assertIn("未安装", self.command(self.cli, "preview", "quick", fail=True))
        self.assertEqual(json.loads(self.record.read_text())["style"], "user-harbor-daybreak")
        self.install("qt")
        self.remove("gtk")
        self.assertNotIn("跟随明暗模式", self.command(self.cli, "status"))
        self.command(self.cli, "apply")
        self.check_active("qt")
        self.assertEqual(self.setting("get"), "'External'")
        self.command(self.cli, "restore")
        self.assertEqual(self.setting("get"), "'External'")
        self.assertFalse(self.login.exists())

    def test_unowned_files_untouched_and_broken_plugin_not_optional(self):
        self.install("qt")
        self.css.parent.mkdir(parents=True)
        self.css.write_text("/* 用户样式 */")
        self.command(self.cli, "apply")
        saved = self.record.read_bytes()
        plugin = self.prefix / "usr/lib/themebridge/qt/qt6/styles/libthemebridgeqt6.so"
        plugin.unlink()
        self.assertIn(plugin.name, self.command(self.cli, "apply", "--style", "soft", fail=True))
        self.assertEqual(self.record.read_bytes(), saved)
        self.assertEqual(self.css.read_text(), "/* 用户样式 */")
        self.command(self.cli, "restore")
        self.assertEqual(self.css.read_text(), "/* 用户样式 */")
