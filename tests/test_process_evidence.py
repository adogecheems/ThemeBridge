# SPDX-License-Identifier: GPL-3.0-or-later
"""只读取模拟 proc 目录及本测试自行启动的隔离子进程。"""
from dataclasses import replace
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from themebridge import processes, qt_login
from themebridge.diagnostics import TakeoverTarget
from themebridge.engines import GTK3_MODULE, GTK4_MODULE, QT_PLUGINS


def stat_line(pid=31, start=42, state="S"):
    # stat 的命令名中可以合法地包含换行和右括号。
    return f"{pid} (private)\n) task) {state} " + "0 " * 18 + f"{start} 0 0\n"


def mapping(path, permissions="r-xp", *, identity=None):
    if identity:
        dev, ino = identity.st_dev, identity.st_ino
    else:
        dev, ino = os.makedev(8, 33), 12345
    return f"1000-2000 {permissions} 00000000 {os.major(dev):02x}:{os.minor(dev):02x} {ino} {path}\n"


def checks(target):
    return [target.evidence("config", "match", "本次部署有效"),
            target.evidence("entry", "match", "此入口继承正确"),
            target.evidence("window", "observed", "独立实窗取样", observed=(target.theme, target.variant)),
            target.evidence("control", "match", "控件对照符合所选变体")]


class InstanceEvidence(TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.bundle = root / "active bundle"
        self.proc = root / "proc"
        self.task = self.proc / "31"
        self.task.mkdir(parents=True)
        self.stat = self.task / "stat"
        self.stat.write_text(stat_line())
        self.maps = self.task / "maps"
        self.library = mapping("/usr/lib/libQt6Widgets.so.6")
        self.plugin = self.make_plugin("qt6")
        self.maps.write_text(self.library + mapping(self.plugin, identity=self.plugin.stat()))
        self.target = TakeoverTarget("qt6", "menu", "adwaita", "soft", str(self.bundle), "session", (31, 42))
        self.before = replace(processes.launch_mark(self.target), previous=None, ticks=40)

    def make_plugin(self, key):
        paths = {**QT_PLUGINS, "gtk3-module": GTK3_MODULE, "gtk4-module": GTK4_MODULE}
        path = self.bundle / paths[key]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"plugin")
        return path

    def check(self, target=None, **kwargs):
        return processes.check_instance(target or self.target, proc=self.proc, **kwargs)

    def test_bound_identity_is_fresh_and_reads_no_unrelated_proc_files(self):
        original = os.open
        files = []

        def track(path, *args, **kwargs):
            if "dir_fd" in kwargs:
                files.append(path)
            return original(path, *args, **kwargs)

        with patch.object(os, "open", side_effect=track):
            bound = processes.bind_instance(self.target, 31, proc=self.proc)
            self.assertEqual(bound.instance, (31, 42))
            self.assertNotEqual(bound.request, self.target.request)
            result = self.check(bound, before=self.before, evidence=checks(self.target))
        self.assertEqual(result.status, "loaded")
        self.assertEqual(files, ["stat", "stat", "maps", "stat"])
        self.assertNotIn("private", str(result.evidence))
        self.assertEqual(self.check(bound, before=self.before, evidence=checks(bound)).status, "effective")
        for key, value in (("session", "new"), ("entry", "terminal"), ("framework", "qt5")):
            other = replace(bound, **{key: value})
            self.assertEqual(self.check(other, before=self.before, evidence=checks(other)).status, "unknown")

    def test_age_needs_a_comparison_and_no_reused_verdict(self):
        evidence = checks(self.target)
        for ticks, status in ((40, "effective"), (42, "unknown"), (44, "loaded")):
            result = self.check(before=replace(self.before, ticks=ticks), evidence=evidence)
            self.assertEqual(result.status, status)
        evidence.append(self.target.evidence("instance", "new", "外部猜测"))
        self.assertEqual(self.check(evidence=evidence).status, "loaded")
        self.assertEqual(self.check(before=self.before).status, "loaded")
        self.assertEqual(self.check(before=self.before, evidence=[
            self.target.evidence("probe", "match", "独立探针正常")]).status, "loaded")
        for entry in ("probe", "preview", "run"):
            target = replace(self.target, entry=entry)
            marker = replace(self.before, entry=entry)
            self.assertEqual(self.check(target, before=marker, evidence=checks(target)).status, "unknown")

    def test_resident_needs_positive_evidence_of_a_stale_selection(self):
        old = replace(self.target, variant="enhanced")
        mark = processes.launch_mark(old)
        evidence = checks(self.target)
        self.assertEqual(self.check(before=mark, evidence=evidence).status, "loaded")
        evidence[2] = self.target.evidence("window", "observed", "实际使用旧变体", observed=("adwaita", "enhanced"))
        self.assertEqual(self.check(before=mark, evidence=evidence).status, "pending")
        self.assertEqual(self.check(before=self.before, evidence=evidence).status, "conflict")
        evidence.append(self.target.evidence("control", "conflict", "部分控件已回退"))
        self.assertEqual(self.check(before=mark, evidence=evidence).status, "conflict")

    def test_old_known_plugin_is_distinct_from_an_unverified_same_name(self):
        # 配置未变但原文件已被替换，只有旧文件的身份仍在映射中。
        self.plugin.rename(self.plugin.with_suffix(".old"))
        self.make_plugin("qt6")
        self.assertEqual(self.check().status, "unknown")
        self.assertEqual(self.check(before=self.before).status, "conflict")
        mark = replace(self.before, ticks=47)
        self.assertEqual(self.check(before=mark, evidence=checks(self.target)[:1]).status, "pending")
        self.maps.write_text(self.maps.read_text() + mapping(self.plugin, identity=self.plugin.stat()))
        self.assertEqual(self.check(before=mark, evidence=checks(self.target)).status, "unknown")

    def test_deployment_source_not_local_build_and_no_alias_confusion(self):
        path = self.plugin
        self.maps.write_text(self.library + mapping("another-name", identity=path.stat()))
        self.assertEqual(self.check().status, "loaded")
        path.with_name("renamed").hardlink_to(path)
        path.unlink()
        path.symlink_to("renamed")
        self.assertEqual(self.check().status, "unknown")
        path.unlink()
        path.hardlink_to(path.with_name("renamed"))
        other = self.bundle / QT_PLUGINS["qt5"]
        other.parent.mkdir(parents=True)
        other.hardlink_to(path)
        self.assertEqual(self.check().status, "unknown")
        other.unlink()
        self.maps.write_text(self.library + mapping(path, "r--p", identity=path.stat()))
        self.assertEqual(self.check().status, "unknown")
        local = self.bundle.parent / "developer"
        local_plugin = local / QT_PLUGINS["qt6"]
        local_plugin.parent.mkdir(parents=True)
        local_plugin.write_bytes(b"test")
        self.maps.write_text(self.library + mapping(local_plugin, identity=local_plugin.stat()))
        with patch.object(processes, "BUNDLE", local):
            self.assertEqual(self.check().status, "unknown")

    def test_reload_stops_on_exited_or_reused_pid_and_malformed_data(self):
        for data in ("", stat_line(start=43), stat_line(pid=39), stat_line(state="Z"),
                     stat_line(state="X"), stat_line().rstrip(), stat_line(start=0)):
            self.stat.write_text(data)
            self.assertEqual(self.check(before=self.before, evidence=checks(self.target)).status, "unknown")
        for pid in (0, -1, True, "../31", 2**31):
            self.assertIsNone(processes.process_identity(pid, proc=self.proc))
        self.stat.write_text(stat_line())
        self.maps.write_text(self.maps.read_text() + "incomplete")
        self.assertEqual(self.check(before=self.before, evidence=checks(self.target)).status, "unknown")
        self.stat.unlink()
        self.assertIsNone(processes.bind_instance(self.target, 31, proc=self.proc).instance)

    def test_exit_during_observation_and_upgrade_during_read_discard_results(self):
        def late():
            yield from checks(self.target)
            self.stat.write_text(stat_line(state="Z"))

        self.assertEqual(self.check(before=self.before, evidence=late()).status, "unknown")
        self.stat.write_text(stat_line())
        original = processes._mappings

        def replace_plugin(stream, index):
            result = original(stream, index)
            self.plugin.rename(self.plugin.with_suffix(".replaced"))
            self.make_plugin("qt6")
            return result

        with patch.object(processes, "_mappings", side_effect=replace_plugin):
            self.assertEqual(self.check(before=self.before, evidence=checks(self.target)).status, "unknown")

    def test_ownership_permissions_symlinks_and_races(self):
        with patch.object(os, "getuid", return_value=os.getuid() + 1), patch.object(processes, "_proc_file") as read:
            self.assertIn("权限", self.check().reason)
            read.assert_not_called()
        with patch.object(processes, "_mappings", side_effect=PermissionError):
            self.assertIn("权限", self.check(evidence=checks(self.target)).reason)
        original = processes._mappings

        def swap(stream, index):
            result = original(stream, index)
            self.task.rename(self.proc / "exited")
            self.task.mkdir()
            self.stat.write_text(stat_line())
            return result

        with patch.object(processes, "_mappings", side_effect=swap):
            self.assertEqual(self.check(before=self.before, evidence=checks(self.target)).status, "unknown")
        self.maps.symlink_to(self.proc / "exited/maps")
        self.assertEqual(self.check().status, "unknown")

    def test_gtk_styles_cannot_be_deduced_from_a_map(self):
        for key, stage in (("gtk3", "gtk3-css"), ("gtk4", "gtk4-css"), ("libadwaita", "libadwaita-profile")):
            target = replace(self.target, framework=key)
            libs = mapping("libgtk-3.so.0" if key == "gtk3" else "libgtk-4.so.1")
            if key == "libadwaita":
                libs += mapping("libadwaita-1.so.0")
            module = self.make_plugin("gtk3-module" if key == "gtk3" else "gtk4-module")
            libs += mapping(module, identity=module.stat())
            for extra in ("", mapping("gtk.css", "r--p")):
                self.maps.write_text(libs + extra)
                self.assertEqual(self.check(target).status, "unknown")
            self.assertEqual(self.check(target, evidence=[
                target.evidence(stage, "match", "目标实例实测确认样式来源")]).status, "loaded")
        self.assertEqual(self.check(replace(self.target, framework="gtk4")).status, "unknown")

    def test_gtk4_needs_real_control_module_even_with_matching_css_and_window(self):
        for key, stage in (("gtk4", "gtk4-css"), ("libadwaita", "libadwaita-profile")):
            target = replace(self.target, framework=key)
            plugin = self.make_plugin("gtk4-module")
            mark = replace(processes.launch_mark(target), previous=None, ticks=40)
            libs = mapping("libgtk-4.so.1")
            if key == "libadwaita":
                libs += mapping("libadwaita-1.so.0")
            evidence = checks(target) + [target.evidence(stage, "match", "样式来源已核实")]
            for wrong in ("", mapping("libthemebridge-loader.so"), mapping(plugin),
                          mapping(plugin, "r--p", identity=plugin.stat())):
                self.maps.write_text(libs + wrong)
                result = self.check(target, before=mark, evidence=evidence)
                self.assertEqual(result.status, "unknown")
                self.assertIn("GTK 4 控件模块", result.reason)
            self.maps.write_text(libs + mapping(plugin, identity=plugin.stat()))
            self.assertEqual(self.check(target, before=mark, evidence=evidence).status, "effective")
            plugin.rename(plugin.with_suffix(".previous"))
            self.make_plugin("gtk4-module")
            self.assertEqual(self.check(target, before=mark, evidence=evidence).status, "conflict")
            older = replace(mark, previous=target.instance)
            self.assertEqual(self.check(target, before=older, evidence=evidence).status, "pending")

    def test_qt_versions_are_not_interchangeable(self):
        qt5 = replace(self.target, framework="qt5")
        key = self.make_plugin("qt5")
        qt5_library = mapping("libQt5Widgets.so.5")
        qt5_plugin = mapping(key, identity=key.stat())
        self.assertEqual(self.check(qt5).status, "unknown")
        self.maps.write_text(self.library + qt5_plugin)
        self.assertEqual(self.check(qt5).status, "unknown")
        self.assertEqual(self.check().status, "unknown")
        self.maps.write_text(qt5_library + qt5_plugin)
        self.assertEqual(self.check(qt5).status, "loaded")
        self.assertEqual(self.check().status, "unknown")

    def test_quick_colour_module_does_not_imply_style_or_kirigami(self):
        target = replace(self.target, framework="kirigami")
        module = self.make_plugin("quick")
        platform = self.make_plugin("kirigami")
        libs = mapping("libQt6QuickControls2.so.6") + mapping("libKirigamiPlatform.so.6")
        libs += mapping(module, identity=module.stat())
        self.maps.write_text(libs)
        controls = replace(target, framework="quick")
        self.assertEqual(self.check(controls).status, "unknown")
        self.assertEqual(self.check(controls, evidence=[
            controls.evidence("quick", "match", "目标控件样式已核实")]).status, "loaded")
        quick = target.evidence("quick", "match", "实窗控件采用该 Quick 样式")
        self.assertEqual(self.check(target, evidence=[quick]).status, "unknown")
        self.maps.write_text(libs + mapping(platform, identity=platform.stat()))
        self.assertEqual(self.check(target).status, "unknown")
        self.assertEqual(self.check(target, evidence=[quick]).status, "loaded")
        fallback = target.evidence("kirigami", "conflict", "实际平台已回退")
        self.assertEqual(self.check(target, evidence=[quick, fallback]).status, "conflict")

    def test_login_file_is_taken_from_record_not_fixed_name(self):
        state = dict(bundle=str(self.bundle), providers=["qt"], qt_login=qt_login.LATE_LOGIN_FILE)
        app = SimpleNamespace(state=lambda: state, config=self.bundle.parent / "config")
        path, text = qt_login.managed_login(app.config, state)
        path.parent.mkdir(parents=True)
        path.write_text(text)
        self.assertEqual(processes._qt_config(app), "已配置")
        state["qt_login"] = "../../wrong"
        self.assertIn("未知", processes._qt_config(app))
