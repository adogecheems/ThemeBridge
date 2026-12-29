# SPDX-License-Identifier: GPL-3.0-or-later
"""独立测试窗口只验证回放器的事件与取帧，不计入七端覆盖。"""
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cairo

from themebridge.engines import REGISTRY
from tools.visual.workspace.replay.audit import audit
from tools.visual.workspace.replay.display import Display, hit_point
from tools.visual.workspace.replay.launch import verify_load
from tools.visual.workspace.replay.session import ROOT, private_desktop, write
from tools.visual.workspace.replay.worker import Driver, check_identity, reached
from tools.visual.workspace.spec import validate


def options(key="qt6"):
    return dict(framework=key, layout="modern", style="soft", native=False, scale=1,
                high_contrast=False, page="transfers", scenario="page")


def libraries(key):
    return {p.resolve() for p in REGISTRY[key].paths(ROOT / "build/bundle", "Example") if p.suffix == ".so"}


def sample():
    data = validate.read_json(validate.ROOT / "ready.json")
    data.update(framework="qt6", pid=3141,
                load=dict(style="themebridgeqt", styleId="soft", requestedTheme="soft",
                          fallbackReason="", drawingFallbackReason=""))
    return data


class ReplayTests(unittest.TestCase):
    def test_clipped_hit_requires_visible_point(self):
        obj = dict(rect=[-40, 20, 80, 100], clip=[-10, 10, 30, 60])
        window = dict(width=80, height=50)
        self.assertEqual(hit_point(obj, window), (10, 35))
        with self.assertRaises(ValueError):
            hit_point(dict(obj, hit=[20, 40]), window)
        with self.assertRaises(ValueError):
            hit_point(dict(obj, clip=[80, 0, 5, 5]), window)

    def test_only_fully_offscreen_toplevel_is_moved(self):
        display = Display.__new__(Display)
        display.screen = SimpleNamespace(width=2880, height=2048)
        display.x, display.display, display.moves = Mock(), None, []
        attrs = SimpleNamespace(x=-2240, y=0, width=2240, height=1520, redirect=1)
        self.assertFalse(display.place(40, attrs))
        attrs.redirect, attrs.x = 0, -2239
        self.assertFalse(display.place(40, attrs))
        attrs.x = -2240
        self.assertTrue(display.place(40, attrs))
        display.x.XMoveWindow.assert_called_once_with(None, 40, 0, 0)
        self.assertEqual(display.moves[0]["fromPx"], [-2240, 0])

    def test_wrong_identity_stale_and_error(self):
        state = sample()
        process = SimpleNamespace(pid=3141)
        check_identity(state, copy.deepcopy(state), process, options())
        for changed in (dict(seq=0), dict(focus=None), dict(seq=2, pid=7), dict(seq=2, framework="qt5"),
                        dict(seq=2, layout="classic"), dict(status="error", code="test", message="退出")):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                check_identity(dict(state, **changed), state, process, options())

    def test_wrong_plugin_fallback_and_unloaded(self):
        state = sample()
        for mapped, change in ((libraries("qt5"), {}), (libraries("qt6"), {"style": "Fusion"}),
                               (libraries("qt6"), {"styleId": "standard"}),
                               (libraries("qt6"), {"fallbackReason": "missing"}),
                               (libraries("qt6"), {"drawingFallbackReason": "unknown"}),
                               (libraries("qt6"), {"requestedTheme": "old"})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_load(options(), "Example", dict(load=state["load"] | change), mapped)

    def test_high_contrast_requires_exact_reason(self):
        data = sample()
        opts = dict(options(), high_contrast=True)
        with self.assertRaises(ValueError):
            verify_load(opts, "Example", data, libraries("qt6"))
        data["load"].update(styleId="standard", fallbackReason="high-contrast")
        verify_load(opts, "Example", data, libraries("qt6"))
        with self.assertRaises(ValueError):
            verify_load(options(), "Example", data, libraries("qt6"))

    def test_kirigami_is_not_regular_quick(self):
        state = sample()
        state["load"].update(quickLoaded=True)
        with self.assertRaisesRegex(ValueError, "平台"):
            verify_load(options("kirigami"), "Example", state, libraries("kirigami"))
        state["load"]["kirigamiLoaded"] = True
        self.assertTrue(verify_load(options("kirigami"), "Example", state, libraries("kirigami"))["managed"])

    def test_native_cannot_replace_managed(self):
        state = dict(load=dict(gtkVersion="4.22", adwVersion="1.9", marker=False))
        mapped = {Path("/usr/lib/libadwaita-1.so.0")}
        opts = options("libadwaita")
        with self.assertRaises(ValueError):
            verify_load(opts, "Example", state, mapped)
        with self.assertRaises(ValueError):
            verify_load(options("gtk4"), "Example", state, mapped)
        self.assertFalse(verify_load(dict(opts, native=True), "Default", state, mapped)["managed"])

    def test_wrong_row_page_and_hidden_sample(self):
        step = validate.load_manifest()["scenarios"]["handoff"]["steps"][3]
        multi = validate.read_json(validate.ROOT / "multi.json")
        self.assertTrue(reached(step, multi, {}, {}))
        self.assertFalse(reached(step, dict(multi, page="files"), {}, {}))
        multi["values"]["selected"] = ["t01", "t04"]
        self.assertFalse(reached(step, multi, {}, {}))
        multi["values"]["selected"] = ["t01", "t03"]
        multi["objects"]["row.t03"]["rect"] = [3000, 0, 80, 20]
        with self.assertRaises(ValueError):
            reached(step, multi, {}, {})

    def test_timeout_and_absent_or_disabled_target(self):
        driver = Driver(Mock(), Mock(), Path("."), {"options": options()}, None, {})
        with self.assertRaises(TimeoutError):
            driver.collect({"id": "late", "atMs": 80, "expect": {}, "sample": []}, {}, -100)
        for action, name in (("type", "row.t01"), ("click", "row.t10")):
            with self.assertRaises(ValueError):
                driver.send(dict(action=action, target=name), sample())
        state = sample()
        state["objects"]["search"]["states"] = ["disabled"]
        with self.assertRaises(ValueError):
            driver.send(dict(action="click", target="search"), state)

    def test_tab_cannot_skip_action(self):
        display = Mock()
        driver = Driver(Mock(), display, Path("."), {"options": options()}, None, {})
        driver.read = Mock(side_effect=[dict(sample(), focus=None), sample()])
        with patch("time.sleep"):
            self.assertEqual(driver.tab_to("search"), ["search"])
            display.key.assert_called_once_with("Tab")
            driver.read = Mock(side_effect=[dict(sample(), focus=None), sample(),
                                            sample(), dict(sample(), focus=None)] * 3)
            with self.assertRaises(RuntimeError):
                driver.tab_to("row.t03")

    def test_slow_focus_notification_does_not_queue_two_tabs(self):
        display = Mock()
        driver = Driver(Mock(), display, Path("."), {"options": options()}, None, {})
        old = dict(sample(), focus=None)
        driver.read = Mock(side_effect=[old, old, old, dict(sample(), seq=2)])
        with patch("time.sleep"), patch("time.monotonic", side_effect=[1.0, 1.30, 1.44]):
            self.assertEqual(driver.tab_to("search"), ["search"])
        display.key.assert_called_once_with("Tab")

    def test_missing_image_and_wrong_build(self):
        with TemporaryDirectory() as folder:
            output = Path(folder)
            write(output / "request.json", options())
            shutil.copyfile(validate.ROOT / "data.json", output / "data.json")
            report = dict(options=options(), environment={"theme": "Example"}, run="r", build="b", pid=3141, steps=[])
            display = Mock(xid=1, origin=[0, 0], size=[1120, 760])
            display.capture_frame.return_value = cairo.ImageSurface(cairo.FORMAT_RGB24, 1120, 760)
            driver = Driver(Mock(), display, output, report, validate.load_manifest(), None)
            with patch("tools.visual.workspace.replay.worker.mapped_files", return_value=libraries("qt6")):
                driver.record({"id": "ready"}, {}, sample(), driver.start, None)
            audit(output, report)
            with self.assertRaises(ValueError):
                audit(output, dict(report, steps=[]))
            with self.assertRaises(ValueError):
                audit(output, dict(report, build="another"))
            (output / "00-ready.png").unlink()
            with self.assertRaisesRegex(ValueError, "图像"):
                audit(output, report)

    @unittest.skipUnless(shutil.which("xvfb-run") and shutil.which("xrandr") and shutil.which("dbus-run-session"),
                         "需要私有 Xvfb、xrandr 和会话总线")
    def test_real_popup_focus_input_and_capture(self):
        with private_desktop() as (env, prefix):
            # 不向运行测试的桌面进程注入输入。连接后还会独立核对 X 服务器身份。
            result = subprocess.run([*prefix, sys.executable, "-c", _WINDOW_TEST], env=env, cwd=ROOT,
                                    capture_output=True, text=True, timeout=25)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(json.loads(result.stdout), ["open", "typed", "closed"])


_FIXTURE = """
import json
import gi
gi.require_version('Gtk','3.0')
from gi.repository import Gtk,GLib
w=Gtk.Window()
w.set_title('同名窗口')
button=Gtk.Button(label='打开')
w.add(button)
def report(name,win):
    print(json.dumps([name,win.get_window().get_xid(),*win.get_size()]),flush=True)
    return False
def open_dialog(*a):
    d=Gtk.Dialog(title='同名窗口',transient_for=w,modal=True)
    e=Gtk.Entry()
    d.get_content_area().add(e)
    e.connect('changed',lambda e: report('typed',d) if e.get_text()=='hi' else None)
    def close(*a):
        d.destroy()
        button.grab_focus()
        GLib.timeout_add(80,report,'closed',w)
    d.connect('response',close)
    d.add_button('取消',Gtk.ResponseType.CANCEL)
    d.show_all()
    e.grab_focus()
    GLib.timeout_add(80,report,'open',d)
button.connect('clicked',open_dialog)
w.show_all()
GLib.timeout_add(80,report,'ready',w)
Gtk.main()
"""
_WINDOW_TEST = """
import subprocess, sys, json, time, select
from tools.visual.workspace.replay.display import Display, prepare_display
prepare_display()
p=subprocess.Popen([sys.executable,'-c',%r],stdout=subprocess.PIPE,text=True)
screen=Display(p,1)
def observe(expected):
    end=time.monotonic()+4
    while time.monotonic()<end:
        screen.sync()
        if select.select([p.stdout],[],[],.02)[0]:
            name,xid,w,h=json.loads(p.stdout.readline())
            assert name==expected, name
            window=dict(width=w,height=h,xid=xid,scale=1)
            assert screen.sync(window)
            time.sleep(.08)
            assert screen.capture_frame().get_width()==w
            return window
    raise TimeoutError(expected)
try:
    root=observe('ready')
    state=dict(window=root,objects={'button':{'rect':[0,0,root['width'],root['height']]}})
    screen.pointer(dict(action='click',target='button'),state)
    dialog=observe('open')
    assert root['xid']!=dialog['xid']
    screen.key('h')
    screen.key('i')
    assert observe('typed')['xid']==dialog['xid']
    screen.key('Escape')
    assert observe('closed')['xid']==root['xid']
    print(json.dumps(['open','typed','closed']))
finally:
    screen.close()
    p.terminate()
    p.wait()
""" % _FIXTURE
