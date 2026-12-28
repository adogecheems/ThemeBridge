# SPDX-License-Identifier: GPL-3.0-or-later
"""验证迁移计时隔离、证据和场景范围。截图命令只核对参数。"""
from argparse import Namespace
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import migration_baseline as baseline


class MigrationBaselineTests(unittest.TestCase):
    def setUp(self):
        baseline.BUILD.mkdir(exist_ok=True)
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=baseline.BUILD)))
        self.output = self.work / "run"

    def test_bundle_digest_keeps_only_fixed_internal_links(self):
        bundle = self.work / "bundle"
        shared = bundle / "gtk-shared"
        shared.mkdir(parents=True)
        link = bundle / "themes/ThemeBridge-blue/shared"
        link.parent.mkdir(parents=True)
        before = baseline.tree_digest(bundle)
        link.symlink_to("../../gtk-shared")
        linked = baseline.tree_digest(bundle)
        self.assertNotEqual(before, linked)
        (shared / "base.css").write_text("/* 样式 */")
        self.assertNotEqual(linked, baseline.tree_digest(bundle))
        with self.assertRaisesRegex(ValueError, "符号链接"):
            baseline.tree_digest(bundle, [link])
        link.unlink()
        link.symlink_to(shared)
        with self.assertRaisesRegex(ValueError, "符号链接"):
            baseline.tree_digest(bundle)

    def test_output_must_be_new_and_inside_build(self):
        baseline.new_output(self.output)
        old = self.output / "report.json"
        old.write_text("保留")
        alias = self.work / "alias"
        alias.symlink_to(self.output)
        for path in (baseline.ROOT, baseline.BUILD, baseline.BUNDLE, baseline.BUNDLE / "test",
                     alias / "new", self.work / ".." / "new"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                baseline.new_output(path)
        with self.assertRaises(FileExistsError):
            baseline.new_output(self.output)
        self.assertEqual(old.read_text(), "保留")

    def test_failed_child_inherits_no_desktop_and_leaves_no_home(self):
        with patch.dict(os.environ, GTK_THEME="host", DISPLAY=":9", WAYLAND_DISPLAY="wayland",
                        XDG_CONFIG_HOME="/host", DBUS_SESSION_BUS_ADDRESS="host", QT_PLUGIN_PATH="/host"), \
                patch.object(subprocess, "check_output", side_effect=OSError) as run:
            with self.assertRaises(OSError):
                baseline.sample(None, "standard", "blue", "light")
        env = run.call_args.kwargs["env"]
        home = Path(env["HOME"])
        self.assertEqual(home.parent, baseline.BUILD)
        self.assertFalse(home.exists())
        self.assertEqual(env["GSETTINGS_BACKEND"], "keyfile")
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"], "disabled:")
        self.assertEqual(env["XDG_RUNTIME_DIR"], str(home))
        for key in ("CONFIG", "DATA", "CACHE", "STATE"):
            self.assertEqual(env[f"XDG_{key}_HOME"], str(home / key.lower()))
        self.assertFalse({"GTK_THEME", "DISPLAY", "WAYLAND_DISPLAY", "QT_PLUGIN_PATH"} & env.keys())

    def test_refuse_unisolated_worker(self):
        with tempfile.TemporaryDirectory(dir=baseline.BUILD, prefix=".tb54-") as tmp:
            env = baseline.isolated_env(Path(tmp))
            env["XDG_DATA_HOME"] = str(self.work)
            with patch.dict(os.environ, env, clear=True), self.assertRaisesRegex(RuntimeError, "独立临时环境"):
                baseline.measure(None, "standard", "teal", "light")

    def test_identical_frames_still_write_empty_heatmaps_at_both_scales(self):
        import cairo
        from tools.visual.compare import difference
        for scale in (1, 2):
            image = cairo.ImageSurface(cairo.FORMAT_RGB24, 256 * scale, 72 * scale)
            image.get_data().cast("I")[12] = 0x123456
            image.mark_dirty()
            path = self.work / f"{scale}.png"
            pixels = 256 * 72 * scale ** 2
            self.assertEqual(difference(image, image, path, 0), {"changed": 0, "maxDelta": 0, "pixels": pixels})
            heatmap = cairo.ImageSurface.create_from_png(str(path))
            self.assertEqual((heatmap.get_width(), heatmap.get_height()), (256 * scale, 72 * scale))
            self.assertFalse(any(pixel & 0xffffff for pixel in heatmap.get_data().cast("I")))

    def test_medians_are_separate_and_preserve_order(self):
        rows = [dict(prepare_theme=n, apply=10 - n, restore=0.5) for n in (4, 1, 9, 2)]
        runs = [dict(gtkTheme="theme", ms=row) for row in rows]
        with patch.object(baseline, "sample", side_effect=runs):
            result = baseline.timings(None, "standard", "blue", "dark", 4)
        self.assertEqual(result["samplesMs"], rows)
        self.assertEqual(result["medianMs"], dict(prepare_theme=3, apply=7, restore=0.5))

    def test_dirty_source_fingerprint_includes_untracked_files(self):
        path = self.work / "new.py"
        path.write_text("1")
        with patch.object(baseline, "ROOT", self.work), patch.object(
                subprocess, "check_output", side_effect=[b"new.py\0", b"commit", b"?? new.py"] * 2):
            before = baseline.source_state()
            path.write_text("2")
            after = baseline.source_state()
        self.assertTrue(before["dirty"] and after["dirty"])
        self.assertNotEqual(before["sourceSha256"], after["sourceSha256"])

    def fake_capture(self):
        bundle = self.work / "fake"
        bundle.mkdir()
        (bundle / "tokens.json").write_text("样例")
        self.enterContext(patch.object(baseline, "BUNDLE", bundle))
        self.enterContext(patch.object(baseline, "environment", return_value={}))
        self.enterContext(patch.object(baseline, "sample", return_value=dict(gtkTheme="theme", ms={"apply": 1})))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.run_command = self.enterContext(patch.object(subprocess, "run"))
        self.state = dict(commit="test", dirty=True, sourceSha256="before")
        self.revision = self.enterContext(patch.object(baseline, "source_state", return_value=self.state))
        return Namespace(output=self.output, repeat=1, matrix=False, skip_visual=False, accent="teal", baseline=None)

    def test_matrix_saves_bundle_and_separates_timing_and_visual_cases(self):
        args = self.fake_capture()
        args.matrix = True
        args.baseline = self.work / "previous"
        args.baseline.mkdir()
        (args.baseline / "report.json").write_text(json.dumps({"status": "ok", "visual": {"command": []}}))

        def run(command, **kwargs):
            if command[0] == "tools/check-visual.sh":
                folder = self.output / "visual"
                folder.mkdir()
                (folder / "results.json").write_text(json.dumps(self.state))

        self.run_command.side_effect = run
        baseline.capture(args)
        report = json.loads((self.output / "report.json").read_text())
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["bundleSha256"], baseline.tree_digest(self.output / "bundle"))
        original = json.loads((self.output / "themes/adwaita.tbtheme").read_text())
        copy = json.loads((self.output / "themes/copy.tbtheme").read_text())
        self.assertEqual(copy, original | {"id": "copy", "name": "Adwaita 副本"})
        styles = {"standard", "soft", "enhanced", "user-copy-standard", "user-copy-soft",
                  "user-copy-enhanced", "user-harbor-daybreak", "user-harbor-swell", "user-paper-reading"}
        self.assertCountEqual([(row["style"], row["scheme"]) for row in report["timings"]],
                              [(style, mode) for style in styles for mode in ("light", "dark")])
        self.assertEqual(report["visual"]["command"], [
            "tools/check-visual.sh", "--output", str(self.output / "visual"), "--accent", "teal",
            "--case", "copies", "contrast", "examples", "examples-contrast", "fallback",
            "--scheme", "light", "dark", "--scale", "1", "2", "--apply", "--tolerance", "0",
            "--baseline", str(args.baseline / "visual")])

    def test_matrix_covers_all_timings_in_normal_and_high_contrast(self):
        from tools.visual.cases import scenarios
        command = baseline.visual_command(self.output, "teal", True, None)
        cases = list(scenarios(command[command.index("--case") + 1:command.index("--scheme")]))
        self.assertEqual(len(cases), len({case.name for case in cases}))
        themes = baseline.snapshot_themes(self.work / "themes")
        styles = {key for theme in themes.values() for key in theme["styles"]}
        for contrast in (False, True):
            captured = {case.style for case in cases if case.contrast == contrast and not case.fault}
            self.assertEqual(captured, styles)

    def test_failed_or_timing_only_capture_is_not_a_reference(self):
        for status, visual in (("failed", {"command": []}), ("ok", None)):
            (self.work / "report.json").write_text(json.dumps(dict(status=status, visual=visual)))
            with self.subTest(status=status), self.assertRaisesRegex(ValueError, "历史采集"):
                baseline.visual_command(self.output, "teal", False, self.work)

    def test_visual_failure_does_not_publish_success(self):
        args = self.fake_capture()
        self.run_command.side_effect = [None, subprocess.CalledProcessError(1, "tools/check-visual.sh")]
        with self.assertRaises(subprocess.CalledProcessError):
            baseline.capture(args)
        report = json.loads((self.output / "report.json").read_text())
        self.assertEqual(report["status"], "failed")
        self.assertEqual([row["style"] for row in report["timings"]], ["standard", "user-copy-standard"])
        self.assertEqual(report["visual"]["command"][-6:], ["--case", "standard", "--scheme", "light", "--scale", "1"])

    def test_reject_commit_source_and_bundle_changes(self):
        args = self.fake_capture()
        args.skip_visual = True
        for change in ({"commit": "other"}, {"sourceSha256": "after"}, {"dirty": False}, {}):
            args.output = self.work / next(iter(change), "bundle-change")
            self.revision.side_effect = [self.state, self.state | change]
            if not change:
                self.run_command.side_effect = lambda *a, **kw: (baseline.BUNDLE / "extra").touch()
            with self.subTest(change=change), self.assertRaisesRegex(RuntimeError, "重新采集"):
                baseline.capture(args)
            report = json.loads((args.output / "report.json").read_text())
            self.assertIsNone(report["visual"])
            self.assertEqual(report["status"], "failed")

    @unittest.skipUnless((baseline.BUNDLE / "tokens.json").is_file(), "请先构建主题包")
    def test_real_paper_import_prepare_apply_restore(self):
        parent = self.work / "parent"
        parent.mkdir()
        with patch.dict(os.environ, baseline.isolated_env(parent), clear=True):
            result = baseline.sample(baseline.ROOT / "examples/paper.tbtheme", "user-paper-reading", "teal", "dark")
        self.assertEqual(list(parent.iterdir()), [])
        self.assertEqual(result["gtkTheme"], "ThemeBridge-user-paper-reading-teal-dark")
        self.assertEqual(set(result["ms"]), {"import", "prepare_theme", "apply", "restore"})
        self.assertTrue(all(value > 0 for value in result["ms"].values()))
