# SPDX-License-Identifier: GPL-3.0-or-later
"""核对离屏真实模板和变形的行背景。通过 TB_KIRIGAMI_PLUGIN_ROOT 指向独立构建。"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROBE = Path(__file__).with_suffix(".qml")
ROW = PROBE.with_name("test_kirigami_compatibility_row.qml")


@unittest.skipUnless(os.getenv("TB_KIRIGAMI_PLUGIN_ROOT"), "需指定离屏 Kirigami 专项构建")
class KirigamiCompatibility(unittest.TestCase):
    def test_template_contract(self):
        plugins = Path(os.environ["TB_KIRIGAMI_PLUGIN_ROOT"]).resolve()
        self.assertTrue((plugins / "kf6/kirigami/platform/ThemeBridgeQt.so").is_file())
        self.assertEqual(os.environ.get("QT_QPA_PLATFORM"), "offscreen")
        self.assertEqual(os.environ.get("GSETTINGS_BACKEND"), "memory")
        self.assertEqual(os.environ.get("DBUS_SESSION_BUS_ADDRESS"), "disabled:")
        bundle = ROOT / "build/bundle/qt"
        env = dict(os.environ, QT_PLUGIN_PATH=f"{plugins}:{bundle}/qt6",
                   XDG_CURRENT_DESKTOP="GNOME", QT_FORCE_STDERR_LOGGING="1",
                   QML_IMPORT_PATH=str(bundle / "qml"), QT_QUICK_CONTROLS_STYLE="ThemeBridgeQt",
                   QT_MESSAGE_PATTERN="%{message}", QT_LOGGING_TO_CONSOLE="1",
                   QT_STYLE_OVERRIDE="ThemeBridgeQt", QT_QUICK_BACKEND="software")
        with tempfile.TemporaryDirectory(dir=plugins) as work:
            module = Path(work) / "org/kde/kirigamiaddons/formcard"
            module.mkdir(parents=True)
            marker = module / "kde-qmlmodule.version"
            row = module / "AbstractFormDelegate.qml"
            form = module / "FormCard.qml"
            form.write_text(PROBE.with_name("test_kirigami_compatibility_frame.qml").read_text())
            controls = Path(work) / "org/kde/kirigami/controls"
            controls.mkdir(parents=True)
            card = controls / "AbstractCard.qml"
            card.write_text(PROBE.with_name("test_kirigami_compatibility_card.qml").read_text())
            (controls / marker.name).write_text("6.33.0")
            template = ROW.read_text()
            for version, content, reason in (
                (None, template, "版本未知"),
                ("1.16.3", template, "版本未知"),
                ("1.16.2", template.replace("property real _topRadius: 4", ""), "_topRadius"),
                ("1.16.2", template.replace("real _topRadius: 4", 'string _topRadius: "4"'), "_topRadius"),
                ("1.16.2", template.replace("property Item leading: null", ""), "leading"),
                ("1.16.2", template.replace("RowLayout { }", "Item { }"), "contentItem"),
                ("1.16.2", template.replace("K.ShadowedRectangle", "Rectangle"), "shadow"),
                ("1.16.2", template.replace("property T.Control control: row", "property Item control: null"), "control"),
                ("1.16.2", template, ""),
            ):
                with self.subTest(version=version, reason=reason):
                    if version:
                        marker.write_text(version)
                    row.write_text(content)
                    result = subprocess.run(
                        ["qml6", "-a", "gui", "--quit-after", "3500", PROBE, "--",
                         row.as_uri(), card.as_uri(), form.as_uri()],
                        env=env, capture_output=True, text=True, timeout=10)
                    log = result.stderr
                    self.assertEqual(result.returncode, 0, log)
                    self.assertIn("TB164 {", log, log)
                    state = json.loads(log.split("TB164 ", 1)[1].splitlines()[0])
                    self.assertTrue(state["plugin"], log)
                    for component in ("row", "check", "card", "form"):
                        self.assertTrue(state[component], (component, state, log))
                    self.assertFalse(state["custom"])
                    self.assertEqual(state["customColor"], "#135724")
                    self.assertFalse(state["changedCard"], log)
                    self.assertEqual(state["opacity"], 1)
                    self.assertFalse(state["changedForm"], log)
                    self.assertEqual(state["nativeShadow"], 7)
                    self.assertEqual(state["nativeBorder"], 2)
                    self.assertIn("ThemeBridge Kirigami CardSurface", log)
                    self.assertIn("borderWidth", log)
                    self.assertIn("ThemeBridge Kirigami FormSurface", log)
                    if version == "1.16.2":
                        self.assertIn("_borderWidth", log)
                    self.assertEqual(state["fixture"], not reason, log)
                    self.assertEqual(state["repeated"], not reason, log)
                    warnings = [line for line in log.splitlines() if "ThemeBridge Kirigami FormRow" in line]
                    self.assertEqual(len(warnings), int(bool(reason)), log)
                    if reason:
                        self.assertIn(reason, warnings[0])
                        self.assertIn(version or "未知", warnings[0])
                        self.assertNotEqual(state["originalColor"], "#00000000")
                    self.assertNotIn("TypeError", log)
                    self.assertNotIn("ReferenceError", log)
