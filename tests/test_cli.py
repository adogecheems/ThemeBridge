# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离的 GSettings 中验证源码版和发行包的命令行与自动同步。"""
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from themebridge import APP_ID
from themebridge.engines import QT_PLUGINS, available_frameworks
from tools.stage_package import stage_package

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "build/bundle"
CLI = ROOT / "bin/themebridge"


@unittest.skipUnless((BUNDLE / "tokens.json").is_file(), "请先构建主题包")
class SessionTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.env = dict(os.environ, HOME=str(self.home), GSETTINGS_BACKEND="keyfile",
                        DBUS_SESSION_BUS_ADDRESS="disabled:", PYTHONPATH="")
        for key in ("QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE", "QT_PLUGIN_PATH", "QML_IMPORT_PATH"):
            self.env.pop(key, None)
        for name in ("CONFIG", "DATA", "CACHE", "STATE"):
            self.env[f"XDG_{name}_HOME"] = str(self.home / name.lower())
        self.integration = self.home / "data/themebridge"
        self.links = self.home / "data/themes"
        self.marker = self.integration / ".themebridge-integration.json"
        self.menu = self.home / "data/applications"
        self.autostart = self.home / "config/autostart/themebridge-sync.desktop"
        self.environment = self.home / "config/environment.d/99-themebridge.conf"

    def stage(self, components=None):
        dest = Path(self.enterContext(tempfile.TemporaryDirectory(dir=ROOT / "build")))
        return (dest / "usr/bin/themebridge", stage_package(dest, components),
                dest / f"usr/share/applications/{APP_ID}.desktop")

    def command(self, *args):
        return subprocess.check_output(args, cwd=self.home, env=self.env, text=True, timeout=12)

    def setting(self, op, key, *args):
        return self.command("gsettings", op, "org.gnome.desktop.interface", key, *args).strip()

    def set_colors(self, accent, scheme):
        # keyfile 会重写整个设置文件，从另一个进程一次提交两个键。
        self.command(sys.executable, "-c", """
import sys
from gi.repository import Gio
settings = Gio.Settings.new("org.gnome.desktop.interface")
settings.delay()
settings.set_string("accent-color", sys.argv[1])
settings.set_string("color-scheme", sys.argv[2])
settings.apply()
Gio.Settings.sync()
""", accent, scheme)

    def check_entry(self, name, source):
        link = self.links / name
        self.assertEqual(list(self.links.glob("ThemeBridge-*")), [link])
        state = json.loads(self.marker.read_text())
        entries = self.integration / "gtk"
        if source == self.integration:
            self.assertFalse(entries.exists())
            self.assertEqual(link.readlink(), source / "themes" / name)
            self.assertTrue((link / "gtk-3.0/gtk.css").is_file())
            self.assertTrue((link / "gtk-4.0/gtk.css").is_file())
        else:
            self.assertEqual(Path(state["bundle"]), source)
            self.assertEqual(list(entries.iterdir()), [entries / name])
            self.assertEqual(link.readlink(), entries / name)
            for version in ("gtk-3.0", "gtk-4.0"):
                for sheet in ("gtk.css", "gtk-dark.css"):
                    path = source / "themes" / name / version / sheet
                    self.assertTrue(path.is_file())
                    self.assertEqual((link / version / sheet).read_text(), f'@import url("{path.as_uri()}");\n')
        self.assertEqual(state["themes"], [name])
        self.assertEqual(state["last"], {"gtk-theme": name})
        self.assertNotIn("auto", state)

    def wait_for(self, name, bundle):
        # GSettings 通知可早于回收旧入口和发布新记录。
        for _ in range(60):
            if (self.setting("get", "gtk-theme") == repr(name)
                    and json.loads(self.marker.read_text())["themes"] == [name]):
                self.check_entry(name, bundle)
                return
            time.sleep(0.06)
        self.fail(f"GTK 未切换到 {name}")

    def check_paths(self, cli, bundle, name):
        self.check_entry(name, bundle)
        self.assertEqual({p.name for p in self.integration.iterdir()}, {self.marker.name, "gtk"})
        self.assertFalse(list(self.menu.glob("*.desktop")))
        environment = self.environment.read_text()
        for directory in ("qt5", "qt6", "qml"):
            self.assertIn(str(bundle / "qt" / directory), environment)
        command = next(line[5:] for line in self.autostart.read_text().splitlines() if line.startswith("Exec="))
        args = shlex.split(command)
        self.assertEqual(args, [str(cli.resolve(strict=True)), "watch"])
        return args

    def watch(self, args):
        watcher = self.enterContext(subprocess.Popen(args, cwd=self.home, env=self.env))
        self.addCleanup(watcher.terminate)
        return watcher

    def test_sync_restore_across_processes(self):
        self.check_session(CLI, BUNDLE)

    def test_staged_sync_restore_across_processes(self):
        self.check_session(*self.stage())

    def test_explicit_review_drift_cancel_and_restore(self):
        self.env.update(QT_STYLE_OVERRIDE="Fusion", GTK_THEME="Adwaita")
        request = [CLI, "apply", "--style", "soft"]

        def reject(*args):
            result = subprocess.run([*request, *args, "--json"], cwd=self.home, env=self.env,
                                    text=True, capture_output=True, timeout=15)
            self.assertEqual(result.returncode, 1, result)
            self.assertFalse(self.marker.exists())
            self.assertFalse(self.environment.exists())
            return json.loads(result.stdout)

        preview = self.command(*request, "--preflight")
        for item in ("清空强制主题", "QT_STYLE_OVERRIDE", "确认", "取消", "--confirm"):
            self.assertIn(item, preview)
        plan = json.loads(self.command(*request, "--preflight", "--json"))
        self.assertTrue(plan["needs_confirmation"])
        self.assertEqual((plan["operation"], plan["style"]), ("apply", "soft"))
        self.assertEqual({i["source"] for i in plan["issues"]}, {"session"})
        self.assertNotIn("Fusion", str(plan))
        self.assertFalse(self.marker.exists())
        self.assertEqual(reject(), dict(status="confirmation_required", changed=False, plan=plan))
        self.env.update(QT_STYLE_OVERRIDE="other")
        stale = reject("--confirm", plan["token"])
        self.assertTrue(stale["changed"])
        self.assertNotEqual(stale["plan"]["token"], plan["token"])
        plan = json.loads(self.command(*request, "--preflight", "--json"))
        result = json.loads(self.command(*request, "--confirm", plan["token"], "--json"))
        self.assertEqual((result["status"], result["target"]), ("configured", plan["target"]))
        self.assertTrue(result["login_changed"])
        self.assertEqual(result["issues"], plan["issues"])
        self.assertNotIn(plan["token"], str(result))
        self.assertNotIn("other", str(result))
        self.assertEqual(result["configured_frameworks"], list(available_frameworks(BUNDLE)))
        self.assertNotIn(plan["token"], self.marker.read_text())
        self.assertIn("已恢复", self.command(CLI, "restore"))
        self.assertEqual(json.loads(self.command(CLI, "migrate", "--preflight", "--json")),
                         dict(operation="migrate", status="unchanged"))

    def test_installed_scope_without_kirigami(self):
        cli, _, _ = self.stage(["core", "gtk", "qt"])
        request = [cli, "apply", "--style", "soft"]
        plan = json.loads(self.command(*request, "--preflight", "--json"))
        self.assertFalse(plan["needs_confirmation"])
        preview = self.command(*request, "--preflight")
        result = json.loads(self.command(*request, "--json"))
        self.assertEqual(result["status"], "configured")
        self.assertEqual(result["issues"], plan["issues"])
        self.assertIn(dict(framework="kirigami", source="component", action="absent", keys=[]), result["issues"])
        self.assertEqual(result["configured_frameworks"], ["gtk3", "gtk4", "libadwaita", "qt5", "qt6", "quick"])
        for notice in (preview, result["next_step"], self.command(*request)):
            self.assertIn("Qt 6 Kirigami", notice)
            self.assertIn("安装对应组件后重新应用主题", notice)
        self.command(cli, "restore")
        self.assertFalse(self.marker.exists())

    def test_reduced_packages_only_report_installed_frameworks(self):
        for provider, expected in (("gtk", ["gtk3", "gtk4", "libadwaita"]),
                                   ("qt", ["qt5", "qt6", "quick"])):
            with self.subTest(provider=provider):
                cli, _, _ = self.stage(["core", provider])
                data = json.loads(self.command(cli, "apply", "--json"))
                self.assertEqual(data["configured_frameworks"], expected)
                self.assertIn("仅应用于 " + ("Qt" if provider == "qt" else "GTK"), data["next_step"])
                self.assertEqual("Kirigami" in data["next_step"], provider == "qt")
                self.command(cli, "restore")
                self.assertFalse(self.marker.exists())

    def test_per_entry_status_distinguishes_environment_probe_and_configuration(self):
        self.command(CLI, "apply", "--style", "soft")

        def inspect(*args):
            report = json.loads(self.command(CLI, "status", "--json", *args))
            self.assertEqual(report["style"], "soft")
            self.assertEqual(len(report["frameworks"]), 7)
            self.assertIn("尚未核实应用窗口", report["summary"])
            return report["frameworks"]

        initial = inspect()
        text = self.command(CLI, "status")
        self.assertEqual(text.count("尚未核实应用窗口"), 1)
        self.assertIn("未检查的启动方式　应用菜单、普通终端、文件关联、总线激活", text)
        self.assertEqual(text.count("已配置，请重新登录"), 1)
        for name in ("gtk3", "gtk4", "libadwaita", "qt5", "qt6", "quick"):
            self.assertEqual(initial[name]["config"]["status"], "configured", initial[name])
            self.assertTrue(all(entry["status"] == "unknown" for entry in initial[name]["entries"].values()))
        self.assertEqual(initial["qt6"]["environment"]["status"], "pending")
        self.assertEqual(inspect("--terminal")["gtk3"]["entries"]["terminal"]["status"], "pending")
        self.env["QT_STYLE_OVERRIDE"] = "PrivateStyleForTest"
        self.env["QT_QUICK_CONTROLS_STYLE"] = "PrivateQuickForTest"
        before = inspect("--terminal")
        self.assertNotIn("重新登录后", before["qt6"]["entries"]["terminal"]["reason"])
        override = inspect("--terminal", "--after-login")
        self.assertEqual(override["qt6"]["entries"]["terminal"]["status"], "conflict")
        self.assertEqual(override["qt6"]["entries"]["menu"]["status"], "unknown")
        self.assertEqual(override["qt6"]["config"]["status"], "configured")
        self.assertEqual(override["gtk3"]["entries"]["terminal"]["status"], "conflict")
        for key in ("qt6", "quick", "gtk3"):
            entry = override[key]["entries"]["terminal"]
            self.assertIn("重新登录后", entry["reason"])
            self.assertIn("新终端", entry["next_step"])
        text = self.command(CLI, "status", "--terminal", "--after-login")
        self.assertIn("恢复并移除桌面集成", text)
        self.assertIn("QT_QUICK_CONTROLS_STYLE", text)
        for private in ("PrivateStyleForTest", "PrivateQuickForTest"):
            self.assertNotIn(private, text)
            self.assertNotIn(private, json.dumps(override))
        # 终端继承的设置符合部署，也没有目标应用窗口证据。
        from themebridge.qt_login import application_environment
        self.env = application_environment(BUNDLE, self.env)
        checked = inspect("--terminal", "--after-login")
        for name in ("qt5", "qt6", "quick"):
            self.assertEqual(checked[name]["entries"]["terminal"]["status"], "configured")
            self.assertEqual(checked[name]["entries"]["menu"]["status"], "unknown")
        self.setting("set", "gtk-theme", "Other")
        self.environment.write_text("# changed")
        changed = inspect()
        self.assertIn("改选", changed["gtk4"]["config"]["reason"])
        self.assertEqual(changed["qt5"]["config"]["status"], "conflict")
        self.assertIsNone(changed["qt5"]["environment"])

    def test_run_uses_applied_qt_despite_a_session_override(self):
        self.set_colors("pink", "prefer-dark")
        self.env.update(QT_STYLE_OVERRIDE="Fusion", QT_QUICK_CONTROLS_STYLE="Basic",
                        QT_PLUGIN_PATH="/old/plugins", QML_IMPORT_PATH="/old/qml")
        cli, bundle, _ = self.stage()
        cmd = [cli, "run", sys.executable, "-c",
               "import os, sys, json; print(json.dumps([sys.argv[1:], os.environ['QT_PLUGIN_PATH'], "
               "os.environ['QML_IMPORT_PATH'], os.environ['QT_QUICK_CONTROLS_STYLE']]))",
               "--style", "中文 路径", "$(literal)"]
        for phase in ("before", "applied", "restored"):
            if phase == "applied":
                request = [cli, "apply", "--style", "soft"]
                rejected = subprocess.run(request, env=self.env, cwd=self.home, text=True,
                                          capture_output=True, timeout=12)
                self.assertEqual(rejected.returncode, 1)
                self.assertIn("确认", rejected.stderr)
                self.assertFalse(self.marker.exists())
                self.assertFalse(self.environment.exists())
                # 在仅有第三方路径的入口应用，再回到被旧样式覆盖的入口检查。
                clean = self.env | dict(QT_STYLE_OVERRIDE="", QT_QUICK_CONTROLS_STYLE="")
                output = subprocess.check_output(request, env=clean, cwd=self.home, text=True, timeout=12)
                self.assertIn("Qt 当前环境", output)
                original = self.marker.read_bytes(), self.environment.read_bytes()
                for query in (("status",), ("processes", "--pid", str(os.getpid()))):
                    output = self.command(cli, *query)
                    self.assertIn("QT_STYLE_OVERRIDE、QT_QUICK_CONTROLS_STYLE", output)
                    self.assertIn("themebridge run", output)
                self.assertEqual(json.loads(self.command(*cmd)), [
                    cmd[-3:], f"{bundle}/qt/qt6:{bundle}/qt/qt5:/old/plugins",
                    f"{bundle}/qt/qml:/old/qml", "ThemeBridgeQt"])
                self.env["QT_QPA_PLATFORM"] = "offscreen"
                loaded = json.loads(self.command(cli, "run", bundle / "samples/qt6", "--diagnose"))
                self.assertEqual((loaded["styleId"], loaded["fallbackReason"]), ("soft", ""))
                self.assertEqual((self.marker.read_bytes(), self.environment.read_bytes()), original)
                self.command(cli, "restore")
            else:
                result = subprocess.run(cmd, cwd=self.home, env=self.env, text=True, capture_output=True, timeout=12)
                self.assertEqual(result.returncode, 1)
                self.assertIn("应用主题", result.stderr)
                self.assertFalse(self.marker.exists())

    def test_help_explains_desktop_changes(self):
        for command, hints in (
            ("preview", ("不更改桌面", "上次应用", "Adwaita 标准", "--accent", "--scheme")),
            ("apply", ("重新登录", "--style", "跟随系统配色")),
            ("sync", ("按系统配色更新一次 GTK 主题",)),
            ("restore", ("首次应用前", "手动更改", "已导入的主题")),
            ("migrate", ("恢复记录", "移除", "菜单入口")),
        ):
            with self.subTest(command=command):
                help_text = " ".join(self.command(CLI, command, "--help").split())
                for hint in hints:
                    self.assertIn(hint, help_text)

    def test_apply_rejects_color_and_sync_options(self):
        self.set_colors("teal", "prefer-light")
        help_text = self.command(CLI, "apply", "--help")
        for option in (("--accent", "pink"), ("--scheme", "prefer-dark"), ("--no-sync",)):
            with self.subTest(option=option):
                self.assertNotIn(option[0], help_text)
                result = subprocess.run([CLI, "apply", "--style", "soft", *option], cwd=self.home,
                                        env=self.env, text=True, capture_output=True, timeout=12)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(option[0], result.stderr)
                self.assertFalse(self.marker.exists())
                self.assertFalse(self.autostart.exists())
                self.assertEqual(self.setting("get", "accent-color"), "'teal'")
                self.assertEqual(self.setting("get", "color-scheme"), "'prefer-light'")

    def test_reapply_recreates_missing_sync_launcher(self):
        self.command(CLI, "apply", "--style", "soft")
        launcher = self.autostart.read_bytes()
        self.autostart.unlink()
        self.assertIn("缺少同步启动项，请重新应用主题", self.command(CLI, "status"))
        self.assertFalse(self.autostart.exists())
        self.set_colors("teal", "prefer-dark")
        self.command(CLI, "apply")
        self.assertEqual(self.autostart.read_bytes(), launcher)
        self.check_entry("ThemeBridge-soft-teal-dark", BUNDLE)
        self.command(CLI, "restore")
        self.assertEqual(self.setting("get", "accent-color"), "'teal'")
        self.assertEqual(self.setting("get", "color-scheme"), "'prefer-dark'")

    def test_published_choice_survives_external_gtk_theme_and_accessibility_changes(self):
        self.setting("set", "gtk-theme", "ThemeBridge-pink")
        self.assertIn("已应用　无", self.command(CLI, "status"))
        self.command(CLI, "import", ROOT / "examples/harbor.tbtheme")
        self.setting("set", "accent-color", "green")
        self.command(CLI, "apply", "--style", "user-harbor-daybreak")
        self.assertTrue(self.autostart.is_file())
        self.assertIn("固定配色，只跟随明暗模式", self.command(CLI, "status"))
        self.assertEqual(self.setting("get", "accent-color"), "'green'")
        current = "ThemeBridge-user-harbor-daybreak-green"
        self.check_entry(current, self.integration)
        before = self.marker.read_bytes()
        # 内置变体名也可能由外部工具写入。未发布该入口时不能接管。
        self.setting("set", "gtk-theme", "ThemeBridge-soft-green")
        self.assertIn("未更改", self.command(CLI, "sync"))
        self.assertEqual(self.setting("get", "gtk-theme"), "'ThemeBridge-soft-green'")
        self.assertEqual(self.marker.read_bytes(), before)
        self.check_entry(current, self.integration)
        self.setting("set", "gtk-theme", "Other")
        self.setting("set", "color-scheme", "prefer-dark")
        self.assertIn("未更改", self.command(CLI, "sync"))
        status = self.command(CLI, "status")
        self.assertIn("已应用　海港 晨潮", status)
        self.assertIn("当前使用其他 GTK 主题", status)
        self.assertIn("已暂停跟随系统配色", status)
        self.assertIn("GTK Other", status)
        self.command("gsettings", "set", "org.gnome.desktop.a11y.interface", "high-contrast", "true")
        status = self.command(CLI, "status")
        self.assertIn("高对比度", status)
        self.assertIn("已应用　海港 晨潮", status)
        self.assertEqual(self.marker.read_bytes(), before)
        self.command(CLI, "restore")
        self.assertFalse(list(self.links.glob("ThemeBridge-*")))
        self.assertFalse((self.integration / "gtk").exists())
        self.assertIn("已应用　无", self.command(CLI, "status"))
        self.assertEqual(self.setting("get", "gtk-theme"), "'Other'")

    def test_follow_status_distinguishes_fixed_colors_and_pauses(self):
        self.command(CLI, "import", ROOT / "examples/harbor.tbtheme")
        self.command(CLI, "apply", "--style", "user-harbor-daybreak")
        # 主题文件改为跟随强调色，但尚未重新应用。
        saved = self.home / "config/themebridge/themes/harbor.tbtheme"
        theme = json.loads(saved.read_text())
        for palette in theme["defaults"]["palette"].values():
            del palette["accent"], palette["ink"]
        saved.write_text(json.dumps(theme))
        self.assertIn("固定配色，只跟随明暗模式", self.command(CLI, "status"))
        self.command("gsettings", "set", "org.gnome.desktop.a11y.interface", "high-contrast", "true")
        status = self.command(CLI, "status")
        self.assertIn("GTK 主题已暂停跟随系统配色", status)
        self.assertNotIn("只跟随明暗模式", status)
        self.command("gsettings", "set", "org.gnome.desktop.a11y.interface", "high-contrast", "false")
        self.setting("set", "gtk-theme", "Other")
        self.assertIn("当前使用其他 GTK 主题，已暂停跟随系统配色", self.command(CLI, "status"))

    def test_missing_personal_variant_only_falls_back_on_apply(self):
        self.setting("set", "gtk-theme", "Original")
        data = json.loads((ROOT / "builtins/adwaita.tbtheme").read_text())
        copy = self.home / "copy.tbtheme"
        copy.write_text(json.dumps(data | {"id": "copy", "name": "个人副本"}))
        self.assertIn("--style user-copy-standard", self.command(CLI, "import", copy))
        self.set_colors("pink", "prefer-light")
        self.command(CLI, "apply", "--style", "user-copy-enhanced")
        name = "ThemeBridge-user-copy-enhanced-pink"
        self.assertEqual(self.setting("get", "gtk-theme"), repr(name))
        self.check_entry(name, self.integration)
        profile = self.integration / "themes" / name / "themebridge.json"
        self.assertEqual(json.loads(profile.read_text())["drawingStyle"], "tinted")
        # 主题文件暂时不可用时，后台同步不能擅自换成标准。
        saved = self.home / "config/themebridge/themes/copy.tbtheme"
        saved.rename(saved.with_suffix(".bak"))
        self.setting("set", "accent-color", "teal")
        self.assertIn("未更改", self.command(CLI, "sync"))
        self.assertEqual(self.setting("get", "gtk-theme"), repr(name))
        self.command(CLI, "apply")
        self.assertEqual(self.setting("get", "gtk-theme"), "'ThemeBridge-standard-teal'")
        self.check_entry("ThemeBridge-standard-teal", BUNDLE)
        self.assertFalse(profile.exists())
        self.command(CLI, "restore")
        self.assertFalse(list(self.links.glob("ThemeBridge-*")))
        self.assertFalse((self.integration / "gtk").exists())
        self.assertEqual(self.setting("get", "gtk-theme"), "'Original'")
        self.assertEqual(self.setting("get", "accent-color"), "'teal'")
        self.assertEqual(json.loads(saved.with_suffix(".bak").read_text())["id"], "copy")

    def check_session(self, cli, bundle, launcher=None):
        # 记录文件状态变更时间，即使替换为相同内容也能发现。
        executable = cli.resolve(strict=True)
        files = [cli, executable, executable.parents[1] / "themebridge/gui.py",
                 bundle / "themes/ThemeBridge-standard-pink-dark/gtk-3.0/gtk.css",
                 bundle / "themes/ThemeBridge-pink-dark/gtk-3.0/gtk.css",
                 bundle / "themes/ThemeBridge-soft-green/gtk-4.0/gtk.css",
                 *(bundle / QT_PLUGINS[key] for key in available_frameworks(bundle) if key in QT_PLUGINS)]
        if launcher:
            files.append(launcher)

        def snapshot():
            return {path: path.lstat().st_ctime_ns for path in files}

        original = snapshot()
        initial = self.setting("get", "gtk-theme")
        self.set_colors("pink", "prefer-dark")
        result = self.command(cli, "apply")
        self.assertIn("重新登录", result)
        status = self.command(cli, "status")
        self.assertIn("GTK ThemeBridge-standard-pink-dark", status)
        self.assertIn("请求主题　“Adwaita 标准”", status)
        self.assertIn("Qt 5/6 Widgets　已加载“Adwaita 标准”", status)
        self.assertIn("桌面集成 已配置", status)
        self.assertIn("跟随系统的明暗模式和强调色", status)
        self.assertNotIn("主题链接指向其他目录", status)
        self.check_paths(cli, bundle, "ThemeBridge-standard-pink-dark")
        self.assertEqual(snapshot(), original)
        styles = self.command(cli, "styles").splitlines()
        self.assertEqual(styles[0], "Adwaita")
        self.assertEqual([line.split("，")[0].split() for line in styles[1:4]],
                         [["standard", "标准"], ["soft", "柔和"], ["enhanced", "染色"]])
        result = self.command(cli, "apply", "--style", "soft")
        self.assertNotIn("重新登录", result)
        self.assertIn("完全退出相关应用", result)
        self.wait_for("ThemeBridge-soft-pink-dark", bundle)
        watcher = self.watch(self.check_paths(cli, bundle, "ThemeBridge-soft-pink-dark"))
        self.setting("set", "accent-color", "green")
        self.wait_for("ThemeBridge-soft-green-dark", bundle)
        self.setting("set", "color-scheme", "prefer-light")
        self.wait_for("ThemeBridge-soft-green", bundle)
        self.assertEqual(snapshot(), original)
        self.command(cli, "restore")
        self.assertFalse(list(self.links.glob("ThemeBridge-*")))
        self.assertFalse((self.integration / "gtk").exists())
        self.assertEqual(watcher.wait(timeout=5), 0)
        self.assertIn("没有需要恢复的桌面集成", self.command(cli, "restore"))
        self.assertEqual(self.setting("get", "gtk-theme"), initial)
        self.assertEqual(self.setting("get", "accent-color"), "'green'")
        self.assertEqual(self.setting("get", "color-scheme"), "'prefer-light'")
        for path in (self.integration, self.autostart, self.environment):
            self.assertFalse(path.exists(), path)
        self.assertFalse(list(self.menu.glob("*.desktop")))
        self.assertEqual(snapshot(), original)
        self.assertIn("soft", self.command(cli, "styles"))

    def test_switch_from_source_to_package_and_restore(self):
        cli, bundle, launcher = self.stage()
        original = launcher.read_bytes()
        self.setting("set", "gtk-theme", "Original")
        # 旧版默认的 GTK 名称不含变体前缀，换到发行包后仍要沿用染色。
        self.set_colors("pink", "prefer-dark")
        self.command(CLI, "apply", "--style", "enhanced")
        self.assertEqual(self.setting("get", "gtk-theme"), "'ThemeBridge-pink-dark'")
        old = self.watch(self.check_paths(CLI, BUNDLE, "ThemeBridge-pink-dark"))
        self.setting("set", "accent-color", "green")
        self.wait_for("ThemeBridge-green-dark", BUNDLE)
        # 暂停测试启动的旧进程，模拟新进程争用尚未释放的监听锁。
        old.send_signal(signal.SIGSTOP)
        try:
            self.assertIn("重新登录", self.command(cli, "apply"))
            new = self.watch(self.check_paths(cli, bundle, "ThemeBridge-green-dark"))
            time.sleep(.4)
        finally:
            old.send_signal(signal.SIGCONT)
        self.assertEqual(old.wait(timeout=5), 0)
        self.set_colors("teal", "prefer-light")
        self.wait_for("ThemeBridge-teal", bundle)
        self.assertIsNone(new.poll())
        css = (self.home / "config/gtk-4.0/gtk.css").read_text()
        self.assertIn((bundle / "themes/ThemeBridge-blue").as_uri(), css)
        status = self.command(cli, "status")
        self.assertIn("请求主题　“Adwaita 染色”", status)
        self.assertIn("Qt 5/6 Widgets　已加载“Adwaita 染色”", status)
        # 能力查询不读取桌面，默认查询标准。染色的变体标识与绘制模板不同。
        for args, key, drawing in (((), "standard", "native"), (("--style", "enhanced"), "enhanced", "tinted")):
            report = json.loads(self.command(cli, "capabilities", *args, "--json"))
            self.assertEqual((report["styleId"], report["drawingStyle"]), (key, drawing))
        self.command(cli, "restore")
        self.assertFalse(list(self.links.glob("ThemeBridge-*")))
        self.assertFalse((self.integration / "gtk").exists())
        self.assertEqual(new.wait(timeout=5), 0)
        self.assertEqual(self.setting("get", "gtk-theme"), "'Original'")
        self.assertEqual(launcher.read_bytes(), original)
        self.assertFalse(list(self.menu.glob("*.desktop")))
