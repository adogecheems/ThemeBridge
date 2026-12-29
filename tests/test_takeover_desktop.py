# SPDX-License-Identifier: GPL-3.0-or-later
"""离线失败对照和真实入口的独立结论，不从宿主桌面取图。"""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.takeover.contract import EXPECTED, PROFILES, audit, digest, identify, plan, write
from tools.takeover.window import assess


class EntryChecks(unittest.TestCase):
    def test_matrix_separates_configurations_and_restarts(self):
        for name in PROFILES:
            rows = list(plan(name, ["soft", "enhanced"]))
            self.assertEqual(rows[:2], [("before", "menu", None), ("before", "terminal", None)])
            self.assertEqual(rows[-2:], [("after", "menu", None), ("after", "terminal", None)])
            self.assertEqual(len(rows), 10 if name in ("combined", "override") else 8)
            self.assertEqual(len(set(rows)), len(rows))
        for args in [("missing", ["soft"]), ("clean", []), ("clean", ["soft", "soft"])]:
            with self.assertRaises(ValueError):
                list(plan(*args))

    def test_wrong_region_and_missing_region_are_not_identified(self):
        ref = EXPECTED["soft"]
        self.assertEqual(identify(ref), "soft")
        self.assertEqual(identify(dict(ref, bar=ref["bar"]+1)), "soft")
        self.assertIsNone(identify(dict(ref, bar=ref["bar"]+2)))
        self.assertIsNone(identify(dict(ref, lowerSide=0xebebed)))
        self.assertIsNone(identify({k: v for k, v in ref.items() if k != "card"}))

    def test_real_process_cannot_be_replaced_with_probe_or_run(self):
        from themebridge import core, qt_login
        env = qt_login.application_environment(core.BUNDLE, {})
        record = dict(requested="soft", entry="menu", instance=(109, 100), probe="soft",
                      configured=True, environment=env, plugins={"managed": ["qt6", "quick", "kirigami"]},
                      devices=EXPECTED["soft"], hover={"card": 0x456789})
        self.assertEqual(assess(record, "session")[0], "effective")
        self.assertEqual(assess(dict(record, entry="run"), "session")[0], "unknown")
        self.assertEqual(assess(dict(record, plugins={"managed": ["quick"]}), "session")[0], "unknown")
        self.assertEqual(assess(dict(record, devices=EXPECTED["enhanced"]), "session")[0], "conflict")
        self.assertEqual(assess(dict(record, hover=record["devices"]), "session")[0], "unknown")
        different = dict(record, environment=dict(env, QT_QUICK_CONTROLS_STYLE="QtAdwaita"))
        self.assertEqual(assess(different, "session")[0], "conflict")

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)

    def fixture(self, profile="override"):
        styles = ["soft"]
        rows = [list(row) for row in plan(profile, styles)]
        config = {"entries": ["ThemeBridge-soft-pink"]}
        request = dict(version=1, profile=profile, styles=styles, plan=rows, build="same")
        (self.base / "soft").mkdir()
        probe = self.base / "soft/probe.log"
        probe.write_text("独立检查")
        self.images = {}
        step = dict(style="soft", probe="soft", configured=True, probeDigest=digest(probe), config=config)
        data = dict(request=request, entries=[], restored=True, before={}, after={}, session="test", steps=[step])
        for index, (phase, entry, style) in enumerate(rows):
            folder = self.base / f"{phase}-{entry}"
            folder.mkdir()
            conflict = entry == "terminal" and style
            loaded = style and not conflict
            status = "unknown" if entry == "run" else "conflict" if conflict else "effective" if style else "baseline"
            record = dict(phase=phase, entry=entry, requested=style, configured=bool(style), probe=style,
                          instance=[7, 50+index], xid=3, executable="kdeconnect-app", build="same",
                          exited=True, hashes={}, status=status, devices=EXPECTED["soft" if loaded else "standard"],
                          hover=dict(card=0xabcdef),
                          plugins=dict(managed=["qt6", "quick", "kirigami"] if loaded else [],
                                       old=["libqtadwaita6.so", "libqtadwaitatheme.so"] if conflict else []),
                          environment={"QT_QUICK_CONTROLS_STYLE": "QtAdwaita" if conflict else "ThemeBridgeQt",
                                       "QT_STYLE_OVERRIDE": "QtAdwaita" if conflict else "ThemeBridgeQt"})
            for shot in ("devices", "hover"):
                path = folder / (shot + ".png")
                path.write_text(str(index) + shot)
                self.images[path] = record[shot]
                record["hashes"][shot] = digest(path)
            data["entries"].append(record)
        write(self.base / "request.json", request)
        write(self.base / "result.json", data)
        return data

    def verify(self, data):
        write(self.base / "result.json", data)
        with patch("tools.takeover.contract.sample", side_effect=self.images.__getitem__):
            return audit(self.base)

    def test_required_conflict_and_false_resolution(self):
        data = self.fixture()
        self.assertTrue(self.verify(data)["restored"])
        data["entries"][3]["status"] = "effective"
        with self.assertRaisesRegex(ValueError, "覆盖"):
            self.verify(data)

    def test_report_displays_conflict_without_promoting_special_command(self):
        from tools.takeover.report import render
        data = self.fixture()
        render(self.base, self.verify(data))
        text = (self.base / "index.html").read_text()
        self.assertIn("已复现普通入口冲突", text)
        self.assertIn("不能证明普通入口生效", text)
        self.assertEqual(text.count("<figure>"), len(data["entries"]))

    def test_reused_instance_wrong_build_or_missing_entry(self):
        data = self.fixture()
        selected = data["entries"][2]
        for changed in ({"instance": [7, 50]}, {"build": "old"}, {"exited": False}, {"xid": 0}):
            with self.subTest(change=changed), self.assertRaises(ValueError):
                data["entries"][2] = selected | changed
                self.verify(data)
        data["entries"][2] = selected
        data["entries"].pop()
        with self.assertRaisesRegex(ValueError, "入口"):
            self.verify(data)

    def test_missing_frame_or_external_file_change(self):
        data = self.fixture()
        with self.assertRaisesRegex(ValueError, "恢复"):
            self.verify(dict(data, after={"files": ["different"]}))
        (self.base / "after-terminal/devices.png").unlink()
        with self.assertRaisesRegex(ValueError, "原始图像"):
            self.verify(data)

    def test_diagnostic_bytes_cannot_be_silently_changed(self):
        data = self.fixture()
        (self.base / "soft/probe.log").write_text("修改")
        with self.assertRaisesRegex(ValueError, "独立检查"):
            self.verify(data)
