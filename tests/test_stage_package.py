# SPDX-License-Identifier: GPL-3.0-or-later
"""在 build 下检查发行包，所有程序使用临时用户目录。"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from themebridge import APP_ID
from themebridge.engines import KIRIGAMI_PLUGIN
from tools import build, stage_package


class PackageStageTests(unittest.TestCase):
    def setUp(self):
        build.BUILD.mkdir(exist_ok=True)
        self.work = Path(self.enterContext(tempfile.TemporaryDirectory(dir=build.BUILD)))
        self.dest = self.work / "package"

    def test_rejects_unsafe_and_occupied_paths(self):
        self.dest.mkdir()
        keep = self.dest / "keep"
        keep.write_text("原文件")
        linked = self.work / "linked"
        linked.symlink_to(self.dest)
        for path in (build.ROOT, build.BUILD, build.TARGET, build.TARGET / "subdir",
                     self.dest, keep, linked, linked / "subdir", self.work / "../other"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                stage_package.stage_package(path)
        self.assertEqual(list(self.dest.iterdir()), [keep])
        self.assertEqual(keep.read_text(), "原文件")

    def test_failed_copy_leaves_destination_empty(self):
        self.dest.mkdir()
        with patch.object(shutil, "copy2", side_effect=OSError("空间不足")):
            with self.assertRaisesRegex(OSError, "空间不足"):
                stage_package.stage_package(self.dest)
        self.assertEqual(list(self.work.iterdir()), [self.dest])
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_optional_platform_package_requires_its_own_build(self):
        with patch.object(build, "TARGET", self.work / "bundle"):
            self.assertNotIn("kirigami", stage_package.default_components())
            with self.assertRaisesRegex(ValueError, "kirigami on"):
                stage_package.stage_package(self.dest, ["kirigami"])
            plugin = build.TARGET / KIRIGAMI_PLUGIN
            plugin.parent.mkdir(parents=True)
            plugin.touch()
            with self.assertRaisesRegex(ValueError, "kirigami on"):
                stage_package.stage_package(self.dest, ["kirigami"])
            plugin.write_bytes(b"plugin")
            self.assertIn("kirigami", stage_package.default_components())
            target = stage_package.stage_package(self.dest, ["kirigami"])
            self.assertEqual((target / KIRIGAMI_PLUGIN).read_bytes(), b"plugin")

    @unittest.skipUnless((build.TARGET / "tokens.json").is_file(), "请先构建主题包")
    def test_excludes_unregistered_artifacts(self):
        bundle = shutil.copytree(build.TARGET, self.work / "bundle", symlinks=True)
        extra = ("gtk-shared/other.css", "qt/qt6/styles/other.so", "qt/qml/ThemeBridgeQt/Local.qml", "samples/local",
                 "themes/ThemeBridge-blue/gtk-4.0/other.so", "themes/ThemeBridge-user-demo/extra")
        for name in extra:
            path = bundle / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text("临时文件")
        with patch.object(build, "TARGET", bundle):
            runtime = stage_package.stage_package(self.dest)
        for name in extra:
            self.assertFalse((runtime / name).exists(), name)

    @unittest.skipUnless((build.TARGET / "tokens.json").is_file(), "请先构建主题包")
    def test_relocated_package_runs_and_registers_one_launcher(self):
        home = self.work / "home"
        home.mkdir()
        env = dict(os.environ, HOME=str(home), GSETTINGS_BACKEND="memory", PYTHONPATH="",
                   DBUS_SESSION_BUS_ADDRESS="disabled:")
        for name in ("DATA", "CONFIG", "CACHE", "STATE"):
            env[f"XDG_{name}_HOME"] = str(home / name.lower())

        def run(*args):
            return subprocess.check_output(args, cwd=home, env=env, text=True, timeout=30)

        run(sys.executable, build.ROOT / "tools/stage_package.py", "--destdir", self.dest)
        with self.assertRaisesRegex(ValueError, "非空"):
            stage_package.stage_package(self.dest)
        usr = self.dest.rename(self.work / "发行包 1") / "usr"
        runtime = usr / "lib/themebridge"
        cli = usr / "bin/themebridge"
        self.assertFalse(cli.readlink().is_absolute())
        self.assertEqual(cli.resolve(strict=True), runtime / "bin/themebridge")
        self.assertIn("enhanced", run(cli, "styles"))
        self.assertFalse(list(usr.rglob("__pycache__")))
        self.assertFalse((runtime / "engines").exists())
        for name in ("gtk_diagnose.py", "reading.py", "Reading.qml", "thumbnail.py"):
            self.assertTrue((runtime / "themebridge/samples" / name).is_file(), name)

        launcher = usr / f"share/applications/{APP_ID}.desktop"
        self.assertEqual(list(usr.rglob("*.desktop")), [launcher])
        lines = launcher.read_text().splitlines()
        self.assertIn("Exec=themebridge gui", lines)
        self.assertIn(f"Icon={APP_ID}", lines)
        if shutil.which("desktop-file-validate"):
            run("desktop-file-validate", launcher)
        icon = usr / f"share/icons/hicolor/scalable/apps/{APP_ID}.svg"
        self.assertEqual(icon.read_bytes(), (build.ROOT / "assets" / icon.name).read_bytes())
        self.assertEqual((runtime / "assets" / icon.name).resolve(strict=True), icon)
        self.assertFalse((home / "data/applications").exists())
        self.assertFalse((home / "config/autostart").exists())
