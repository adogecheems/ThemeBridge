# SPDX-License-Identifier: GPL-3.0-or-later
"""进程已创建、映射在后台与真正取得焦点必须分别证明。"""
from copy import deepcopy
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

from tools.desktop_session.app_focus import acquire, await_process, console_command, mapped_dialog, verify_switch
from tools.desktop_session.app_plan import DESKTOP
from tools.desktop_session.app_review import review_requests

APP = "nautilus"
DESK = DESKTOP[APP]
PROC = dict(pid=42, ticks=120, exe=APP)
START = 1000000


def window(**changes):
    target = dict(pid=42, appId=DESK, wmClass="org.gnome.Nautilus", title="archive", mapped=True,
                  hidden=False, focused=False, client=0, sequence=8, frame=[190, 120, 890, 550])
    return dict(target, **changes)


def source(stamp, *windows):
    return dict(pid=222, sequence=9, stamp=stamp, since=700000, appId="org.gnome.Console.desktop",
                mapped=True, hidden=False, focused=True, overview=False, client=0, background=list(windows))


def reached(**changes):
    return dict(window(focused=True, overview=False, since=3500000, stamp=4700000, background=[]), **changes)


def wait(probe, reason, timeout):
    for _ in range(10):
        if result := probe():
            return result
    raise TimeoutError(reason)


class ConsoleTests(unittest.TestCase):
    def test_shell_waits_for_its_own_go_ahead_and_preserves_arguments(self):
        with tempfile.TemporaryDirectory(prefix="console ' ") as folder:
            root = Path(folder)
            gate, ready, ran = root / "gate", root / "shell", root / "started"
            os.mkfifo(gate)
            args = ["bash", "-c", 'echo "$PPID" "$1" > "$2"; exit 7', "_", "a $b; c", str(ran)]
            cmd = console_command(args, ready, gate)
            for allowed in (False, True):
                ready.unlink(missing_ok=True)
                master, slave = os.openpty()
                self.addCleanup(os.close, master)
                self.addCleanup(os.close, slave)
                with subprocess.Popen(["bash", "--norc", "-ic", cmd], stdin=slave, env={"HOME": folder},
                                      stderr=subprocess.DEVNULL, start_new_session=True) as proc:
                    try:
                        deadline = time.monotonic() + 5
                        while not (ready.exists() and ready.stat().st_size) and time.monotonic() < deadline:
                            time.sleep(.01)
                        self.assertEqual(int(ready.read_text()), proc.pid)
                        self.assertIsNone(proc.poll())
                        self.assertFalse(ran.exists())
                        with os.fdopen(os.open(gate, os.O_WRONLY | os.O_NONBLOCK), "w") as stream:
                            print(proc.pid if allowed else proc.pid + 1, file=stream)
                        self.assertEqual(proc.wait(timeout=5), 7 if allowed else 125)
                        if allowed:
                            self.assertEqual(ran.read_text(), f"{proc.pid} a $b; c\n")
                        else:
                            self.assertFalse(ran.exists())
                    finally:
                        if proc.poll() is None:
                            proc.kill()


class FocusTests(unittest.TestCase):
    def setUp(self):
        self.actions = []
        self.first = source(1600000, window())
        self.last = source(2700000, window())

    def drive(self, *views, processes=(PROC, PROC), clock=(3000000, 3300000)):
        samples, times, ids = iter(views), iter(clock), iter(processes)

        def request(action, view):
            self.actions.append((action, view))

        return acquire(wait, lambda: next(samples, None), lambda: next(ids), request,
                       42, DESK, START, clock=lambda: next(times))

    def test_process_start_timeout_and_duplicate(self):
        with self.assertRaisesRegex(TimeoutError, "未启动"):
            await_process(wait, lambda _: [], APP)
        with self.assertRaisesRegex(ValueError, "唯一"):
            await_process(wait, lambda _: [42, 77], APP)
        self.assertEqual(await_process(wait, lambda _: [42], APP), 42)

    def test_starting_behind_console_is_not_enough_to_switch(self):
        for bad in ([], [window(mapped=False)], [window(hidden=True)], [window(pid=89)],
                    [window(appId="other")], [window(), window(sequence=7)]):
            with self.subTest(bad=bad), self.assertRaisesRegex(TimeoutError, "未见稳定"):
                self.drive(source(1600000, *bad), source(2700000, *bad))
        with self.assertRaises(TimeoutError):
            self.drive(reached(mapped=False))
        self.assertFalse(self.actions)

    def test_naturally_focused_does_not_switch(self):
        view, result = self.drive(None, source(1400000), self.first, reached())
        self.assertEqual(view, reached())
        self.assertIsNone(result)
        self.assertFalse(self.actions)

    def test_window_motion_or_appearing_just_before_timeout_is_not_stable(self):
        for other in (source(2690000, window(sequence=7)), source(1700000, window()),
                      source(2900000, window(frame=[0, 0, 890, 550])), dict(self.last, overview=True)):
            with self.assertRaises(TimeoutError):
                self.drive(self.first, other)
        self.assertFalse(self.actions)

    def test_cycle_requires_unique_already_mapped_dialog(self):
        main = dict(title="qBittorrent", sequence=8)
        self.assertEqual(mapped_dialog(dict(main, windows=[[7, "Test.pdf"]])), 7)
        for windows in ([], [[7, None]], [[8, "Test.pdf"]], [[7, "Test.pdf"], [9, "Test.pdf"]]):
            self.assertIsNone(mapped_dialog(dict(main, windows=windows)))

    def test_after_request_must_reach_the_original_window(self):
        for view in (self.last, reached(pid=10), reached(mapped=False)):
            with self.assertRaisesRegex(TimeoutError, "前台"):
                self.drive(self.first, self.last, view)
        for view in (reached(sequence=10), reached(title="other"), reached(since=2500000)):
            with self.assertRaises(ValueError):
                self.drive(self.first, self.last, view)
        with self.assertRaises(ValueError):
            self.drive(self.first, self.last, reached(), processes=(PROC, dict(PROC, ticks=130)))
        self.assertEqual(len(self.actions), 7)

    def test_stale_sample_or_wrong_process_before_input(self):
        with self.assertRaises(ValueError):
            self.drive(self.first, self.last, clock=(4900000,))
        with self.assertRaises(ValueError):
            self.drive(self.first, self.last, processes=(dict(PROC, pid=51),))
        self.assertFalse(self.actions)

    def test_replay_rejects_changed_mapping_process_or_chronology(self):
        view, result = self.drive(self.first, self.last, reached())
        self.assertEqual(view, reached())
        action, before = self.actions[0]
        self.assertEqual(action, "focus")
        verify_switch(before, result, PROC, DESK, START)
        for corrupted in (dict(before, process=dict(PROC, ticks=128)), dict(before, sent=1000000),
                          dict(before, first=self.last), dict(before, last=source(2700000))):
            with self.assertRaises(ValueError):
                verify_switch(corrupted, result, PROC, DESK, START)
        for key, value in (("focused", False), ("pid", 49), ("stamp", 2200000)):
            changed = deepcopy(result)
            changed["view"][key] = value
            with self.assertRaises(ValueError):
                verify_switch(before, changed, PROC, DESK, START)

    def test_trace_binds_the_focus_shot_and_next_application_view(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            view, switch = self.drive(self.first, self.last, reached())
            row = dict(PROC, application=APP, phase="before", entry="terminal", switch=switch, start=START,
                       before=view, middle=reached(stamp=5000000), after=reached(stamp=6000000))
            requests = []
            for op, observation in (("focus", self.actions[0][1]), ("main", view),
                                    ("active", row["middle"]), ("exit", row["after"])):
                action = "before-nautilus-terminal-" + op
                requests.append(dict(kind="request", index=0, action=action, app=dict(
                    application=APP, entry="terminal", phase="before", operation=op, view=observation)))
                if op != "exit":
                    (dest / f"00-{action}.png").write_bytes(op.encode())
            images = {}
            review_requests(0, row, requests.copy(), dest, images)
            self.assertEqual(len(images), 3)
            with self.assertRaisesRegex(ValueError, "切窗操作"):
                review_requests(0, row, requests[1:], dest, {})
            with self.assertRaisesRegex(ValueError, "原窗口"):
                review_requests(0, dict(row, before=reached(sequence=65)), requests.copy(), dest, {})
            (dest / "00-before-nautilus-terminal-focus.png").unlink()
            with self.assertRaisesRegex(ValueError, "缺少或重复图像"):
                review_requests(0, row, requests.copy(), dest, {})
