# SPDX-License-Identifier: GPL-3.0-or-later
"""人工构造的局部证据只用于测试图像和入口判据。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cairo

from tools.takeover.additional import mediawriter as app
from tools.takeover.additional.images import Region, measure
from tools.takeover.additional.plan import PLUGINS, command, plan, sources
from tools.takeover.additional.review import check_action, check_runtime
from tools.takeover.additional.routes import DEFAULT_APPS, DESKTOP
from tools.takeover.contract import digest


class ApplicationCopy(unittest.TestCase):
    def test_is_separate_from_default_group(self):
        self.assertEqual(len(plan("clean", DEFAULT_APPS, None)), 36)
        rows = plan("existing", [app.APP], ["menu", "terminal"])
        self.assertEqual(len(rows), 8)
        self.assertEqual([(r["phase"], r["entry"]) for r in rows],
                         [(p, e) for p in ("before", "soft", "enhanced", "restored") for e in ("menu", "terminal")])
        self.assertTrue(all(r["framework"] == "quick" and r["account"] == "existing" for r in rows))
        self.assertEqual(command(app.APP, "menu"), ["gtk-launch", DESKTOP[app.APP]])
        self.assertEqual(command(app.APP, "terminal"),
                         ["bash", "--noprofile", "--norc", "-c", 'exec "$@"', "bash", app.APP])
        with self.assertRaises(ValueError):
            plan("clean", ["checklist", app.APP], None)
        with self.assertRaises(ValueError):
            plan("clean", [app.APP], ["file"])
        with self.assertRaises(ValueError):
            sources(["checklist"], mediawriter_root=Path("/unused"))

    def test_mount_only_verified_files(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            files = {name: root / "usr" / part for name, part in app.FILES.items()}
            for key, path in files.items():
                path.parent.mkdir(parents=True)
                path.write_text(key)
            binary = files[app.APP]
            binary.chmod(0o700)
            with self.assertRaises(ValueError):
                app.programs(root)
            with patch.dict(app.HASHES, {k: digest(v) for k, v in files.items()}):
                self.assertEqual(app.programs(root), files)
                args = app.mounts_for(root)
                self.assertEqual(args.count("--ro-bind"), 2)
                self.assertNotIn("--bind", args)
                self.assertNotIn(root / "usr", args)
                self.assertEqual(args[-2:], ["--remount-ro", Path("/usr/local")])
                binary.chmod(0o600)
                with self.assertRaises(ValueError):
                    app.programs(root)
                binary.chmod(0o700)
                other = binary.rename(binary.with_name("saved"))
                binary.symlink_to(other)
                with self.assertRaises(ValueError):
                    app.programs(root)

    def test_actual_window_and_both_plugins(self):
        title = ['WM_CLASS(STRING) = "mediawriter", "MediaWriter"',
                 '_NET_WM_NAME(UTF8_STRING) = "Fedora Media Writer"']
        check_action(app.APP, "menu", dict(before=title, after=title))
        with self.assertRaises(ValueError):
            check_action(app.APP, "menu", dict(before=title, after=[title[0], "其他窗口"]))
        plugins = {k: dict(path="/repo/build/bundle/" + PLUGINS[k], identity=[1, 1, i], digest="a" * 64)
                   for i, k in enumerate(("qt6", "quick"), 3)}
        request = dict(root="/repo", sources={k: v["digest"] for k, v in plugins.items()})
        row = dict(application=app.APP, style="soft", framework="quick", css=[], env={},
                   libraries=["libQt6QuickControls2.so.6"], plugins=plugins)
        check_runtime(row, request, {})
        for bad in (dict(plugins={"qt6": plugins["qt6"]}), dict(plugins={"quick": plugins["quick"]}),
                    dict(libraries=["libQt6Widgets.so.6"]),
                    dict(libraries=row["libraries"]+["libKF6Kirigami.so.6"]),
                    dict(application="checklist")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check_runtime(row | bad, request, {})


class RadioButton(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def make(self, name, active=False, background=0xfaf7fa, button=0xe6e4e6, cover=False):
        image = cairo.ImageSurface(cairo.FORMAT_RGB24, 880, 560)
        ctx = cairo.Context(image)

        def box(x, y, w, h, color=0x222222):
            ctx.set_source_rgb(*((color >> n & 255) / 255 for n in (16, 8, 0)))
            ctx.rectangle(x, y, w, h)
            ctx.fill()

        box(0, 0, 880, 560, background)
        box(369, 61, 100, 100)
        box(372, 268, 120, 12)
        box(150, 312, 50, 8)
        box(149, 352, 18, 10)
        box(38, 498, 74, 22, button)
        box(775, 498, 65, 22, button)
        box(59, 508, 22, 7)
        box(795, 508, 25, 7)
        box(115, 350 if active else 310, 15, 15, 0xd56199)
        if cover:
            box(400, 404, 20, 20)
        out = self.folder / (name+".png")
        image.write_to_png(str(out))
        return out

    def test_window_and_buttons_must_match(self):
        for window, button, expected in ((0xfaf7fa, 0xe6e4e6, "soft"), (0xf8f1f6, 0xe5dee3, "enhanced"),
                                         (0xfaf7fa, 0xe5dee3, None)):
            path = self.make("first", background=window, button=button)
            self.assertEqual(measure(path, app.APP, "terminal", app.BOUNDS)["style"], expected)
        with self.assertRaises(ValueError):
            measure(path, app.APP, "file", app.BOUNDS)

    def test_only_real_selection_change_passes(self):
        path = self.make("first")
        first = Region(path, app.BOUNDS)
        point = app.option_point(path)
        last = Region(self.make("active", True), app.BOUNDS)
        covered = Region(self.make("covered", True, cover=True), app.BOUNDS)
        self.assertEqual(app.selection(first, last, point, "soft"), 450)
        for old, new, hit in ((first, first, point), (last, first, point), (first, covered, point),
                              (first, last, [160, 502])):
            with self.assertRaises(ValueError):
                app.selection(old, new, hit, "soft")

    def test_empty_source_page_is_not_ready(self):
        path = self.folder / "empty.png"
        cairo.ImageSurface(cairo.FORMAT_RGB24, 880, 560).write_to_png(str(path))
        for action in (app.option_point, lambda p: measure(p, app.APP, "menu", app.BOUNDS)):
            with self.assertRaises(ValueError):
                action(path)
