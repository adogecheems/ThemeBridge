# SPDX-License-Identifier: GPL-3.0-or-later
"""在公开 PNG 中固化身份遮罩，逐像素核查原始回放与公开副本。"""
from io import BytesIO
import re
import sys
import unicodedata

import cairo

from ..spec.validate import require

COLOR = 0x82919C


def check_content(scenario, data):
    require(scenario != "file-chooser", "文件选择器可能显示真实路径，不能分发")

    # 复测允许更换显示内容。拒绝已知的身份线索及目录，不能代替分发前看图。
    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, (dict, list)):
            for item in value.values() if isinstance(value, dict) else value:
                yield from strings(item)

    title = "传输与设备管理中心"
    require(data["title"] == title, "标题已变更，需重新检查遮挡范围")
    for value in strings({k: v for k, v in data.items() if k != "title"}):
        text = "".join(unicodedata.normalize("NFKC", value).split()).casefold()
        require(title not in text and not re.search(r"[/\\]|gtk|qt|adwaita|kirigami|quick|themebridge", text),
                "样本内容含路径或身份提示")


def mask(options, size):
    if options["layout"] == "classic":
        return None
    scale = options["scale"]
    width, height = 180 * scale, 46 * scale
    require(type(scale) is int and scale in (1, 2) and type(options["rtl"]) is bool
            and width <= size[0] and height <= size[1], "标题区域超出窗口或倍率不符")
    return [size[0] - width if options["rtl"] else 0, 0, width, height]


def check_targets(options, step, targets):
    bounds = mask(options, step["sizePx"])
    if bounds is None:
        return
    left, _, width, height = bounds
    scale = options["scale"]
    for key in targets:
        obj = step["state"]["objects"].get(key)
        if obj and obj.get("visible", True):
            x, y, w, h = obj["rect"]
            require((x+w)*scale <= left or x*scale >= left+width or (y+h)*scale <= 0 or y*scale >= height,
                    f'{step["step"]} 标题遮罩与被测控件 {key} 相交，不能分发')


def check_png(data):
    """只接收回放输出的像素和必要块，禁止文本、时间、作者等旁路提示。"""
    require(data.startswith(b"\x89PNG\r\n\x1a\n"), "原图格式")
    pos = 8
    while pos + 12 <= len(data):
        code = data[pos+4:pos+8]
        pos += int.from_bytes(data[pos:pos+4], "big") + 12
        require(code in (b"IHDR", b"IDAT", b"bKGD", b"IEND"), "原图含额外元数据")
        if code == b"IEND" and pos == len(data):
            return
    raise ValueError("原图缺少结束标记或另有附加内容")


def decode(data, size):
    check_png(data)
    surface = cairo.ImageSurface.create_from_png(BytesIO(data))
    require(surface.get_format() == cairo.FORMAT_RGB24
            and [surface.get_width(), surface.get_height()] == size, "图像格式或尺寸与回放不符")
    return surface


def publish(data, options, size):
    surface = decode(data, size)
    bounds = mask(options, size)
    if not bounds:
        return data
    context = cairo.Context(surface)
    context.set_source_rgb(*(((COLOR >> shift) & 255) / 255 for shift in (16, 8, 0)))
    context.rectangle(*bounds)
    context.fill()
    result = BytesIO()
    surface.write_to_png(result)
    return result.getvalue()


def compare_pixels(original, public, options, size):
    """独立按 RGB24 行检查。遮罩内必须全为指定色，其余像素一个也不能改。"""
    before, after = decode(original, size), decode(public, size)
    bounds = mask(options, size)
    if not bounds:
        require(original == public, "传统布局原图已变更")
        return
    left, _, width, height = bounds
    stride = before.get_stride()
    source, target = before.get_data(), after.get_data()
    start, end = left * 4, (left + width) * 4
    row = (0xff000000 | COLOR).to_bytes(4, sys.byteorder) * width
    for offset in range(0, height * stride, stride):
        require(target[offset+start:offset+end] == row, "标题遮罩未固化")
        require(source[offset:offset+start] == target[offset:offset+start]
                and source[offset+end:offset+stride] == target[offset+end:offset+stride], "遮罩外像素变化")
    require(source[height*stride:] == target[height*stride:], "遮罩外像素变化")
