# SPDX-License-Identifier: GPL-3.0-or-later
"""用独立失效样例核对真实应用验收的判据。"""
import json
from contextlib import contextmanager
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from tools.visual import app_windows
from tools.visual.app_checks import check, focus_errors, paper_colors, settings_selection, transfer_actions, verify_plugins
from tools.visual.applications import measurements, verify_archive
from tools.visual.app_windows import chooser_loaded, chooser_sidebar
from themebridge.engines import KIRIGAMI_PLUGIN


class ApplicationTests(unittest.TestCase):
    def test_quit_finishes_before_forced_cleanup(self):
        for code in (0, 1):
            win = Mock()
            events = []

            @contextmanager
            def launch(*_args):
                try:
                    yield win
                finally:
                    events.append("cleanup")

            def wait(*, timeout):
                events.append("exit")
                return code

            win.return_from_dialog.side_effect = lambda parent: events.append(("focus", parent))
            win.process.wait.side_effect = wait
            with (patch.object(app_windows, "launch", launch),
                  patch.object(app_windows, "choose_file"),
                  patch.object(app_windows, "key", lambda _, *keys: events.append(keys))):
                if code:
                    with self.assertRaisesRegex(RuntimeError, "退出失败"):
                        app_windows.xournal(None, None, 1)
                else:
                    app_windows.xournal(None, None, 1)
            self.assertEqual(events, [("Escape",), ("focus", win.xid), ("Control_L", "q"), "exit", "cleanup"])

    def test_dialog_must_close_before_refocusing_the_parent(self):
        win = Mock()
        win.windows.side_effect = [[12, 17], [17], [12]]
        def wait(callback):
            self.assertIsNone(callback())
            self.assertIsNone(callback())
            win.x.XSetInputFocus.assert_not_called()
            return callback()
        win.wait.side_effect = wait
        with self.assertRaisesRegex(RuntimeError, "主窗没有取得"):
            app_windows.Application.return_from_dialog(win, 12)
        win.x.XSetInputFocus.assert_called_once_with(win.display, 12, 1, 0)

    def test_wait_for_sidebar_icon_and_label(self):
        self.assertFalse(chooser_sidebar(lambda x, y: y))
        self.assertFalse(chooser_sidebar(lambda x, y: x < 32))
        self.assertTrue(chooser_sidebar(lambda x, y: x < 32 or 46 < x < 84))

    def test_chooser_waits_for_file_rows_before_selecting(self):
        def frame(rows):
            def pixel(x, y):
                background = "selected" if 88 <= y < 115 else "ordinary"
                return "ink" if x < 170 and any(a <= y < a + 12 for a in rows) else background
            return pixel

        self.assertFalse(chooser_loaded(frame([])))
        self.assertFalse(chooser_loaded(frame([92, 122])))
        self.assertTrue(chooser_loaded(frame([92, 122, 152])))
        self.assertTrue(chooser_loaded(frame([94, 132, 170, 208])))

    def test_settings_first_and_second_rows_must_swap(self):
        for rows, selected in (((), (False, False)), ((46,), (True, False)),
                               ((134,), (False, True)), ((46, 134), (True, True))):
            self.assertEqual(settings_selection(lambda x, y: 2 if y in rows else 1), selected)

    def test_avoid_paper_border_without_ignoring_tinted_content(self):
        frame = Mock()
        colors = {(378, 339): 0xff0000, (818, 155): 0xf6f8fc}
        frame.at.side_effect = lambda x, y: colors.get((x, y), 0xffffff)
        self.assertEqual(paper_colors(frame), dict(paperLeft=0xffffff, paper=0xffffff, paperRight=0xf6f8fc))

    def test_offline_review_requires_same_complete_plan(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)
            cases = {f"pink/dark/2x/{style}": dict(errors=[])
                     for style in ("native", "standard", "soft", "enhanced")}
            data = dict(complete=True, high_contrast=True, apps=["vlc"], cases=cases, errors=["原偏差"])
            def verify(**change):
                (source / "results.json").write_text(json.dumps(data | change))
                return verify_archive(source, ["vlc"], ["pink"], ["dark"], [2], True)
            self.assertEqual(verify(), ["原偏差"])
            for change in (dict(complete=False), dict(high_contrast=False), dict(apps=[]), dict(cases={})):
                with self.assertRaises(ValueError):
                    verify(**change)
            cases["pink/dark/2x/standard"]["errors"].append("未加载")
            with self.assertRaises(ValueError):
                verify()

    def test_full_item_focus_is_required(self):
        bounds = [30, 160, 30, 96]
        sides = [[30, 32], [158, 160]]
        self.assertFalse(focus_errors(bounds, [sides, [[30, 32], [94, 96]]]))
        for vertical in ([], [[59, 61], [94, 96]], [[30, 31], [95, 96]]):
            with self.subTest(vertical=vertical):
                self.assertTrue(focus_errors(bounds, [sides, vertical]))

    def test_unmeasured_application_is_not_a_pass(self):
        ref = dict(errors=[], nautilus=dict(sidebar=0xebebed, browse=0xffffff,
                                          selected=0xe4e4e4, hover=0xf7f7f7, narrow=0xffffff))
        errors = check(dict(native=ref, standard=ref), ["qbittorrent"], "standard", "pink", False, False)
        self.assertTrue(any("qbittorrent" in error for error in errors))

    def test_recording_must_identify_executable_plugins(self):
        widgets = "qt/qt6/styles/libthemebridgeqt6.so"
        quick = "qt/qml/ThemeBridgeQt/Theme/libthemebridgeqttheme.so"
        verify_plugins("kdeconnect-app", [widgets, quick, KIRIGAMI_PLUGIN])
        for actual in ([], None, [widgets, quick], [widgets, KIRIGAMI_PLUGIN],
                       [widgets, quick, "other.so"], [widgets, quick, KIRIGAMI_PLUGIN, "other.so"]):
            with self.subTest(actual=actual), self.assertRaises(ValueError):
                verify_plugins("kdeconnect-app", actual)

    def test_missing_reference_frame_invalidates_saved_colors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "measurements.json").write_text(json.dumps({"nautilus": {"browse": 1}, "errors": []}))
            result = measurements(root, [], 1)
            self.assertNotIn("nautilus", result)
            self.assertTrue(result["errors"])

    def test_transfer_actions_require_both_changes(self):
        class Frame:
            def __init__(self, tab, row):
                self.tab = tab
                self.row = row

            def at(self, x, y):
                return int((y == 789 and x == self.tab) or (x == 138 and y in (140, self.row)))

        content, details, category = Frame(619, 730), Frame(212, 730), Frame(212, 800)
        self.assertEqual(transfer_actions(content, details, category), {"details": True, "category": True})
        self.assertFalse(transfer_actions(details, details, category)["details"])
        hovering = Frame(212, 730)
        hovering.at = lambda x, y: int(y == 789 and x in (212, 619))
        self.assertFalse(transfer_actions(content, hovering, category)["details"])
        self.assertFalse(transfer_actions(content, details, details)["category"])
        self.assertFalse(transfer_actions(content, details, Frame(212, 760))["category"])
