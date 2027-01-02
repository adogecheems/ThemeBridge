# SPDX-License-Identifier: GPL-3.0-or-later
"""检查应用自存的主窗几何和跨入口连续性。"""
from pathlib import Path
import tempfile
import unittest

from tools.desktop_session.app_geometry import SOURCE, decode_geometry, decode_layout, read_layout, review_geometry

# 临时账号用 Xvfb 运行 qBittorrent，Ctrl+Q 正常退出后读到的 Qt 保存字段。
VALUE = (r"@ByteArray(\x1\xd9\xd0\xcb\0\x3\0\0\0\0\0\xb7\0\0\0\xe6\0\0\x4H\0\0\x3\x18"
         r"\0\0\0\xb7\0\0\0\xe6\0\0\x4H\0\0\x3\x18\0\0\0\0\0\0\0\0\x5\0"
         r"\0\0\0\xb7\0\0\0\xe6\0\0\x4H\0\0\x3\x18)")


LAYOUT = dict(geometry=VALUE, sidebar=None, splitter='"139,328"')


def sample(offset=0, **changes):
    fields = dict(SOURCE, prior=None, saved=LAYOUT, priorAt=offset + 10, savedAt=offset + 300)
    fields.update(changes)
    return dict(geometry=fields, start=offset + 20, exited=offset + 280)


class AppGeometry(unittest.TestCase):
    def test_read_only_main_geometry(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp).resolve()
            file = home / SOURCE["path"]
            file.parent.mkdir(parents=True)
            file.write_text("[Preferences]\ngeometry=other\n")
            self.assertIsNone(read_layout(home))
            file.write_text(f"[MainWindow]\ngeometry={VALUE}\n[Dialogs]\ngeometry=other\n")
            original = file.read_bytes()
            self.assertEqual(read_layout(home), dict(geometry=VALUE, sidebar=None, splitter=None))
            self.assertEqual(file.read_bytes(), original)
            file.rename(home / "other")
            file.symlink_to(home / "other")
            with self.assertRaises(ValueError):
                read_layout(home)

    def test_separate_sidebar_and_vertical_splitter_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp).resolve()
            file = home / SOURCE["path"]
            file.parent.mkdir(parents=True)
            file.write_text(f'[MainWindow]\ngeometry={VALUE}\n[TorrentProperties]\nSplitterSizes="139,328"\n')
            self.assertEqual(read_layout(home), LAYOUT)
            self.assertIsNone(decode_layout(LAYOUT)["sidebarWidth"])
            file.write_text(file.read_text() + "[GUI]\nMainWindow\\FiltersSidebarWidth=192\n")
            parsed = decode_layout(read_layout(home))
            self.assertEqual(parsed["sidebarWidth"], 192)
            self.assertEqual(parsed["splitterSizes"], [139, 328])
            for corrupt in (dict(sidebar="192.1"), dict(splitter="3"), dict(splitter="139,328,1")):
                with self.assertRaises(ValueError):
                    decode_layout(dict(LAYOUT, **corrupt))
            with self.assertRaises(ValueError):
                review_geometry(sample(400, prior=read_layout(home)), "fresh", {"fresh": (LAYOUT, 300)})

    def test_inclusive_rectangle_and_quoted_qt_value(self):
        for value in (VALUE, f'"{VALUE}"'):
            decoded = decode_geometry(value)
            self.assertEqual(decoded["screenWidth"], 1280)
            for key in ("frame", "normal", "client"):
                self.assertEqual(decoded[key], [183, 230, 914, 563])
        self.assertEqual(decode_geometry(VALUE.replace("H", ","))["client"], [183, 230, 886, 563])

    def test_invalid_data_and_nonstandard_screen_are_rejected(self):
        for raw in (None, "123", VALUE[:-2], VALUE + " ", VALUE.replace(r"\xd9", r"\x00"),
                    VALUE.replace(r"\xb7", r"\x"), VALUE.replace(r"\x5", r"\x4"),
                    VALUE.replace(r"\x3", r"\q"), VALUE.replace(r"\x4H", r"\x00\0")):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                decode_geometry(raw)

    def test_matching_across_entries_and_independent_accounts(self):
        history = {}
        first = review_geometry(sample(), "fresh", history)
        self.assertIsNone(first["prior"])
        other = dict(LAYOUT, geometry=VALUE.replace("H", "I"))
        with self.assertRaises(ValueError):
            review_geometry(sample(prior=LAYOUT, saved=other), "fresh", history)
        second = review_geometry(sample(400, prior=LAYOUT, saved=other), "fresh", history)
        self.assertEqual(first["saved"], second["prior"])
        self.assertEqual(second["saved"]["frame"][2], 915)
        with self.assertRaises(ValueError):
            review_geometry(sample(800, prior=LAYOUT), "fresh", history)
        with self.assertRaises(ValueError):
            review_geometry(sample(prior=other), "existing", history)
        self.assertIsNone(review_geometry(sample(), "existing", history)["prior"])

    def test_wrong_source_or_measurement_while_still_running(self):
        for change in (dict(path=".config/other"), dict(section="Preferences"), dict(key="size"),
                       dict(priorAt=100), dict(savedAt=279), dict(saved=None)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                review_geometry(sample(**change), "fresh", {})
