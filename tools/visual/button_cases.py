#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""生成并核对湖畔普通按钮的明暗改色与恢复用例，不导入主题。"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build"
SAMPLE = ROOT / "tests/fixtures/lakeside.tbtheme"
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from themebridge.rules import parse_json
from tools.theme_definition import resolve_theme


def background(variants):
    return variants["water"]["controls"]["button"]["background"]


def make_cases(source, mode, color):
    # 湖水已有浅色覆盖。深色组在三个阶段都保留它。
    before = deepcopy(source)
    background(before["variants"]).pop(mode, None)
    after = deepcopy(before)
    background(after["variants"])[mode] = color
    restored = deepcopy(after)
    del background(restored["variants"])[mode]
    return {"before": before, "after": after, "restored": restored}


def verify_cases(cases, tokens, mode, color):
    field = f"water.controls.button.background.{mode}"
    original = deepcopy(cases["after"])
    added = background(original["variants"]).pop(mode, None)
    if added != color or original != cases["before"]:
        raise ValueError(f"输入应仅新增 variants.{field} = {color}")
    if cases["restored"] != cases["before"]:
        raise ValueError(f"删除 variants.{field} 后未恢复原始输入")

    before = resolve_theme(cases["before"], tokens)
    after = resolve_theme(cases["after"], tokens)
    if background(before)[mode].lower() == color.lower() or background(after).get(mode) != color:
        raise ValueError(f"{field} 改色未生效，预期变为 {color}")
    expected = deepcopy(before)
    background(expected)[mode] = color
    if after != expected:
        raise ValueError(f"除 {field} 外还有其他解析值变化")
    if resolve_theme(cases["restored"], tokens) != before:
        raise ValueError(f"删除 variants.{field} 后未恢复全部解析值")


def generate(output):
    output = output.absolute()
    if (BUILD not in output.parents or output.is_relative_to(BUILD / "bundle")
            or output.resolve() != output):
        raise ValueError("请在本工作树 build/ 下选择独立于主题包的新目录")

    source = parse_json(SAMPLE.read_text(encoding="utf-8"))
    tokens = parse_json((ROOT / "tokens.json").read_text(encoding="utf-8"))
    colors = {"light": background(source["variants"])["light"], "dark": "#604474"}
    groups = {}
    for mode, color in colors.items():
        groups[mode] = make_cases(source, mode, color)
        verify_cases(groups[mode], tokens, mode, color)

    output.mkdir(parents=True)
    for mode, cases in groups.items():
        for stage, theme in cases.items():
            folder = output / mode / stage
            folder.mkdir(parents=True)
            text = json.dumps(theme, ensure_ascii=False, indent=2)
            (folder / SAMPLE.name).write_text(text + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="build/ 下未使用的新目录")
    args = parser.parse_args()
    try:
        generate(args.output)
    except FileExistsError as exc:
        parser.error(f"目录已存在，请改用新目录，{exc.filename}")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"已核对浅色和深色普通按钮的改色与恢复，六份主题见 {args.output}")


if __name__ == "__main__":
    main()
