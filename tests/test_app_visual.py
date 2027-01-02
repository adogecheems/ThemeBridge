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
    def test_snapshot_always_releases_private_server(self):
        for ok in (True, False):
            win = Mock()
            win.x.XQueryTree.return_value = ok
            if ok:
                self.assertEqual(app_windows.Application.windows(win), {})
            else:
                with self.assertRaisesRegex(RuntimeError, "枚举"):
                    app_windows.Application.windows(win)
            self.assertEqual([call[0] for call in win.x.method_calls],
                             ["XGrabServer", "XQueryTree", "XUngrabServer", "XSync"])

    def test_editor_waits_through_window_remap(self):
        win = Mock(scale=2)
        win.windows.side_effect = [{xid: (300*xid, 560) for xid in ids}
                                   for ids in ([], [3], [3], [4], [], [3, 4], [3, 4])]

        def wait(callback):
            for _ in range(6):
                self.assertIsNone(callback())
            return callback()

        win.wait.side_effect = wait
        with tempfile.TemporaryDirectory() as folder:
            win.dest = Path(folder)
            self.assertEqual(app_windows.editor_window(win), 4)
            trace = json.loads((win.dest / "windows.json").read_text())
            self.assertEqual(trace[0], [])
            self.assertEqual(trace[-1], [[3, 900, 560], [4, 1200, 560]])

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

    def test_transfer_tabs_follow_label_groups_and_require_all_five(self):
        for offset in (0, 65):
            spans = [range(x + offset, x + offset + 50) for x in (146, 225, 328, 410, 516)]

            def at(x, y):
                return y == 789 and any(x in span for span in spans)

            self.assertEqual(app_windows.transfer_targets(at), (170 + offset, 540 + offset))
            spans.pop()
            with self.assertRaisesRegex(ValueError, "页签边界"):
                app_windows.transfer_targets(at)

    def test_transfer_sidebar_must_have_matching_selections(self):
        for edge in (15, 28):
            self.assertEqual(app_windows.transfer_side(lambda x, y: x in range(edge, edge + 14)
                                                       and y in (140, 730)), edge + 9)
        with self.assertRaisesRegex(ValueError, "共同选区"):
            app_windows.transfer_side(lambda x, y: y == 140)

    def test_transfer_actions_require_both_changes(self):
        class Frame:
            def __init__(self, tab, row):
                self.tab = tab
                self.row = row

            def at(self, x, y):
                return int((y == 800 and x == self.tab) or (x == 25 and y in (140, self.row))
                           or (x == 400 and y == 315))

        content, details, category = Frame(540, 730), Frame(170, 730), Frame(170, 800)

        def actions(first, second, third):
            return transfer_actions(first, second, third, (170, 540), 25)

        self.assertEqual(actions(content, details, category), {"details": True, "category": True})
        self.assertFalse(actions(details, details, category)["details"])
        hovering = Frame(170, 730)
        hovering.at = lambda x, y: int((y == 800 and x in (170, 540)) or (x == 400 and y == 315))
        self.assertFalse(actions(content, hovering, category)["details"])
        self.assertFalse(actions(content, details, details)["category"])
        self.assertFalse(actions(content, details, Frame(170, 760))["category"])


class TransferHoverTests(unittest.TestCase):
    def collect_rows(self, scale, fourth, rows, *, displaced=False, diagnostic_error=False,
                     ink=(), scrolled=False, initial=(8, 1, 8, 1)):
        with tempfile.TemporaryDirectory() as folder:
            win = Mock(scale=scale, xid=71, dest=Path(folder))
            image = Mock()
            image.get_stride.return_value = 1240 * scale * 4
            data = bytearray(260 * scale * image.get_stride())
            ys = (170, 199, 225, 251)
            for y, color in zip(ys, initial):
                for x in range(500, 800):
                    data[(y * image.get_stride() + x * 4) * scale] = 99 if x in ink else color
            image.get_data.return_value = data
            self.events = []

            def pointer(_win):
                x, y = win.move.call_args.args
                return [win.xid, x * scale + int(displaced), y * scale]

            def shot(name, *, ready=None):
                self.events.append(name)
                if ready is None:
                    if diagnostic_error:
                        raise RuntimeError("诊断帧丢失")
                    return
                for colors in fourth if name == "fourth" else rows:
                    def at(x, y):
                        if x in ink or (scrolled and name == "rows" and x == 180):
                            return bytes([100, 0, 0])
                        return bytes([colors[ys.index(y)], 0, 0])
                    if ready(at):
                        return
                raise RuntimeError(name + " 超时")

            win.shot.side_effect = shot
            with patch.object(app_windows, "transfer_pointer", pointer):
                try:
                    app_windows.transfer_rows(win, image)
                finally:
                    self.trace = json.loads((win.dest / "hover.json").read_text())

    def test_wait_for_actual_fourth_and_third_hover_without_theme_color(self):
        for scale, hover in ((1, 5), (2, 173)):
            with self.subTest(scale=scale, hover=hover):
                self.collect_rows(scale, [(8, 1, 8, 1), (14, 14, 8, 1), (14, 14, 8, hover)],
                                  [(14, 14, 8, hover), (14, 14, hover, 1)])
                self.assertEqual(self.events, ["fourth", "rows"])
                self.assertEqual(self.trace["fourth"]["frames"], 3)
                self.assertEqual(self.trace["rows"]["frames"], 2)
                self.assertEqual(self.trace["rows"]["actual"], [71, 470 * scale, 216 * scale])
                self.assertTrue(self.trace["rows"]["complete"])

    def test_transfer_row_text_changes_and_ambiguous_background(self):
        for scale in (1, 2):
            self.collect_rows(scale, [(14, 14, 8, 5)], [(14, 14, 5, 1)], ink=range(551, 700))
            self.assertEqual(self.trace["xs"], [500, 800])
            self.assertEqual(self.trace["initialCounts"], [151] * 4)
            self.assertEqual(self.trace["rows"]["counts"], [151] * 4)
            self.assertEqual(self.trace["rows"]["colors"], ["00000e", "00000e", "000005", "000001"])
        with self.assertRaisesRegex(RuntimeError, "初始任务行"):
            self.collect_rows(1, [], [], ink=range(550, 700))
        with self.assertRaisesRegex(RuntimeError, "初始任务行"):
            self.collect_rows(1, [], [], initial=(8, 1, 8, 2))

    def test_scroll_between_hovers_loses_selection(self):
        with self.assertRaisesRegex(RuntimeError, "rows 超时"):
            self.collect_rows(1, [(14, 14, 8, 5)], [(14, 14, 5, 1)], scrolled=True)
        self.assertFalse(self.trace["rows"]["sameSelection"])

    def test_transfer_waits_for_all_stopped_tasks_before_selecting(self):
        def frame(total=9, updating=None):
            def at(x, y):
                row = (y - 144) // 28
                return int(row < total and (x in (173, 461) or (row == updating and x == 505)))
            return at

        self.assertFalse(app_windows.transfer_loaded(frame(total=8)))
        self.assertFalse(app_windows.transfer_loaded(frame(updating=1)))
        self.assertTrue(app_windows.transfer_loaded(frame()))

    def test_hover_must_differ_from_both_row_backgrounds(self):
        with self.assertRaisesRegex(RuntimeError, "fourth 超时"):
            self.collect_rows(1, [(14, 14, 8, 8)], [(14, 14, 8, 1)])
        self.assertFalse(self.trace["fourth"]["complete"])
        self.assertNotIn("rows", self.trace)

    def test_missing_hover_wrong_row_or_lost_selection_is_not_ready(self):
        for colors in [(14, 14, 8, 1), (14, 14, 5, 5), (14, 1, 5, 1), (14, 14, 14, 1)]:
            with self.subTest(colors=colors), self.assertRaisesRegex(RuntimeError, "rows 超时"):
                self.collect_rows(1, [(14, 14, 8, 5)], [colors])
            self.assertEqual(self.events, ["fourth", "rows", "rows-failed"])
            self.assertFalse(self.trace["rows"]["complete"])

    def test_fourth_requires_change_and_pointer_even_if_colors_match(self):
        for displaced, color in ((True, 5), (False, 1), (False, 14)):
            with self.subTest(color=color), self.assertRaisesRegex(RuntimeError, "fourth 超时"):
                self.collect_rows(2, [(14, 14, 8, color)], [], displaced=displaced, diagnostic_error=True)
            self.assertEqual(self.events, ["fourth", "fourth-failed"])
            self.assertIn("诊断帧丢失", self.trace["fourth"]["diagnosticError"])
            self.assertNotIn("rows", self.trace)
