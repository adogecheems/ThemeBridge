# SPDX-License-Identifier: GPL-3.0-or-later
"""合成记录验证悬停采集及原图复核，不能替代普通应用实测。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import cairo

from tools.takeover.additional import hover
from tools.takeover.additional.plan import SIZES, folder
from tools.takeover.contract import digest, write


class Hover(unittest.TestCase):
    def setUp(self):
        storage = TemporaryDirectory()
        self.addCleanup(storage.cleanup)
        self.root = Path(storage.name)
        self.app = "xournalpp"
        self.row = dict(application=self.app, entry="file", phase="soft", pid=12, xid=78, action={})
        self.dest = self.root/folder(self.row)
        self.dest.mkdir()
        self.picture(self.dest/"main.png", 0)

    def picture(self, path, count):
        surface = cairo.ImageSurface(cairo.FORMAT_RGB24, *SIZES[self.app])
        paint = cairo.Context(surface)
        paint.set_source_rgb(1, 1, 1)
        paint.rectangle(3, 3, 12, 17)
        paint.fill()
        x, y = hover.TARGETS[self.app][0]
        for i in range(count):
            paint.rectangle(x-5+i%10, y+i//10, 1, 1)
        paint.fill()
        surface.write_to_png(str(path))

    def position(self, at, *, initial=False):
        return dict(atNs=at, pid=12, xid=78, child=78, mapped=2, mask=0, bounds=[0, 0, *SIZES[self.app]],
                    point=[1, 1] if initial else list(hover.TARGETS[self.app][0]))

    def collect(self, counts):
        win = SimpleNamespace(process=SimpleNamespace(pid=12), xid=78, move=Mock())
        values = iter(counts)
        win.capture = lambda path, size: self.picture(path, next(values))
        samples = [self.position(10, initial=True), self.position(30)]
        samples.extend(self.position(i*10+40) for i in range(2*len(counts)))
        with patch.object(hover, "cursor", side_effect=samples), patch.object(hover.time, "sleep"), \
                patch.object(hover.time, "monotonic_ns", return_value=20):
            result = hover.capture(win, self.dest, self.app)
        win.move.assert_called_once_with(*hover.TARGETS[self.app][0])
        self.row["action"]["hover"] = result
        return result

    def audit(self, trace=None):
        if trace is not None:
            self.row["action"]["hover"] = trace
            write(self.dest/"hover.json", trace)
        return hover.audit(self.root, self.row)

    def test_immediate_feedback_stops_at_first_sample(self):
        trace = self.collect([25, 29])
        self.assertEqual(self.audit()["firstChanged"], 25)
        self.assertEqual(len(trace["frames"]), 1)

    def test_single_motion_delayed_feedback_preserves_first_attempt(self):
        self.collect([0, 24, 25])
        self.assertEqual(self.audit(), dict(samples=3, firstChanged=0, elapsedNs=70))
        self.assertEqual(digest(self.dest/"hover-00.png"), digest(self.dest/"main.png"))
        self.assertEqual(digest(self.dest/"hover-02.png"), digest(self.dest/"active.png"))

    def test_no_visible_feedback_even_with_matching_pointer(self):
        self.collect([24]*hover.MAX_FRAMES)
        with self.assertRaisesRegex(ValueError, "没有可辨认"):
            self.audit()
        self.assertEqual(len(list(self.dest.glob("hover-*.png"))), hover.MAX_FRAMES)

    def test_moved_covered_wrong_pid_or_mouse_held(self):
        trace = self.collect([0, 31])
        for key, replacement in (("pid", 88), ("xid", 79), ("child", 7), ("point", [54, 47]),
                                 ("mask", 256), ("bounds", [1, 0, *SIZES[self.app]]), ("mapped", 1),
                                 ("atNs", True)):
            for position in ("before", "after"):
                with self.subTest(key=key, position=position):
                    bad = deepcopy(trace)
                    bad["frames"][0][position][key] = replacement
                    with self.assertRaises(ValueError):
                        self.audit(bad)

    def test_cannot_skip_first_visible_change(self):
        trace = self.collect([0, 26])
        first = self.dest/"hover-00.png"
        self.picture(first, 27)
        trace["frames"][0].update(sha256=digest(first), changedPixels=27)
        with self.assertRaisesRegex(ValueError, "跳过"):
            self.audit(trace)

    def test_wrong_counts_and_replaced_images(self):
        trace = self.collect([0, 26])
        bad = deepcopy(trace)
        bad["frames"][-1]["changedPixels"] = 25
        with self.assertRaisesRegex(ValueError, "数量"):
            self.audit(bad)
        self.picture(self.dest/"hover-00.png", 1)
        with self.assertRaisesRegex(ValueError, "摘要"):
            self.audit(trace)

    def test_stale_timestamp_or_expired_sample(self):
        trace = self.collect([0, 26])
        for when in (50, 0, 21 + hover.LIMIT_NS):
            bad = deepcopy(trace)
            bad["frames"][-1]["after"]["atNs"] = when
            with self.subTest(when=when), self.assertRaises(ValueError):
                self.audit(bad)

    def test_extra_and_missing_samples(self):
        trace = self.collect([27])
        extra = self.dest/"hover-01.png"
        self.picture(extra, 25)
        with self.assertRaisesRegex(ValueError, "未登记"):
            self.audit()
        extra.unlink()
        (self.dest/"hover-00.png").unlink()
        with self.assertRaisesRegex(ValueError, "缺失"):
            self.audit(trace)

    def test_action_missing_or_changed_independently(self):
        trace = self.collect([26])
        self.row["action"].clear()
        with self.assertRaises(ValueError):
            self.audit()
        self.row["action"]["hover"] = dict(trace, startNs=19)
        with self.assertRaises(ValueError):
            self.audit()

    def test_wrong_origin_before_motion(self):
        trace = self.collect([27])
        trace["initial"]["point"] = list(hover.TARGETS[self.app][0])
        with self.assertRaisesRegex(ValueError, "悬停前"):
            self.audit(trace)

    def test_active_image_must_be_the_last(self):
        self.collect([0, 26])
        self.picture(self.dest/"active.png", 25)
        with self.assertRaisesRegex(ValueError, "末张"):
            self.audit()

    def test_all_points_inside_original_controls(self):
        for app, ((x, y), (x0, y0, x1, y1)) in hover.TARGETS.items():
            self.assertTrue(x0 <= x < x1 and y0 <= y < y1, app)

    def test_incorrect_hit_must_not_be_retried(self):
        win = SimpleNamespace(process=SimpleNamespace(pid=12), xid=78, move=Mock(), capture=Mock())
        moved = self.position(30)
        moved["child"] = 0
        with patch.object(hover, "cursor", side_effect=(self.position(10, initial=True), moved)), \
                self.assertRaisesRegex(ValueError, "遮挡"):
            hover.capture(win, self.dest, self.app)
        win.move.assert_called_once()
        win.capture.assert_not_called()
        self.assertTrue((self.dest/"hover.json").exists())
