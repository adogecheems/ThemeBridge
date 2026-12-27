# SPDX-License-Identifier: GPL-3.0-or-later
"""验证湖畔改色对照的色值、覆盖范围与恢复判定，不连接桌面。"""
from pathlib import Path
import unittest
from unittest.mock import patch

import cairo

from tools.visual import buttons
from tools.visual.compare import frames


def reports():
    data = dict(commit="123", deployments=[], errors=[], probes={}, colors={}, comparisons=[])
    for case in ("light/1x/lakeside", "light/1x/lakeside-contrast", "dark/1x/lakeside"):
        case = "teal/" + case
        data["deployments"].append(case)
        for prefix in ("", "applied-"):
            name = case.replace("/lakeside", "/" + prefix + "lakeside")
            for framework in buttons.FRAMEWORKS:
                data["probes"][f"{name}/{framework}"] = {"geometry": {"button": [112, 34]}}
                for control, state in frames(framework, False):
                    for kind in (("baseline", "preview") if prefix else ("baseline",)):
                        data["comparisons"].append(dict(case=name, framework=framework, kind=kind, failed=False,
                                                        control=control, state=state, actual=f"{name}/{framework}",
                                                        reference=kind))
    before = dict(commit=data["commit"], probes=dict(data["probes"]))
    return data, before


class ButtonChecks(unittest.TestCase):
    def test_sample_fill_excludes_center_label_at_both_scales(self):
        for scale in (1, 2):
            image = cairo.ImageSurface(cairo.FORMAT_RGB24, 256 * scale, 72 * scale)
            pixels = image.get_data().cast("I")
            for y in range(20 * scale, 52 * scale):
                for x in range(74 * scale, 182 * scale):
                    pixels[y * image.get_width() + x] = 0x101a1b
                pixels[y * image.get_width() + 128 * scale] = 0xffffff
            self.assertEqual(buttons.button_colors(image, scale), ["#101a1b"])
            pixels[36 * scale * image.get_width() + 156 * scale] += 1
            self.assertEqual(buttons.button_colors(image, scale), ["#101a1b", "#101a1c"])

    def verify(self, data, before, expected="#102030"):
        with (patch.object(buttons, "read_image"), patch.object(buttons, "button_colors", return_value=["#102030"])):
            buttons.check_stage(Path(), data, "light", "restored", (1,), dict(light=expected, dark="#102030"), before)
        return data["errors"]

    def test_full_restoration_requires_colors_dimensions_and_deployments(self):
        self.assertEqual(self.verify(*reports()), [])
        self.assertIn("普通按钮底色", self.verify(*reports(), expected="#102031")[0])
        data, before = reports()
        data["probes"]["teal/light/1x/lakeside/gtk3"] = {"geometry": {"button": [111, 34]}}
        self.assertIn("尺寸", self.verify(data, before)[0])
        data, before = reports()
        data["deployments"].pop()
        self.assertIn("恢复", self.verify(data, before)[0])

    def test_missing_historical_or_preview_frame_cannot_pass(self):
        for kind in ("preview", "baseline"):
            data, before = reports()
            rows = data["comparisons"]
            rows.remove(next(r for r in rows if r["kind"] == kind and r["control"] == "entry"))
            self.assertIn(kind, self.verify(data, before)[0])

    def test_protect_button_in_other_scheme_and_high_contrast(self):
        for target in ("dark/1x/lakeside", "light/1x/lakeside-contrast"):
            data, before = reports()
            row = next(r for r in data["comparisons"] if r["case"] == f"teal/{target}" and r["control"] == "button")
            row["failed"] = True
            self.assertIn(target, self.verify(data, before)[0])
