# SPDX-License-Identifier: GPL-3.0-or-later
"""程序生成的单元测试夹具没有人工验收效力。"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cairo

from tools.visual.workspace.blind import judge, samples
from tools.visual.workspace.spec.validate import load_manifest, read_json


def fixture(round_no=1):
    data = read_json(samples.WORKSPACE / "spec/data.json")
    if round_no == 2:
        data["navigation"][0]["name"] = "通用"
    rows = []
    for layout in samples.LAYOUTS:
        keys = list(samples.FRONTENDS)
        if round_no == 2:
            keys.reverse()
        for name in keys:
            options = dict(framework=name, layout=layout, scale=1, rtl=False, scenario="handoff")
            whole, local, _, sequence = samples.plan("handoff", layout)
            run = f"demo-{round_no}-{layout}-{name}"
            frames = [dict(step=step, elapsedMs=i+1, captureMs=1, responseMs=1, sizePx=[1120, 760],
                           screenshot="original.png", sha256=f"demo-{round_no}", page="preferences",
                           target="nav.general", action="tab-to") for i, step in enumerate((whole, local, *sequence))]
            frames[1]["crop"] = [0, 0, 320, 220]
            rows.append(dict(id=run, run=run, frames=frames, options=options, source=".",
                             build=dict(bundle="demo", spec=str(round_no), frontend="demo"),
                             environment=dict(font="测试字体", theme="测试主题", renderer="demo")))
    return dict(version=1, pack=f"pack-{round_no}", previous=None if round_no == 1 else "pack-1",
                data=data, samples=rows, findings=dict(sizeDifferences={}), scenario="handoff",
                condition=samples.DEFAULT, protocol="demo", runNumber=1)


def record(batch, name):
    rows = [dict(id=s["id"], kind="unknown", guess="", view="整窗",
                 control="测试控件", state="测试状态", reason=f"测试原因{name}", leak=False,
                 seen=list(range(len(s["frames"])))) for s in batch["samples"]]
    return dict(pack=batch["pack"], reviewer=name, independent=True, demo=False, rows=rows)


class Samples(unittest.TestCase):
    def test_profiles_reference_manifest_consecutive_steps(self):
        scenarios = load_manifest()["scenarios"]
        self.assertEqual(samples.PLANS.keys(), scenarios.keys())
        for name, scenario in scenarios.items():
            steps = ["ready"] + [s["id"] for s in scenario["steps"]]
            for layout in samples.LAYOUTS:
                whole, local, _, sequence = samples.plan(name, layout)
                self.assertIn(whole, steps)
                self.assertIn(local, steps)
                start = steps.index(sequence[0])
                self.assertEqual(tuple(steps[start:start+len(sequence)]), sequence)

    def test_actual_pixels_and_dimensions(self):
        batch = fixture()
        findings = samples.inspect(batch)
        self.assertEqual(len(findings["samePixels"]["demo-1"]), 63)
        batch["samples"][-1]["frames"][1]["sizePx"] = [540, 720]
        self.assertIn("classic/keyboard", samples.inspect(batch)["sizeDifferences"])

    def test_missing_substituted_and_inconsistent(self):
        for key in ("layout", "framework", "font", "scale", "bundle", "run", "timing", "frame", "sample"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                batch = fixture()
                sample = batch["samples"][0]
                if key in sample["options"]:
                    sample["options"][key] = "changed"
                elif key == "font":
                    sample["environment"][key] = "另一个字体"
                elif key == "bundle":
                    sample["build"][key] = "other"
                elif key == "run":
                    sample["run"] = batch["samples"][1]["run"]
                elif key == "timing":
                    sample["frames"][2]["elapsedMs"] = None
                elif key == "frame":
                    sample["frames"].pop()
                else:
                    batch["samples"].pop()
                samples.inspect(batch)

    def test_viewport(self):
        step = dict(sizePx=[960, 800], state=dict(objects=dict(nav=dict(rect=[360, 340, 100, 20]))))
        self.assertEqual(samples.viewport(step, "nav", 2), [320, 360, 640, 440])
        step["state"]["objects"]["nav"]["rect"][0] = -500
        with self.assertRaises(ValueError):
            samples.viewport(step, "nav", 2)

    def test_separate_anonymous_files_and_integrity(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            png = root / "original.png"
            cairo.ImageSurface(cairo.FORMAT_RGB24, 2, 2).write_to_png(str(png))
            with self.assertRaises(ValueError):
                samples.check_png(png.read_bytes()+b"extra")
            with self.assertRaises(ValueError):
                samples.check_png(png.read_bytes().replace(b"IDAT", b"tEXt"))
            batch = fixture()
            for sample in batch["samples"]:
                for frame in sample["frames"]:
                    frame["sha256"] = sha256(png.read_bytes()).hexdigest()
            output = root/"pack"
            with patch.object(samples, "collect", return_value=batch):
                samples.prepare(root, output)
            samples.verify(output)
            public = output/"public"
            html = (public/"index.html").read_text().lower()
            for hint in ("gtk", "qt5", "qt6", "kirigami", "adwaita", "quick", "themebridge",
                         "测试主题", "测试字体", "original.png", "demo-1", "__deck__", "sha256"):
                self.assertNotIn(hint, html)
            images = list(public.glob("*.png"))
            self.assertEqual(len(images), 63)
            self.assertTrue(all(img.read_bytes() == png.read_bytes() for img in images))
            self.assertEqual((output/"private").stat().st_mode & 0o077, 0)
            extra = public/"answers.json"
            extra.touch()
            with self.assertRaises(ValueError):
                samples.verify(output)
            extra.unlink()
            images[0].write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                samples.verify(output)
            with self.assertRaises(ValueError):
                samples.prepare(root, output)


class Review(unittest.TestCase):
    def setUp(self):
        self.a, self.b = fixture(1), fixture(2)
        self.records = [record(b, n) for b in (self.a, self.b) for n in ("甲", "乙")]

    def test_retest_needs_content_order_and_new_pixels(self):
        for name in ("data", "protocol", "shape", "order", "image"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                second = deepcopy(self.b)
                if name == "data":
                    second["data"] = self.a["data"]
                elif name == "protocol":
                    second["protocol"] = "换动作"
                elif name == "shape":
                    second["data"]["transfers"].pop()
                elif name == "order":
                    second["samples"][:7] = reversed(second["samples"][:7])
                elif name == "image":
                    second["samples"][0]["frames"][0]["sha256"] = "demo-1"
                judge.check_retest(self.a, second)

    def test_must_have_two_independent_reviewers_both_rounds(self):
        for name in ("demo", "reviewer", "independent", "leak", "reason", "seen", "id", "missing", "copy"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                records = deepcopy(self.records)
                target = records[-1]
                if name == "missing":
                    records.pop()
                elif name == "copy":
                    target["rows"] = records[-2]["rows"]
                elif name in target:
                    target[name] = {"reviewer": "甲", "independent": False, "demo": True}[name]
                else:
                    target["rows"][0][name] = {"leak": True, "reason": " ", "seen": [0], "id": "错号"}[name]
                judge.compare(self.a, self.b, records)

    def test_exact_and_family_cues_not_hidden_by_averages(self):
        self.assertEqual(judge.compare(self.a, self.b, self.records)["status"], "待验证")
        left, right = self.records[0]["rows"][0], self.records[2]["rows"][6]
        left.update(kind="framework", guess="GTK 3")
        self.assertFalse(judge.compare(self.a, self.b, self.records)["repeated"])
        for kind, guess, expected in (("framework", "GTK3", "gtk3"), ("family", "GTK", "gtk"),
                                      ("framework", "GTK4", "gtk")):
            right.update(kind=kind, guess=guess)
            report = judge.compare(self.a, self.b, self.records)
            self.assertEqual(report["repeated"][0]["target"], expected)
            self.assertIn("未通过", report["status"])
        right["reason"] = "可能是同义线索"
        report = judge.compare(self.a, self.b, self.records)
        self.assertTrue(report["needsReview"])
        self.assertEqual(report["status"], "待验证")
