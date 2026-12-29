# SPDX-License-Identifier: GPL-3.0-or-later
"""在独立用户目录、总线和显示中核对真实进程。仅关闭本测试建立的管道。"""
from contextlib import contextmanager
from dataclasses import replace
import os
from pathlib import Path
from select import select
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/fixtures/process_evidence"
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from themebridge import processes
from themebridge.core import BUNDLE
from themebridge.diagnostics import TakeoverTarget
from themebridge.engines import QT_PLUGINS, QT_STYLE


@unittest.skipUnless(sys.platform == "linux", "需要 Linux 进程映射")
class IsolatedInstances(unittest.TestCase):
    def setUp(self):
        for tool in ("xvfb-run", "Xvfb", "xauth", "dbus-run-session"):
            if not shutil.which(tool):
                self.skipTest("缺少独立桌面工具 " + tool)
        (ROOT / "build").mkdir(exist_ok=True)
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(dir=ROOT / "build")))
        self.env = dict(PATH=os.environ["PATH"], LANG="C.UTF-8", HOME=str(self.home),
                        XDG_RUNTIME_DIR=str(self.home), TMPDIR=str(self.home), GSETTINGS_BACKEND="memory",
                        GTK_A11Y="none", ADW_DISABLE_PORTAL="1", GDK_BACKEND="x11", GSK_RENDERER="cairo",
                        GDK_DISABLE="gl,vulkan", GIO_USE_VFS="local", QT_QPA_PLATFORM="xcb",
                        DBUS_SYSTEM_BUS_ADDRESS="disabled:", QT_QPA_PLATFORMTHEME="generic")
        self.bus = self.home / "session.conf"
        self.bus.write_text("""<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen>
          <auth>EXTERNAL</auth><policy context="default"><allow send_destination="*"/>
          <allow receive_sender="*"/><allow own="*"/></policy></busconfig>""")

    def verify(self, framework):
        cmd = ["xvfb-run", "-a", "dbus-run-session", "--config-file", self.bus, "--",
               sys.executable, __file__, "--isolated", framework]
        result = subprocess.run(cmd, env=self.env, cwd=ROOT, capture_output=True, text=True, timeout=70)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_css_read_without_persistent_mapping(self):
        self.verify("gtk4")

    def test_window_tray_connection_fallback_and_reopen(self):
        if not (BUNDLE / QT_PLUGINS["qt6"]).is_file():
            self.skipTest("需要已构建的 Qt 6 Widgets 插件")
        if not shutil.which("pkg-config") or not shutil.which("c++"):
            self.skipTest("需要 Qt 6 测试窗口编译工具")
        flags = subprocess.run(["pkg-config", "--cflags", "--libs", "Qt6Widgets", "Qt6DBus"],
                               capture_output=True, text=True, env=self.env)
        if flags.returncode:
            self.skipTest("缺少 Qt6Widgets 或 Qt6DBus 的开发文件")
        subprocess.run(["c++", "-std=c++17", "-fPIC", FIXTURES / "qt.cpp", "-o", self.home / "fixture",
                        *shlex.split(flags.stdout)], cwd=self.home, env=self.env, check=True, timeout=60)
        self.verify("qt6")


@contextmanager
def child(command, env):
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
    try:
        yield process
    finally:
        process.stdin.close()
        process.wait(timeout=8)
        process.stdout.close()
        if process.returncode:
            raise RuntimeError(f"临时窗口返回 {process.returncode}")


def state(process, command=None):
    if command:
        process.stdin.write(command + "\n")
        process.stdin.flush()
    if not select([process.stdout], [], [], 10)[0]:
        raise RuntimeError("等待临时窗口超时")
    return process.stdout.readline().strip().lower()


def isolated(framework):
    from tools.visual import x11
    home = Path.home()
    if home.parent != ROOT / "build" or not (home / "session.conf").is_file():
        raise RuntimeError("需要临时工作目录")
    x, display, _ = x11.connect()
    x.XCloseDisplay(display)
    target = TakeoverTarget(framework, "unknown", "adwaita", "standard", str(home), "test")
    if framework == "gtk4":
        css = home / "sample.css"
        css.write_text("@define-color fixture_color #010203;")
        with child([sys.executable, FIXTURES / "gtk.py", css], os.environ) as process:
            assert state(process) == "ready"
            assert str(css) not in Path(f"/proc/{process.pid}/maps").read_text()
            bound = processes.bind_instance(target, process.pid)
            result = processes.check_instance(bound)
            assert result.status == "unknown" and "解除映射" in result.reason, result
        return

    from themebridge import resident
    resident.Adw.init()
    bus = resident.Gio.bus_get_sync(resident.Gio.BusType.SESSION, None)
    name = "org.example.ThemeBridgeFixture"
    assert resident.registered_instance(bus, name) is None
    plugin = home / QT_PLUGINS["qt6"]
    plugin.parent.mkdir(parents=True)
    shutil.copyfile(BUNDLE / QT_PLUGINS["qt6"], plugin)
    env = dict(os.environ, QT_STYLE_OVERRIDE=QT_STYLE, QT_PLUGIN_PATH=str(home / "qt/qt6"))
    command = [home / "fixture"]
    initial = QT_STYLE.lower() + " 1 1"
    before = processes.launch_mark(target)
    time.sleep(2 / os.sysconf("SC_CLK_TCK"))
    with child(command, env) as first:
        assert state(first) == initial
        bound = processes.bind_instance(target, first.pid)

        def until(read):
            end = time.monotonic() + 8
            while time.monotonic() < end:
                resident.GLib.MainContext.default().iteration(False)
                if read():
                    return
                time.sleep(.005)
            raise RuntimeError("等待常驻应用检查超时")

        entry = Mock()
        entry.get_display_name.return_value = "测试程序"
        entry.get_icon.return_value = None
        with patch.object(resident, "_registered_apps", return_value=[(name, entry)]):
            dialog = resident.RunningApps(bus)
            until(lambda: dialog._owners.get(name, (None,))[0])
        rows = dialog.get_extra_child().get_first_child().get_child()
        if isinstance(rows, resident.Gtk.Viewport):
            rows = rows.get_child()
        row = rows.get_row_at_index(0)

        def inspect(text):
            row.emit("activated")
            until(lambda: text in row.get_subtitle())
            assert row.get_activatable()

        inspect("当前进程")
        assert str(first.pid) in row.get_subtitle()
        assert resident.registered_instance(bus, name, owner=":1.9999") is None
        assert resident.registered_instance(bus, dialog._owners[name][0]) is None
        assert resident.registered_instance(bus, name) == bound.instance
        loaded = resident.check_registered(bus, name, bound, before=before)
        assert loaded.status == "loaded" and any(e.outcome == "new" for e in loaded.evidence), loaded
        previous = processes.launch_mark(bound)
        assert state(first, "close") == QT_STYLE.lower() + " 0 1"
        assert state(first, "open") == initial
        inspect("仍为原实例")
        same = processes.bind_instance(target, first.pid)
        reused = resident.check_registered(bus, name, same, before=previous)
        assert reused.status == "loaded" and any(e.outcome == "resident" for e in reused.evidence), reused
        assert state(first, "fallback") == "fusion 1 1"
        fallback = replace(same)
        result = resident.check_registered(bus, name, fallback, evidence=[
            fallback.evidence("probe", "match", "探针通过"),
            fallback.evidence("control", "conflict", "隔离窗口实际按钮样式为 Fusion")])
        assert result.status == "conflict", result
        assert any(e.stage == "qt6" and e.outcome == "match" for e in result.evidence), result
        # 替换副本后只剩旧文件映射，不能因同名推断它来自新的部署。
        shutil.copyfile(BUNDLE / QT_PLUGINS["qt6"], home / "replacement")
        (home / "replacement").replace(plugin)
        old = processes.check_instance(replace(same), before=previous)
        assert any(e.outcome == "restart" for e in old.evidence), old

        owner = dialog._owners[name][0]

        def rebind_during_check():
            yield same.evidence("control", "conflict", "同一进程切换了总线连接")
            assert state(first, "rebind") == "fusion 1 1"

        changed = resident.check_registered(bus, name, same, owner=owner, evidence=rebind_during_check())
        assert changed.status == "unknown" and "会话名称" in changed.reason, changed
        until(lambda: dialog._owners[name][0] not in (None, owner))
        assert resident.registered_instance(bus, name) == same.instance
        assert resident.registered_instance(bus, name, owner=owner) is None

        def release_during_check():
            yield same.evidence("control", "conflict", "检查过程中连接已断开")
            assert state(first, "release") == "fusion 1 1"

        lost = resident.check_registered(bus, name, same, evidence=release_during_check())
        assert lost.status == "unknown" and "会话名称" in lost.reason, lost
        assert resident.check_registered(bus, name, same).status == "unknown"
        assert processes.process_identity(first.pid) == same.instance
        until(lambda: row.get_subtitle() == "已断开")
        assert not row.get_activatable()
        assert state(first, "private") == "fusion 1 1"
        denied = processes.check_instance(replace(same))
        assert denied.status == "unknown", denied
        if os.geteuid() != 0:
            assert "权限" in denied.reason, denied
    assert processes.check_instance(bound).status == "unknown"
    mark = processes.launch_mark(target)
    time.sleep(2 / os.sysconf("SC_CLK_TCK"))
    with child(command, env) as second:
        assert state(second) == initial
        until(lambda: row.get_activatable())
        inspect("已换为另一实例")
        dialog._cleanup()
        assert not dialog._watches
        fresh = processes.bind_instance(target, second.pid)
        assert bound.instance != fresh.instance
        assert resident.check_registered(bus, name, bound).status == "unknown"
        active = resident.check_registered(bus, name, fresh, before=mark)
        assert active.status == "loaded" and any(e.outcome == "new" for e in active.evidence), active


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--isolated":
        isolated(sys.argv[2])
    else:
        unittest.main()
