# SPDX-License-Identifier: GPL-3.0-or-later
"""进程检查只使用临时配置、模拟 proc 目录和本测试启动的子进程。"""
from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from themebridge import cli, processes
from themebridge.core import BUNDLE, FRAMEWORKS
from themebridge.engines import GTK3_MODULE, GTK4_MODULE, QT_PLUGINS
from themebridge.integration import DesktopIntegration


def mapping(path, permissions="r-xp", *, actual=False):
    device, inode = "08:01", 1234
    if actual:
        info = path.stat()
        device = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}"
        inode = info.st_ino
    return f"1000-2000 {permissions} 00000000 {device} {inode}   {path}\n"


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.proc = self.root / "proc"
        self.bundle = self.root / "local build"
        self.enterContext(patch.object(processes, "BUNDLE", self.bundle))
        self.enterContext(patch.dict(os.environ, HOME=str(self.root), GSETTINGS_BACKEND="memory",
                                     XDG_CONFIG_HOME=str(self.root / "config"),
                                     XDG_DATA_HOME=str(self.root / "data")))
        self.app = DesktopIntegration(SimpleNamespace(high_contrast=False))
        self.current = {"gtk-theme": "Adwaita"}
        self.active = self.root / "另一个版本"
        self.enterContext(patch.object(processes, "source_bundle", return_value=self.active))

    def process(self, pid, maps, name="示例"):
        directory = self.proc / str(pid)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "maps").write_text(maps)
        (directory / "comm").write_text(name + "\n")
        return directory

    def report(self, pid=None):
        return processes.report(self.app, self.current, pid, proc=self.proc)

    def test_built_configured_and_loaded_are_independent(self):
        for key, library in (("qt5", "libQt5Widgets.so.5"), ("qt6", "libQt6Widgets.so.6"),
                             ("quick", "libQt6QuickControls2.so.6")):
            with self.subTest(framework=key):
                name = FRAMEWORKS[key]
                plugin = self.bundle / QT_PLUGINS[key]
                plugin.parent.mkdir(parents=True)
                plugin.write_bytes(b"test")
                framework = mapping("/usr/lib/" + library)
                self.process(1, framework + mapping(plugin, actual=True))
                result = self.report(1)
                self.assertIn(f"{name}　已构建", result)
                self.assertIn("登录文件　未配置", result)
                self.assertIn(f"{name}　已加载", result)
                deployed = self.active / QT_PLUGINS[key]
                deployed.parent.mkdir(parents=True)
                plugin.rename(deployed)
                self.process(1, framework + mapping(deployed, actual=True))
                self.assertIn(f"{name}　缺失", self.report(1))
                self.assertIn(f"{name}　已加载", self.report(1))

    def test_kirigami_loading_is_independent_of_quick(self):
        quick = self.bundle / QT_PLUGINS["quick"]
        platform = self.bundle / QT_PLUGINS["kirigami"]
        quick.parent.mkdir(parents=True)
        quick.write_bytes(b"quick")
        maps = mapping("/usr/lib/libQt6QuickControls2.so.6") + mapping(quick, actual=True)
        self.process(4, maps)
        self.assertNotIn("Kirigami", self.report(4).split("PID 4　")[1])
        maps += mapping("/usr/lib/libKirigamiPlatform.so.6.33.0")
        self.process(4, maps)
        self.assertIn("Qt 6 Kirigami　未安装可选扩展", self.report(4))
        self.assertIn("Qt 6 Kirigami　未加载", self.report(4))
        self.assertIn("Qt Quick 6　已加载", self.report(4))
        platform.parent.mkdir(parents=True)
        platform.write_bytes(b"platform")
        self.process(4, maps + mapping(platform, actual=True))
        self.assertIn("Qt 6 Kirigami　已加载", self.report(4))

    def test_configuration_is_not_evidence_of_loading(self):
        framework = mapping("/usr/lib/libQt6Widgets.so.6")
        deployed = self.active / QT_PLUGINS["qt6"]
        deployed.parent.mkdir(parents=True)
        deployed.write_bytes(b"test")
        self.current["gtk-theme"] = "ThemeBridge-blue"
        login = self.app.environment
        login.parent.mkdir(parents=True)
        login.write_text(self.app.files()[login])
        self.process(1, framework + mapping(deployed, "r--p", actual=True))
        result = self.report(1)
        self.assertIn("GNOME 主题选择　已配置", result)
        self.assertIn("登录文件　已配置", result)
        self.assertIn("Qt 6 Widgets　未加载", result)
        login.write_text("PRIVATE=hidden")
        self.assertIn("登录文件　未知", self.report(1))
        self.current["gtk-theme"] = "ThemeBridge-unknown"
        self.assertIn("GNOME 主题选择　未知", self.report(1))
        self.assertNotIn("hidden", self.report(1))
        self.assertEqual(login.read_text(), "PRIVATE=hidden")
        other = login.rename(login.with_suffix(".saved"))
        other.write_text(self.app.files()[login])
        login.symlink_to(other)
        self.assertIn("登录文件　未知", self.report(1))

    def test_gtk_process_snapshot_distinguishes_module_from_style(self):
        for binary, version, label in ((GTK3_MODULE, 3, "GTK 3 事件模块"), (GTK4_MODULE, 4, "GTK 4 控件模块")):
            module = self.active / binary
            module.parent.mkdir(parents=True, exist_ok=True)
            module.write_bytes(b"test")
            library = mapping(f"/usr/lib/libgtk-{version}.so.0")
            self.process(9, library + mapping(module, actual=True))
            result = self.report(9)
            self.assertIn(f"GTK {version}　未知（无法从映射确认 CSS）", result)
            self.assertIn(label + "　已加载", [line.strip() for line in result.splitlines()])
            self.assertEqual(result.count("未检查控件外观"), 1)
            self.process(9, library + mapping("/other/" + module.name))
            self.assertIn(label + "　未知", self.report(9))

    def test_mixed_libraries_and_unverified_plugin(self):
        plugin = self.bundle / QT_PLUGINS["quick"]
        plugin.parent.mkdir(parents=True)
        plugin.write_bytes(b"test")
        paths = ["libgtk-3.so.0", "libgtk-4.so.1.23", "libadwaita-1.so.0",
                 "libQt6Widgets.so.6", "libQt6QuickControls2.so.6", "libQt5Widgets.so.5",
                 "libthemebridgeqt5.so (deleted)"]
        self.process(9, "".join(mapping("/other/" + path) for path in paths) + mapping(plugin, actual=True))
        result = self.report()
        self.assertIn("GTK 3　未知", result)
        self.assertIn("GTK 4 / libadwaita　未知", result)
        self.assertIn("Qt 6 Widgets　未知", result)
        self.assertIn("Qt Quick 6　已加载", result)
        self.assertIn("Qt 5 Widgets　未知", result)
        self.assertNotIn("未加载", result)

    def test_quick_without_controls_does_not_imply_widgets(self):
        for version in ("5", "6"):
            with self.subTest(version=version):
                self.process(3, mapping(f"/lib/libQt{version}Quick.so.{version}") +
                             mapping(f"/lib/libQt{version}Widgets.so.{version}"))
                result = self.report(3)
                self.assertIn(f"Qt {version} Widgets　未知", result)
                self.assertNotIn("未加载", result)

    def test_same_name_with_different_identity_is_unconfirmed(self):
        plugin = self.bundle / QT_PLUGINS["qt6"]
        plugin.parent.mkdir(parents=True)
        plugin.write_bytes(b"local")
        other = self.root / plugin.name
        other.write_bytes(b"other")
        for suffix in ("", ".1.0", " (deleted)"):
            with self.subTest(suffix=suffix):
                line = mapping(other, actual=True).rstrip() + suffix + "\n"
                self.process(7, mapping("/usr/lib/libQt6Widgets.so.6") + line)
                self.assertIn("Qt 6 Widgets　未知", self.report(7))

    def test_plugin_hardlink_keeps_its_identity(self):
        plugin = self.bundle / QT_PLUGINS["qt6"]
        plugin.parent.mkdir(parents=True)
        plugin.write_bytes(b"plugin")
        framework = mapping("/usr/lib/libQt6Widgets.so.6")
        for name in ("alias.so", "other-name"):
            with self.subTest(name=name):
                alias = self.root / name
                alias.hardlink_to(plugin)
                self.process(7, framework + mapping(alias, actual=True))
                self.assertIn("Qt 6 Widgets　已加载", self.report(7))

    def test_renamed_plugin_is_unconfirmed_after_replacement(self):
        plugin = self.active / QT_PLUGINS["qt6"]
        plugin.parent.mkdir(parents=True)
        plugin.write_bytes(b"original")
        old = plugin.rename(plugin.with_suffix(".so.old"))
        framework = mapping("/usr/lib/libQt6Widgets.so.6")
        previous = framework + mapping(old, actual=True)
        self.process(7, previous)
        self.assertIn("Qt 6 Widgets　未知", self.report(7))
        plugin.write_bytes(b"replacement")
        self.assertIn("Qt 6 Widgets　未知", self.report(7))
        self.process(7, previous + mapping(plugin, actual=True))
        self.assertIn("Qt 6 Widgets　未知", self.report(7))

    def test_aliases_cannot_turn_a_library_into_another_plugin(self):
        library = self.root / "libQt6Widgets.so.6"
        library.write_bytes(b"widgets")
        plugin = self.active / QT_PLUGINS["qt6"]
        plugin.parent.mkdir(parents=True)
        plugin.symlink_to(library)
        framework = mapping(library, actual=True)
        self.process(7, framework)
        self.assertNotIn("已加载", self.report(7))

        plugin.unlink()
        plugin.hardlink_to(library)
        self.assertIn("Qt 6 Widgets　未知", self.report(7))
        plugin.unlink()
        plugin.write_bytes(b"plugin")
        other = self.active / QT_PLUGINS["qt5"]
        other.parent.mkdir(parents=True)
        other.hardlink_to(plugin)
        self.process(7, framework + mapping(plugin, actual=True))
        self.assertIn("Qt 6 Widgets　未知", self.report(7))
        self.assertNotIn("已加载", self.report(7))

    def test_only_known_frameworks_and_safe_short_names(self):
        paths = ["libQt5Widgets.so.5.backup", "libQt6Quick.so.6", "libQt6Gui.so.6", "libQt6Core.so.6"]
        self.process(20, "".join(mapping("/x/" + path) for path in paths), "unrelated")
        self.process(12, mapping("/private/libgtk-3.so.0"), "A\x1b[2J\nextra")
        self.process(2, mapping("/private/libQt6Widgets.so.6"))
        result = self.report()
        self.assertLess(result.index("PID 2　"), result.index("PID 12　"))
        for private in ("unrelated", "/private", "\x1b", "extra", "PID 20"):
            self.assertNotIn(private, result)
        self.assertIn("PID 20　未知", self.report(20))
        self.assertNotIn("PID 12", self.report(2))

    def test_unreadable_exited_empty_and_truncated_maps(self):
        framework = mapping("/usr/lib/libQt6Widgets.so.6")
        for data in ("", framework + "truncated", framework.rstrip()):
            self.process(7, data)
            self.assertIn("PID 7　未知", self.report(7))
            self.assertNotIn("未加载", self.report(7))
        self.assertIn("已退出", self.report(8))
        target = self.process(7, framework)
        (target / "comm").unlink()
        self.assertIn("已退出", self.report(7))
        original = os.open

        def deny_maps(path, *args, **kwargs):
            if path == "maps":
                raise PermissionError
            return original(path, *args, **kwargs)

        with patch.object(os, "open", side_effect=deny_maps):
            self.assertIn("无法读取", self.report(7))
            self.assertIn("1 个进程状态未知", self.report())
        with patch.object(os, "getuid", return_value=os.getuid() + 1), patch.object(os, "fdopen") as read:
            self.assertIn("不属于当前用户", self.report(7))
            self.assertNotIn("PID 7", self.report())
            read.assert_not_called()

    def test_cli_is_opt_in_and_rejects_invalid_pid(self):
        with redirect_stderr(io.StringIO()):
            for pid in ("0", "-1", "1/comm", "self", "1_2", "2147483648"):
                with self.assertRaises(SystemExit):
                    cli.parser().parse_args(["processes", "--pid", pid])
        self.assertIsNone(cli.parser().parse_args(["processes"]).pid)
        with patch.object(cli, "Desktop") as desktop, patch.object(processes, "report") as report, \
                patch.object(cli, "diagnose") as diagnose, patch.object(cli, "validate"), \
                redirect_stdout(io.StringIO()), patch.object(sys, "argv", ["themebridge", "status"]):
            desktop.return_value.current.return_value = {
                **self.current, "accent-color": "blue", "color-scheme": "default",
            }
            self.assertEqual(cli.main(), 0)
            report.assert_not_called()
            diagnose.assert_called_once()
            sys.argv = ["themebridge", "processes", "--pid", "42"]
            self.assertEqual(cli.main(), 0)
            self.assertEqual(report.call_args.args[-1], 42)
            diagnose.assert_called_once()

    def test_wait_needs_an_explicit_pid_and_never_scans_maps(self):
        with redirect_stderr(io.StringIO()), patch.object(cli, "Desktop") as desktop, \
                patch.object(processes, "_scan") as scan, patch.object(processes, "wait_for_exit") as wait, \
                redirect_stdout(io.StringIO()) as out, patch.object(sys, "argv", ["themebridge", "processes", "--wait"]):
            with self.assertRaises(SystemExit):
                cli.main()
            desktop.assert_not_called()
            wait.assert_not_called()
            sys.argv.extend(["--pid", "42"])
            wait.side_effect = lambda pid, ready: ready()
            self.assertEqual(cli.main(), 0)
            self.assertIn("正在等待 PID 42", out.getvalue())
            self.assertIn("原进程已退出", out.getvalue())
            desktop.assert_not_called()
            scan.assert_not_called()

    @unittest.skipUnless(hasattr(os, "pidfd_open"), "需要 Linux pidfd")
    def test_wait_for_exit_never_closes_the_application(self):
        with subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE) as child:
            try:
                ready = Mock()
                with self.assertRaisesRegex(RuntimeError, "仍在运行"):
                    processes.wait_for_exit(child.pid, ready, timeout=0)
                ready.assert_called_once_with()
                self.assertIsNone(child.poll())
                with patch.object(os, "getuid", return_value=os.getuid() + 1):
                    with self.assertRaisesRegex(RuntimeError, "当前用户"):
                        processes.wait_for_exit(child.pid, self.fail)
                processes.wait_for_exit(child.pid, child.stdin.close, timeout=5)
                self.assertEqual(child.wait(timeout=5), 0)
                with self.assertRaisesRegex(RuntimeError, "已退出或不可见"):
                    processes.wait_for_exit(child.pid, self.fail)
            finally:
                if child.poll() is None:
                    child.terminate()

    @unittest.skipUnless(hasattr(os, "pidfd_open"), "需要 Linux pidfd")
    def test_wait_does_not_report_exit_if_pid_was_reused_during_owner_check(self):
        with patch.object(processes.select, "poll") as poll:
            poll.return_value.poll.return_value = [(7, processes.select.POLLIN)]
            with self.assertRaisesRegex(RuntimeError, "已退出或无法确认"):
                processes.wait_for_exit(os.getpid(), self.fail)
            poll.return_value.poll.assert_called_once_with(0)

    @unittest.skipUnless((BUNDLE / QT_PLUGINS["qt6"]).is_file() and Path("/proc/self/maps").is_file(),
                         "需要 Linux proc 和已构建的 Qt 6 插件")
    def test_child_loads_plugin_then_exits(self):
        # 用管道同步，避免把子进程初始化期间的映射当作最终结果。
        script = """
import ctypes, sys
ctypes.CDLL("libQt6Widgets.so.6")
print("ready", flush=True)
input()
ctypes.CDLL(sys.argv[1])
print("loaded", flush=True)
input()
"""
        with patch.object(processes, "BUNDLE", BUNDLE), subprocess.Popen(
                [sys.executable, "-c", script, BUNDLE / QT_PLUGINS["qt6"]],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
            def check():
                return processes.report(self.app, self.current, child.pid)

            try:
                self.assertEqual(child.stdout.readline().strip(), "ready")
                self.assertIn("Qt 6 Widgets　未加载", check())
                child.stdin.write("\n")
                child.stdin.flush()
                self.assertEqual(child.stdout.readline().strip(), "loaded")
                self.assertIn("Qt 6 Widgets　已加载", check())
            finally:
                child.terminate()
                child.wait(timeout=5)
            self.assertIn("已退出", check())
