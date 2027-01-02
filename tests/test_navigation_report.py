# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "tools/check_theme_definition.py"
FIXTURE = ROOT / "tests/fixtures/navigation.tbtheme"


class ReportTests(unittest.TestCase):
    def check(self, *args, theme=None, error=None):
        raw = FIXTURE.read_bytes() if theme is None else json.dumps(theme).encode()
        tool = [sys.executable, "-I", "-B", "-S", CHECK, "--navigation", *args]
        p = subprocess.run(tool, input=raw, cwd=ROOT, env={}, capture_output=True, timeout=10)
        if error:
            self.assertNotEqual(p.returncode, 0)
            self.assertEqual(p.stdout, b"")
            self.assertIn(error, p.stderr.decode())
            self.assertNotIn("Traceback", p.stderr.decode())
        else:
            self.assertEqual(p.returncode, 0, p.stderr.decode())
            self.assertEqual(p.stderr, b"")
            return p.stdout

    def test_deterministic_source_and_paint_trace_without_site_or_display(self):
        args = ("horizontal", "--state", "selected+focus")
        first = self.check(*args)
        self.assertEqual(first, self.check(*args))
        report = json.loads(first)
        item = report["wide"]
        self.assertEqual(item["sources"]["gap"], ["variants.wide.controls.navigation.horizontal.gap"])
        self.assertEqual(item["layout"]["rects"]["label"][0], 48)
        frame = item["frames"][0]
        self.assertEqual(frame["sources"]["fill"], ["defaults.palette.light.window",
                         "tokens.json.accents.blue.fill", "tokens.json.mix.selected"])
        self.assertEqual([op["op"] for op in frame["paint"]],
                         ["clip", "fill", "icon", "label", "focus", "restore"])
        self.assertEqual(frame["paint"][-2]["rect"], item["layout"]["rects"]["item"])
        self.assertEqual(len(item["engineSupport"]), 7)
        details = item["navigationSupport"]
        self.assertEqual(set(details), set(item["engineSupport"]))
        self.assertFalse(details["libadwaita"]["preview"])
        self.assertTrue(details["quick"]["preview"])
        self.assertIn("Qt", details["qt5"]["fontFallback"])
        self.assertEqual(set(item["engineSupport"].values()), {"unsupported-effect"})

    def test_visible_single_field_and_transitions(self):
        theme = json.loads(FIXTURE.read_bytes())
        theme["defaults"]["controls"]["navigation"].update(
            stroke=1, states={"pressed": {"fill": "#234567"}})
        item = json.loads(self.check("vertical", "--variant", "standard", "--events",
            "enter,press,leave,release,keyboard,key-down,key-up,pointer", theme=theme))["standard"]
        frames = item["frames"]
        self.assertEqual(frames[1]["values"]["fill"], "#234567")
        self.assertEqual(frames[1]["sources"]["fill"], ["defaults.controls.navigation.states.pressed.fill"])
        self.assertEqual(frames[1]["paint"][2]["op"], "stroke")
        self.assertFalse(frames[3]["activated"])
        self.assertEqual(frames[6]["state"], "selected+focus")
        self.assertEqual(frames[7]["state"], "selected")
        self.assertEqual(item["layout"]["rects"]["focus"][:2], [30, 30])

    def test_v2_implicit_base_and_fixed_palette(self):
        theme = json.loads((ROOT / "builtins/adwaita.tbtheme").read_bytes())
        item = json.loads(self.check("horizontal", "--variant", "soft", "--mode", "dark",
                          "--accent", "green", "--state", "hover", theme=theme))["soft"]
        self.assertIn("variants.soft.drawingStyle", item["frames"][0]["sources"]["fill"])
        self.assertIn("variants.soft.mix.hover", item["frames"][0]["sources"]["fill"])

    def test_input_direction_scale_and_contrast(self):
        item = json.loads(self.check("horizontal", "--width", "103", "--direction", "rtl",
                          "--advances", "18,23,24", "--scale", "1.25", "--line-height", "34",
                          "--ascent", "24", "--high-contrast", "--state", "selected"))["standard"]
        self.assertTrue(item["layout"]["fits"])
        self.assertGreater(len(item["layout"]["lines"]), 1)
        self.assertTrue(item["frames"][0]["sources"]["fill"][0].startswith("highContrast."))

    def test_diagnostic_paths(self):
        self.check("horizontal", "--state", "pressed+disabled", error="state")
        self.check("horizontal", "--events", "enter,abc", error="events[1]")
        self.check("horizontal", "--scale", "nan", error="input.scale")
        self.check("horizontal", "--advances", "0,12", error="input.advances[0]")
        self.check("horizontal", "--line-height", "10", error="input.ascent")
        for patch, message in (({"unknown": 1}, "navigation.unknown"),
                               ({"gap": "@gap"}, "循环引用"),
                               ({"states": {"hover": {"icon": "x"}}}, "states.hover.icon")):
            theme = json.loads(FIXTURE.read_bytes())
            theme["variants"]["wide"]["controls"]["navigation"] = patch
            self.check("horizontal", "--variant", "standard", theme=theme, error=message)
        theme = json.loads(FIXTURE.read_bytes())
        del theme["defaults"]["palette"]["light"]["text"]
        self.check("horizontal", theme=theme, error="defaults.palette.light.text")
