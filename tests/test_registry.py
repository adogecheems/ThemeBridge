# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离目录核对适配器声明和实际文件。"""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from themebridge.engines import Framework, REGISTRY, artifacts, plan, registry


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.bundle = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.exporter = Framework("demo", "示例", "示例引擎", "demo", ("export",), ("demo/export",))

    def test_export_only_never_routes_to_qt(self):
        from themebridge import preview
        targets = registry(self.exporter)
        self.assertEqual(plan("export", targets), {"demo": ["demo"]})
        for action in ("deploy", "preview", "refresh", "generate", "diagnose"):
            self.assertEqual(plan(action, targets), {})
            with self.assertRaises(RuntimeError):
                self.exporter.require(action)
        with patch.dict(REGISTRY, targets), patch.object(preview, "_Window") as child:
            with self.assertRaisesRegex(RuntimeError, "不支持"):
                preview.launch(self.bundle, "demo", "blue", False)
            with self.assertRaisesRegex(RuntimeError, "不支持"):
                preview._command(self.bundle, "demo", self.bundle)
            child.assert_not_called()

    def test_installed_missing_and_uninstalled(self):
        entry = self.bundle / "demo/export"
        def status():
            return self.exporter.probe(self.bundle, "sample")
        self.assertEqual(status()["status"], "absent")
        entry.parent.mkdir()
        for empty in (False, True):
            if empty:
                entry.touch()
            self.assertEqual(status()["status"], "missing")
            self.assertEqual(status()["missing"], ["demo/export"])
            self.assertEqual(status()["actions"], [])
        entry.write_text("test")
        self.assertEqual(status()["actions"], ["export"])
        self.assertEqual(status()["status"], "ready")
        with self.assertRaises(ValueError):
            registry(self.exporter, self.exporter)

    def test_preview_sample_does_not_block_deployment(self):
        target = REGISTRY["qt6"]
        plugin, = target.paths(self.bundle, "sample")
        plugin.parent.mkdir(parents=True)
        plugin.write_text("test")
        result = target.probe(self.bundle, "sample")
        self.assertIn("deploy", result["actions"])
        self.assertNotIn("preview", result["actions"])
        self.assertEqual(result["missing"], [target.sample])
        self.assertEqual(set(plan("deploy")), {"gtk", "qt"})

    def test_cli_lists_registered_frameworks_without_desktop(self):
        from themebridge import cli
        out = io.StringIO()
        with (patch.object(cli, "Desktop", side_effect=AssertionError),
              patch.object(cli, "BUNDLE", self.bundle),
              patch("sys.argv", ["themebridge", "frameworks", "--json"]), redirect_stdout(out)):
            self.assertEqual(cli.main(), 0)
        report = json.loads(out.getvalue())
        self.assertEqual(report.keys(), REGISTRY.keys())
        self.assertEqual(len(report), 6)
        self.assertTrue(all(item["status"] == "absent" and not item["actions"] for item in report.values()))

    def test_runtime_files_covered_by_package(self):
        from tools import build
        files = list(map(str, build.bundle_files()))
        self.assertEqual(len(set(files)), len(files))
        self.assertTrue(set(artifacts(build.load_catalog(build.ROOT).themes)) <= set(files))

    def test_damaged_state_keeps_status_diagnostics(self):
        from themebridge import cli
        with (patch.object(cli, "DesktopIntegration") as factory,
              patch.object(cli, "Desktop"), patch.object(cli, "diagnose", return_value="插件回退") as diagnose,
              patch("sys.argv", ["themebridge", "status"]), patch("sys.stderr", io.StringIO()),
              redirect_stdout(io.StringIO()) as output):
            factory.return_value.legacy = False
            factory.return_value.state.side_effect = ValueError("损坏")
            self.assertEqual(cli.main(), 1)
            diagnose.assert_called_once()
            self.assertIn("插件回退", output.getvalue())
