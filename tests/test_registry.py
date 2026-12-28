# SPDX-License-Identifier: GPL-3.0-or-later
"""在隔离目录核对适配器声明和实际文件。"""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from themebridge.engines import Framework, KIRIGAMI_PLUGIN, REGISTRY, artifacts, available_frameworks, plan, registry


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

    def test_optional_platform_uses_quick_files_without_gating_quick(self):
        target = REGISTRY["kirigami"]
        plugin = self.bundle / KIRIGAMI_PLUGIN
        plugin.parent.mkdir(parents=True)
        quick = REGISTRY["quick"]
        for path in quick.paths(self.bundle, ""):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("test")

        self.assertNotIn(KIRIGAMI_PLUGIN, artifacts(()))
        self.assertNotIn("kirigami", available_frameworks(self.bundle))
        self.assertEqual(target.probe(self.bundle, "")["status"], "absent")
        for broken in (lambda: plugin.symlink_to("missing"), plugin.touch):
            broken()
            self.assertEqual(available_frameworks(self.bundle), tuple(REGISTRY))
            self.assertEqual(target.probe(self.bundle, "")["status"], "missing")
            self.assertEqual(target.probe(self.bundle, "")["actions"], [])
            self.assertEqual(quick.probe(self.bundle, "")["status"], "ready")
            plugin.unlink()

        plugin.write_text("test")
        self.assertEqual(target.probe(self.bundle, "")["status"], "ready")
        (self.bundle / quick.files[0]).unlink()
        self.assertEqual(target.probe(self.bundle, "")["missing"], [quick.files[0]])
        self.assertEqual(target.probe(self.bundle, "")["actions"], [])

    def test_missing_card_components_disable_both_previews(self):
        from themebridge.engines import QT_QML
        for path in REGISTRY["kirigami"].paths(self.bundle, ""):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("test")
        for name in ("Frame.qml", "Card.qml"):
            missing = f"{QT_QML}/{name}"
            (self.bundle / missing).unlink()
            for key in ("quick", "kirigami"):
                with self.subTest(file=name, framework=key):
                    report = REGISTRY[key].probe(self.bundle, "")
                    self.assertEqual(report["status"], "missing")
                    self.assertEqual(report["missing"], [missing])
                    self.assertNotIn("preview", report["actions"])
            (self.bundle / missing).write_text("test")

    def test_kirigami_checks_both_qml_files_only_for_preview(self):
        target = REGISTRY["kirigami"]
        for path in target.paths(self.bundle, ""):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("test")
        with patch("themebridge.engines.SAMPLES", self.bundle):
            for missing, existing in (("Reading.qml", "ReadingKirigami.qml"), ("ReadingKirigami.qml", "Reading.qml")):
                (self.bundle / existing).write_text("test")
                info = target.probe(self.bundle, "")
                self.assertEqual(info["missing"], [f"themebridge/samples/{missing}"])
                self.assertEqual(info["status"], "missing")
                self.assertNotIn("preview", info["actions"])
                self.assertIn("deploy", info["actions"])
                (self.bundle / existing).unlink()

    def test_cli_lists_registered_frameworks_without_desktop(self):
        from themebridge import cli
        out = io.StringIO()
        with (patch.object(cli, "Desktop", side_effect=AssertionError),
              patch.object(cli, "BUNDLE", self.bundle),
              patch("sys.argv", ["themebridge", "frameworks", "--json"]), redirect_stdout(out)):
            self.assertEqual(cli.main(), 0)
        report = json.loads(out.getvalue())
        self.assertEqual(report.keys(), REGISTRY.keys())
        self.assertEqual(len(report), 7)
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
