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
from themebridge.engines import QT_PLUGINS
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
        for name in ("CONFIG", "DATA", "CACHE", "STATE"):
            self.env[f"XDG_{name}_HOME"] = str(self.home / name.lower())
        self.integration = self.home / "data/themebridge"
        self.menu = self.home / "data/applications"
        self.autostart = self.home / "config/autostart/themebridge-sync.desktop"
        self.environment = self.home / "config/environment.d/99-themebridge.conf"

    def stage(self):
        dest = Path(self.enterContext(tempfile.TemporaryDirectory(dir=ROOT / "build")))
        return (dest / "usr/bin/themebridge", stage_package(dest),
                dest / f"usr/share/applications/{APP_ID}.desktop")

    def command(self, *args):
        return subprocess.check_output(args, cwd=self.home, env=self.env, text=True, timeout=12)

    def setting(self, op, key, *args):
        return self.command("gsettings", op, "org.gnome.desktop.interface", key, *args).strip()

    def wait_for(self, name):
        for _ in range(60):
            if self.setting("get", "gtk-theme") == repr(name):
                return
            time.sleep(0.06)
        self.fail(f"GTK 未切换到 {name}")

    def check_paths(self, cli, bundle):
        for name in ("ThemeBridge-standard-pink-dark", "ThemeBridge-pink-dark"):
            link = self.home / "data/themes" / name
            self.assertEqual(link.readlink(), bundle / "themes" / name)
        self.assertEqual({p.name for p in self.integration.iterdir()}, {".themebridge-integration.json"})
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

    def test_published_choice_survives_external_gtk_theme_and_accessibility_changes(self):
        self.setting("set", "gtk-theme", "ThemeBridge-pink")
        self.assertIn("已应用　无", self.command(CLI, "status"))
        self.command(CLI, "import", ROOT / "examples/harbor.tbtheme")
        self.setting("set", "accent-color", "green")
        self.command(CLI, "apply", "--style", "user-harbor-daybreak", "--no-sync")
        self.assertEqual(self.setting("get", "accent-color"), "'green'")
        marker = self.integration / ".themebridge-integration.json"
        before = marker.read_bytes()
        self.setting("set", "gtk-theme", "Other")
        self.setting("set", "color-scheme", "prefer-dark")
        self.assertIn("未更改", self.command(CLI, "sync"))
        status = self.command(CLI, "status")
        self.assertIn("已应用　海港 晨潮", status)
        self.assertIn("GTK 同步已暂停", status)
        self.assertIn("GTK Other", status)
        self.command("gsettings", "set", "org.gnome.desktop.a11y.interface", "high-contrast", "true")
        status = self.command(CLI, "status")
        self.assertIn("高对比度", status)
        self.assertIn("已应用　海港 晨潮", status)
        self.assertEqual(marker.read_bytes(), before)
        self.command(CLI, "restore")
        self.assertIn("已应用　无", self.command(CLI, "status"))
        self.assertEqual(self.setting("get", "gtk-theme"), "'Other'")

    def test_missing_personal_variant_only_falls_back_on_apply(self):
        self.setting("set", "gtk-theme", "Original")
        data = json.loads((ROOT / "builtins/adwaita.tbtheme").read_text())
        copy = self.home / "copy.tbtheme"
        copy.write_text(json.dumps(data | {"id": "copy", "name": "个人副本"}))
        self.assertIn("--style user-copy-standard", self.command(CLI, "import", copy))
        self.command(CLI, "apply", "--style", "user-copy-enhanced", "--accent", "pink",
                     "--scheme", "prefer-light")
        name = "ThemeBridge-user-copy-enhanced-pink"
        self.assertEqual(self.setting("get", "gtk-theme"), repr(name))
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
        self.assertFalse(profile.exists())
        self.command(CLI, "restore")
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
                 *(bundle / plugin for plugin in QT_PLUGINS.values())]
        if launcher:
            files.append(launcher)

        def snapshot():
            return {path: path.lstat().st_ctime_ns for path in files}

        original = snapshot()
        initial = self.setting("get", "gtk-theme")
        result = self.command(cli, "apply", "--accent", "pink", "--scheme", "prefer-dark")
        self.assertIn("重新登录", result)
        status = self.command(cli, "status")
        self.assertIn("GTK ThemeBridge-standard-pink-dark", status)
        self.assertIn("请求主题　“Adwaita 标准”", status)
        self.assertIn("Qt 5/6 Widgets　已加载“Adwaita 标准”", status)
        self.assertIn("桌面集成 已配置", status)
        self.assertNotIn("主题链接指向其他目录", status)
        self.check_paths(cli, bundle)
        self.assertEqual(snapshot(), original)
        styles = self.command(cli, "styles").splitlines()
        self.assertEqual(styles[0], "Adwaita")
        self.assertEqual([line.split("，")[0].split() for line in styles[1:4]],
                         [["standard", "标准"], ["soft", "柔和"], ["enhanced", "染色"]])
        self.assertNotIn("重新登录", self.command(cli, "apply", "--style", "soft"))
        self.wait_for("ThemeBridge-soft-pink-dark")
        watcher = self.watch(self.check_paths(cli, bundle))
        self.setting("set", "accent-color", "green")
        self.wait_for("ThemeBridge-soft-green-dark")
        self.setting("set", "color-scheme", "prefer-light")
        self.wait_for("ThemeBridge-soft-green")
        self.assertEqual(snapshot(), original)
        self.command(cli, "restore")
        self.assertEqual(watcher.wait(timeout=5), 0)
        self.assertIn("没有需要恢复的桌面集成", self.command(cli, "restore"))
        self.assertEqual(self.setting("get", "gtk-theme"), initial)
        self.assertEqual(self.setting("get", "accent-color"), "'green'")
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
        self.command(CLI, "apply", "--style", "enhanced", "--accent", "pink", "--scheme", "prefer-dark")
        self.assertEqual(self.setting("get", "gtk-theme"), "'ThemeBridge-pink-dark'")
        old = self.watch(self.check_paths(CLI, BUNDLE))
        self.setting("set", "accent-color", "green")
        self.wait_for("ThemeBridge-green-dark")
        # 暂停测试启动的旧进程，模拟新进程争用尚未释放的监听锁。
        old.send_signal(signal.SIGSTOP)
        try:
            self.assertIn("重新登录", self.command(cli, "apply"))
            new = self.watch(self.check_paths(cli, bundle))
            time.sleep(.4)
        finally:
            old.send_signal(signal.SIGCONT)
        self.assertEqual(old.wait(timeout=5), 0)
        # keyfile 会重写整个设置文件，交接后从另一个进程一次提交两个键。
        self.command(sys.executable, "-c", """
from gi.repository import Gio
settings = Gio.Settings.new("org.gnome.desktop.interface")
settings.delay()
settings.set_string("accent-color", "teal")
settings.set_string("color-scheme", "prefer-light")
settings.apply()
Gio.Settings.sync()
""")
        self.wait_for("ThemeBridge-teal")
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
        self.assertEqual(new.wait(timeout=5), 0)
        self.assertEqual(self.setting("get", "gtk-theme"), "'Original'")
        self.assertEqual(launcher.read_bytes(), original)
        self.assertFalse(list(self.menu.glob("*.desktop")))
