# SPDX-License-Identifier: GPL-3.0-or-later
"""程序生成的单元测试夹具没有人工验收效力。"""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import cairo

from tools.visual.workspace import matrix
from tools.visual.workspace.blind import judge, redact, samples
from tools.visual.workspace.spec.validate import load_manifest, read_json


def fixture(round_no=1):
    data = read_json(samples.WORKSPACE / "spec/data.json")
    if round_no == 2:
        data["navigation"][0]["name"] = "通用"
    rows, builds, selected = [], {}, {}
    for layout in samples.LAYOUTS:
        keys = list(samples.FRONTENDS)
        if round_no == 2:
            keys.reverse()
        for name in keys:
            options = dict(framework=name, layout=layout, scale=1, rtl=False, scenario="handoff")
            whole, local, _, sequence = samples.plan("handoff", layout)
            run = f"demo-{round_no}-{layout}-{name}"
            frames = [dict(step=step, elapsedMs=i+1, captureMs=1, responseMs=1, sizePx=[320, 220],
                           screenshot="original.png", sha256=f"demo-{round_no}", page="preferences",
                           target="nav.general", action="tab-to") for i, step in enumerate((whole, local, *sequence))]
            frames[1]["crop"] = [0, 0, 320, 220]
            key = f"{name}/{layout}/handoff/{samples.DEFAULT}"
            selected[key] = key + "/run-1"
            folder = samples.FRONTENDS[name]
            build = dict(bundle="a"*64, spec=str(round_no)*64, frontend=sha256(folder.encode()).hexdigest())
            if folder in ("quick", "widgets"):
                binary = "host" if folder == "quick" else name
                build["executable"] = sha256(binary.encode()).hexdigest()
            builds[name] = build.copy()
            rows.append(dict(id=run, run=run, frames=frames, options=options, source=selected[key], build=build,
                             environment=dict(font="测试字体", theme="测试主题", renderer="demo")))
    stamp = dict(builds=builds, commit="e"*40, workspace="f"*64, core="c"*64)
    return dict(version=2, pack=f"pack-{round_no}", previous=None if round_no == 1 else "pack-1",
                matrix=dict(stamp=stamp, selected=selected, plan="b"*64, build="d"*64),
                data=data, samples=rows, findings=dict(sizeDifferences={}), scenario="handoff",
                condition=samples.DEFAULT, protocol="demo", runNumber=1)


def record(batch, name):
    rows = [dict(id=s["id"], kind="unknown", guess="", view="整窗",
                 control="测试控件", state="测试状态", reason=f"测试原因{name}", leak=False,
                 seen=list(range(len(s["frames"])))) for s in batch["samples"]]
    return dict(pack=batch["pack"], reviewer=name, independent=True, demo=False, rows=rows)


class Samples(unittest.TestCase):
    def test_personal_theme_cannot_be_swapped_in_all_samples_and_stamp(self):
        from tools.visual.workspace.replay.catalog import read_source, manifest
        source = read_source(matrix.ROOT/"tools/takeover/harbor.tbtheme", "dawn")
        options = dict(style="user-harbor-dawn", catalogSource=source, native=False)
        fields = manifest(options)
        batch = fixture()
        for row in batch["samples"]:
            row["options"].update(options)
            row["build"].update(fields)
            batch["matrix"]["stamp"]["builds"][row["options"]["framework"]].update(fields)
        samples.inspect(batch)
        for row in batch["samples"]:
            row["build"]["catalogSelection"] = "0"*64
            batch["matrix"]["stamp"]["builds"][row["options"]["framework"]].update(row["build"])
        with self.assertRaisesRegex(ValueError, "个人主题"):
            samples.inspect(batch)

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

    def test_shared_sources_and_executables(self):
        batch = fixture()
        builds = batch["matrix"]["stamp"]["builds"]
        self.assertNotEqual(builds["qt5"]["executable"], builds["qt6"]["executable"])
        samples.inspect(batch)
        for name, field in (("qt5", "frontend"), ("kirigami", "executable"),
                            ("quick", "frontend"), ("libadwaita", "frontend")):
            with self.subTest(name=name, field=field), self.assertRaisesRegex(ValueError, "共享宿主"):
                wrong = deepcopy(batch)
                wrong["matrix"]["stamp"]["builds"][name][field] = "b"*64
                for sample in wrong["samples"]:
                    if sample["options"]["framework"] == name:
                        sample["build"][field] = "b"*64
                samples.inspect(wrong)
        builds["qt5"]["executable"] = "b"*64
        with self.assertRaisesRegex(ValueError, "矩阵"):
            samples.inspect(batch)

    def test_latest_is_numeric_per_case_and_never_reuses_old_success(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            cases = root/"cases"
            plan = matrix.get_plan({"sizes": True})
            stamp = fixture()["matrix"]["stamp"]
            matrix.write(root/"plan.json", plan)
            matrix.write(root/"build.json", stamp)
            for key in plan["cases"]:
                (cases/key/"run-1").mkdir(parents=True)
            key = next(iter(plan["cases"]))
            folder = cases/key
            for n in (10, 2):
                (folder/f"run-{n}").mkdir()
            (folder/"run-2-error.json").touch()
            info, _ = samples.matrix_sources(cases, "handoff", samples.DEFAULT, samples.LATEST)
            self.assertEqual(info["selected"][key], key+"/run-10")
            self.assertEqual(sum(p.endswith("/run-1") for p in info["selected"].values()), 13)
            # 最后一次未结束时，真实审计必须在该次失败。
            matrix.write(folder/"run-10/result.json", {"complete": False})
            with self.assertRaisesRegex(ValueError, "完整结束"):
                samples.collect(cases, "handoff", samples.DEFAULT, samples.LATEST)
            for n in (10, 11):
                marker = folder/f"run-{n}-error.json"
                marker.touch()
                with self.assertRaisesRegex(ValueError, "失败标记"):
                    samples.select_run(root, key, samples.LATEST)
                self.assertEqual(samples.select_run(root, key, 1), folder/"run-1")
                marker.unlink()
            del stamp["builds"]["kirigami"]
            matrix.write(root/"build.json", stamp)
            with self.assertRaisesRegex(ValueError, "构建"):
                samples.matrix_sources(cases, "handoff", samples.DEFAULT, samples.LATEST)
            del plan["cases"][key]
            matrix.write(root/"plan.json", plan)
            with self.assertRaisesRegex(ValueError, "计划"):
                samples.matrix_sources(cases, "handoff", samples.DEFAULT, samples.LATEST)

    def test_identity_mask_direction_scale_and_pixels(self):
        size = [800, 440]
        raw = BytesIO()
        cairo.ImageSurface(cairo.FORMAT_RGB24, *size).write_to_png(raw)
        for rtl in (False, True):
            for scale in (1, 2):
                options = dict(layout="modern", rtl=rtl, scale=scale)
                data = redact.publish(raw.getvalue(), options, size)
                redact.compare_pixels(raw.getvalue(), data, options, size)
                with self.assertRaisesRegex(ValueError, "遮罩未固化"):
                    redact.compare_pixels(raw.getvalue(), raw.getvalue(), options, size)
                surface = cairo.ImageSurface.create_from_png(BytesIO(data))
                pixels = surface.get_data().cast("I")
                for x, y, expected in ((0, 0, True), (179*scale, 45*scale, True),
                                       (180*scale, 45*scale, False), (0, 46*scale, False)):
                    index = y * size[0] + (size[0]-1-x if rtl else x)
                    self.assertEqual(pixels[index] & 0xffffff, 0x82919c if expected else 0)
                context = cairo.Context(surface)
                context.set_source_rgb(1, 0, 0)
                context.rectangle(size[0]-1, size[1]-1, 1, 1)
                context.fill()
                changed = BytesIO()
                surface.write_to_png(changed)
                with self.assertRaisesRegex(ValueError, "遮罩外"):
                    redact.compare_pixels(raw.getvalue(), changed.getvalue(), options, size)

    def test_reject_sensitive_content_or_overlapping_targets(self):
        batch = fixture()
        batch["samples"][0]["options"]["large_text"] = True
        with self.assertRaisesRegex(ValueError, "大字号"):
            samples.inspect(batch)
        data = batch["data"]
        with self.assertRaisesRegex(ValueError, "选择器"):
            redact.check_content("file-chooser", data)
        for text in ("/tmp/demo", "Qt 6", "ＧＴＫ", "Kirigami", data["title"]):
            data["preferences"]["path"] = text
            with self.assertRaisesRegex(ValueError, "身份"):
                redact.check_content("settings", data)
        step = dict(step="keyboard", sizePx=[1600, 960], state=dict(objects=dict(nav=dict(rect=[620, 45, 50, 32]))))
        options = dict(layout="modern", rtl=True, scale=2)
        with self.assertRaisesRegex(ValueError, "相交"):
            redact.check_targets(options, step, {"nav"})
        step["state"]["objects"]["nav"]["rect"][1] = 46
        redact.check_targets(options, step, {"nav"})

    def test_legacy_unmasked_deck_fails_before_images_are_opened(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            private = root/"private"
            private.mkdir()
            samples.write(private/"answers.json", dict(version=1, pack="f"*24))
            (private/"answers.sha256").write_text(samples.digest(private/"answers.json"))
            with self.assertRaisesRegex(ValueError, "重建"):
                samples.verify(root)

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
            cairo.ImageSurface(cairo.FORMAT_RGB24, 320, 220).write_to_png(str(png))
            with self.assertRaises(ValueError):
                redact.check_png(png.read_bytes()+b"extra")
            with self.assertRaises(ValueError):
                redact.check_png(png.read_bytes().replace(b"IDAT", b"tEXt"))
            batch = fixture()
            for sample in batch["samples"]:
                folder = root/sample["source"]
                folder.mkdir(parents=True)
                (folder/png.name).write_bytes(png.read_bytes())
                for frame in sample["frames"]:
                    frame["sha256"] = sha256(png.read_bytes()).hexdigest()
            output = root/"pack"
            with patch.object(samples, "collect", return_value=deepcopy(batch)):
                samples.prepare(root, output)
            samples.verify(output)
            public = output/"public"
            html = (public/"index.html").read_text().lower()
            for hint in ("gtk", "qt5", "qt6", "kirigami", "adwaita", "quick", "themebridge",
                         "测试主题", "测试字体", "original.png", "demo-1", "__deck__", "sha256"):
                self.assertNotIn(hint, html)
            images = list(public.glob("*.png"))
            self.assertEqual(len(images), 63)
            self.assertEqual(sum(img.read_bytes() == png.read_bytes() for img in images), 28)
            self.assertTrue(all((output/"private/originals"/img.name).read_bytes() == png.read_bytes()
                                for img in images))
            with patch.object(samples, "collect", return_value=deepcopy(batch)):
                samples.verify(output, root)
            for key in ("plan", "build", "selected"):
                drift = deepcopy(batch)
                drift["matrix"][key] = "changed"
                with patch.object(samples, "collect", return_value=drift), self.assertRaisesRegex(ValueError, "矩阵"):
                    samples.verify(output, root)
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
