# SPDX-License-Identifier: GPL-3.0-or-later
"""重读真实预览的整窗截图。禁用项的图标和文字各只改一项，未指定区域保持原样。"""
import json
from pathlib import Path
import sys

from PIL import Image, ImageChops

from themebridge.engines import REGISTRY


def verify(folder):
    report = {}
    for key, target in REGISTRY.items():
        if "preview" not in target.actions:
            report[key] = {"status": "无独立预览入口"}
            continue
        images = {}
        for part in ("base", "icon", "text"):
            with Image.open(folder / f"{key}-{part}.png") as image:
                images[part] = image.convert("RGB")
        base = images.pop("base")
        data = report[key] = dict(status="已核对")
        for part, image in images.items():
            if base.size != image.size:
                raise ValueError(f"{key} 窗口尺寸变化")
            delta = ImageChops.difference(base, image)
            area = delta.getbbox()
            if not area:
                raise ValueError(f"{key} {part} 无变化")
            def solid(capture, expected):
                return sum(n for n, color in capture.crop(area).getcolors(image.width * image.height)
                           if color == expected)

            grey = solid(base, (48, 48, 48))
            red = solid(image, (185, 0, 56))
            if grey < 8 or red < 8:
                raise ValueError(f"{key} {part} 未呈现声明的禁用色")
            data[part] = dict(bounds=area, original=grey, solid=red)
        icon, text = (data[k]["bounds"] for k in ("icon", "text"))
        if (icon[2] > text[0] or icon[2] - icon[0] > 24 or text[2] - text[0] <= icon[2] - icon[0]
                or max(icon[1], text[1]) >= min(icon[3], text[3])):
            raise ValueError(f"{key} 变化越过图标或文字区")
    return report


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1])), indent=2, ensure_ascii=False))
