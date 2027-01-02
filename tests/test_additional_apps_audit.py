# SPDX-License-Identifier: GPL-3.0-or-later
"""人工输入和反例只核对判据，不能替代普通入口的原图。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cairo

from tools.takeover.additional.review import check_action, check_runtime, frames
from tools.takeover.additional.images import PALETTE, measure
from tools.takeover.additional.plan import PLUGINS, command, plan
from tools.takeover.additional.routes import CASES, DEFAULT_APPS
from tools.takeover.contract import digest


class AdditionalPlan(unittest.TestCase):
    def test_every_app_and_every_phase(self):
        for profile in ("clean", "existing"):
            rows = plan(profile, list(DEFAULT_APPS), None)
            self.assertEqual(len(rows), 36)
            for phase in ("before", "soft", "enhanced", "restored"):
                self.assertEqual([(r["application"], r["entry"]) for r in rows if r["phase"] == phase],
                                 [item for item in CASES if item[0] in DEFAULT_APPS])

    def test_reject_invalid_input(self):
        for args in (("override", ["vlc"], None), ("clean", ["vlc", "vlc"], None),
                     ("clean", ["checklist"], ["menu"]), ("existing", ["vlc"], ["run"]),
                     ("clean", ["xournalpp"], ["file", "file"]), ("clean", ["vlc"], [])):
            with self.subTest(args=args), self.assertRaises(ValueError):
                plan(*args)

    def test_no_diagnostic_or_per_application_override(self):
        for app, entry in CASES:
            cmd = command(app, entry)
            self.assertEqual(cmd[0], {"menu": "gtk-launch", "terminal": "bash", "file": "gio"}[entry])
            self.assertNotIn("run", cmd)
            self.assertNotIn("preview", cmd)
            self.assertFalse(any("=" in arg for arg in cmd))
        self.assertEqual(command("checklist", "terminal", "/archive")[-2:],
                         ["qml6", "/archive/tools/takeover/additional/Checklist.qml"])


class AdditionalActions(unittest.TestCase):
    def setUp(self):
        text = ['WM_CLASS(STRING) = "qml6", "Qml Runtime"', '_NET_WM_NAME(UTF8_STRING) = "每日清单"']
        tasks = [dict(name="abc", done=False)]
        self.action = dict(before=text, after=text, tasks=tasks, checked=[dict(name="abc", done=True)], reset=tasks)

    def test_independent_saved_data_and_window(self):
        check_action("checklist", "terminal", self.action)
        for name in ("tasks", "checked", "reset", "before", "after"):
            bad = deepcopy(self.action)
            bad[name] = []
            with self.subTest(name=name), self.assertRaises(ValueError):
                check_action("checklist", "terminal", bad)

    def test_duration_edit_and_readback(self):
        text = ['WM_CLASS(STRING) = "qmleasing-qt5", "qmleasing-qt5"',
                '_NET_WM_NAME(UTF8_STRING) = "QML Easing Curve Editor"']
        good = dict(before=text, after=text, duration="730")
        check_action("qmleasing-qt5", "terminal", good)
        with self.assertRaises(ValueError):
            check_action("qmleasing-qt5", "terminal", dict(good, duration="500"))

    def test_file_requires_open_document(self):
        title = ['WM_CLASS(STRING) = "vlc", "vlc"', '_NET_WM_NAME(UTF8_STRING) = "VLC media player"']
        action = dict(before=title, after=title)
        check_action("vlc", "terminal", action)
        with self.assertRaises(ValueError):
            check_action("vlc", "file", action)

    def test_require_real_widgets_and_actual_plugin(self):
        plugin = dict(path="/repo/build/bundle/" + PLUGINS["qt5"], identity=[8, 2, 36], digest="b" * 64)
        good = dict(framework="qt5", style="soft", env={}, css=[], libraries=["libQt5Widgets.so.5.15.19"],
                    plugins={"qt5": plugin})
        request = dict(root="/repo", sources={"qt5": plugin["digest"]})
        check_runtime(good, request, {})
        for bad in (dict(libraries=["libQt5Quick.so.5"]), dict(plugins={}),
                    dict(plugins={"qt5": dict(plugin, path="/other/plugin.so")}),
                    dict(plugins={"qt5": dict(plugin, digest="c" * 64)}), dict(env={"GTK_THEME": "other"})):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check_runtime(good | bad, request, {})

    def test_gtk4_and_quick_are_distinct(self):
        for framework, libs in (("gtk4", ["libgtk-4.so.1", "libadwaita-1.so.0"]),
                                ("quick", ["libQt6QuickControls2.so.6", "libKF6Kirigami.so.6"]),
                                ("quick", ["libQt6Quick.so.6"])):
            with self.subTest(framework=framework), self.assertRaises(ValueError):
                check_runtime(dict(framework=framework, style=None, libraries=libs, css=[], env={}, plugins={}), {}, {})

    def test_plain_gtk4_needs_the_current_native_module_as_well_as_css(self):
        from tools.takeover.applications import expected_css
        info = dict(path="/repo/build/bundle/" + PLUGINS["gtk4"], digest="a" * 64, identity=[2, 1, 87])
        row = dict(framework="gtk4", style="soft", libraries=["libgtk-4.so.1"], env={},
                   css=expected_css("soft"), plugins={"gtk4": info})
        request = dict(root="/repo", sources={"gtk4": info["digest"]})
        check_runtime(row, request, {})
        for bad in ({}, {"gtk4": dict(info, path="/previous/module.so")}, {"gtk4": dict(info, digest="b" * 64)}):
            with self.assertRaises(ValueError):
                check_runtime(row | dict(plugins=bad), request, {})


class AdditionalImages(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.location = self.root / "soft-checklist-terminal"
        self.location.mkdir()
        self.image = self.location / "main.png"
        self.active = self.location / "active.png"
        self.bounds = [0, 0, 560, 440]

    def sample(self, style="soft", cover=False):
        screen = cairo.ImageSurface(cairo.FORMAT_RGB24, 560, 440)
        painter = cairo.Context(screen)

        def draw(color, x, y, width, height):
            painter.set_source_rgb(*(float(color >> n & 255) / 255 for n in (16, 8, 0)))
            painter.rectangle(x, y, width, height)
            painter.fill()

        palette = PALETTE[style]
        draw(palette["window"], *self.bounds)
        draw(palette["field"], 15, 49, 432, 28)
        for x, y in ((18, 19), (29, 54), (498, 55), (60, 102), (490, 105)):
            draw(0x333333, x, y, 28, 13)
        if cover:
            draw(0x888888, 0, 0, 230, 84)
        screen.write_to_png(str(self.image))
        draw(0x485896, 20, 102, 18, 18)
        screen.write_to_png(str(self.active))

    def test_style_detected_from_raw_image(self):
        for style in PALETTE:
            self.sample(style)
            self.assertEqual(measure(self.image, "checklist", "terminal", self.bounds)["style"], style)

    def test_wrong_target_clipped_and_covered(self):
        self.sample()
        for app, box in (("xournalpp", self.bounds), ("rygel-preferences", self.bounds),
                         ("vlc", self.bounds), ("qmleasing-qt5", self.bounds),
                         ("checklist", [-2, 0, 560, 440]), ("checklist", [0, 0, 561, 440])):
            with self.subTest(app=app, box=box), self.assertRaises(ValueError):
                measure(self.image, app, "terminal", box)
        self.sample(cover=True)
        with self.assertRaises(ValueError):
            measure(self.image, "checklist", "terminal", self.bounds)

    def test_reject_duplicate_frame_even_when_rehashed(self):
        self.sample()
        row = dict(application="checklist", entry="terminal", phase="soft",
                   image="soft-checklist-terminal/main.png",
                   hashes=dict(main=digest(self.image), active=digest(self.active)))
        self.assertEqual(frames(self.root, row)["style"], "soft")
        self.active.write_bytes(self.image.read_bytes())
        with self.assertRaises(ValueError):
            frames(self.root, row)
        row["hashes"]["active"] = digest(self.active)
        with self.assertRaises(ValueError):
            frames(self.root, row)

    def test_wait_for_content_preserves_first_failure_and_accepts_wrong_variant_as_observed(self):
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import Mock, patch
        from tools.takeover.additional.worker import capture_main

        row = dict(application="checklist", entry="terminal", style="soft")
        self.sample("enhanced", cover=True)
        partial = self.image.read_bytes()
        self.sample("enhanced")
        captures = iter([partial, self.image.read_bytes()])
        win = Mock()
        win.capture.side_effect = lambda path, size: path.write_bytes(next(captures))
        with patch("tools.takeover.additional.worker.time.sleep"), redirect_stdout(StringIO()):
            capture_main(win, self.location, row, (560, 440))
        self.assertEqual((self.location / "loading-01.png").read_bytes(), partial)
        self.assertEqual(measure(self.image, "checklist", "terminal", self.bounds)["style"], "enhanced")
        self.assertEqual(win.capture.call_count, 2)

    def test_timeout_keeps_unreadable_frame(self):
        from unittest.mock import Mock, patch
        from tools.takeover.additional.worker import capture_main

        self.sample(cover=True)
        row = dict(application="checklist", entry="terminal", style=None)
        with patch("tools.takeover.additional.worker.time.monotonic", side_effect=(10, 19)):
            with self.assertRaises(ValueError):
                capture_main(Mock(), self.location, row, (560, 440))
        self.assertTrue(self.image.exists())


class AdditionalConfiguration(unittest.TestCase):
    def setUp(self):
        from tools.takeover.contract import HOME
        self.prior = {"QT_PLUGIN_PATH": f"{HOME}/other tools:{HOME}/plugins", "QML_IMPORT_PATH": f"{HOME}/modules",
                      "QT_STYLE_OVERRIDE": "Fusion", "QT_QUICK_CONTROLS_STYLE": "Basic"}
        self.original = "config/environment.d/80-existing.conf"
        files = {self.original: "1" * 64, "config/gtk-4.0/gtk.css": "2" * 64}
        before = dict(gtk="'Adwaita'", entries=[], files=files, generated=self.prior)
        self.report = dict(request=dict(profile="existing", root="/repo"), completed=True, restore="已恢复",
                           before=before, after=deepcopy(before), steps=[])
        for style, name in (("soft", "ThemeBridge-soft-pink"), ("enhanced", "ThemeBridge-pink")):
            first = style == "soft"
            issues = [dict(source="existing", action="confirm", framework="qt5", keys=["QT_STYLE_OVERRIDE"]),
                      dict(source="existing", action="confirm", framework="quick",
                           keys=["QT_QUICK_CONTROLS_STYLE"])] if first else []
            review = dict(style=style, operation="apply", target=name, login_changed=first, issues=issues,
                          needs_confirmation=first, activation="unavailable")
            output = dict(review, status="configured", next_step="请完整注销",
                          configured_frameworks=["gtk3", "gtk4", "qt5", "qt6", "quick", "libadwaita", "kirigami"])
            env = dict(GTK3_MODULES="/repo/build/bundle/gtk3/libthemebridge-gtk3.so",
                       GIO_EXTRA_MODULES="/repo/build/bundle/gtk4/modules",
                       QT_PLUGIN_PATH="/repo/build/bundle/qt/qt6:/repo/build/bundle/qt/qt5:" + self.prior["QT_PLUGIN_PATH"],
                       QML_IMPORT_PATH="/repo/build/bundle/qt/qml:" + self.prior["QML_IMPORT_PATH"],
                       QT_STYLE_OVERRIDE="ThemeBridgeQt", QT_QUICK_CONTROLS_STYLE="ThemeBridgeQt")
            managed = {"config/autostart/themebridge-sync.desktop": "3" * 64,
                       "data/themebridge/.themebridge-integration.json": "4" * 64}
            config = dict(gtk=repr(name), entries=[name], generated=env, files=files | managed)
            self.report["steps"].append(dict(style=style, config=config, review=review, output=output))

    def test_original_paths_and_config_survive_every_phase(self):
        from tools.takeover.additional.review import check_config
        self.assertEqual(check_config(self.report)["restored"], self.prior)
        for index in (0, 1):
            for key in ("QT_PLUGIN_PATH", "QML_IMPORT_PATH", "file"):
                sample = deepcopy(self.report)
                config = sample["steps"][index]["config"]
                if key == "file":
                    config["files"][self.original] = "f" * 64
                else:
                    config["generated"][key] = config["generated"][key].removesuffix(":" + self.prior[key])
                with self.subTest(index=index, key=key), self.assertRaises(ValueError):
                    check_config(sample)

    def test_early_records_do_not_satisfy_joint_acceptance(self):
        from tools.takeover.additional.review import check_config
        check_config(self.report, require_activation=True)
        changed = deepcopy(self.report)
        changed["steps"][0]["output"]["activation"] = "refresh"
        with self.assertRaises(ValueError):
            check_config(changed)
        for kind in ("review", "output"):
            self.report["steps"][0][kind].pop("activation")
        check_config(self.report)
        with self.assertRaises(ValueError):
            check_config(self.report, require_activation=True)
