#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""从标准输入检查版本 2 主题，输出继承后的参数，不导入主题。"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from themebridge.packages import LIMIT
from themebridge.rules import ACCENTS, MODES, parse_json
from themebridge.navigation import ORIENTATIONS
from themebridge.navigation_report import inspect_navigation
from themebridge.definition import resolve_theme


def _advances(text):
    try:
        values = [int(value) for value in text.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError("请用逗号隔开各段的整数宽度") from None
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     epilog="示例  %(prog)s < tests/fixtures/lakeside.tbtheme")
    parser.add_argument("--variant", help="只输出指定变体，仍校验整份主题")
    parser.add_argument("--navigation", choices=ORIENTATIONS, help="输出设置导航项的尺寸、状态和绘制步骤")
    group = parser.add_argument_group("导航输入", "省略时使用固定量尺，实际输入随结果输出")
    group.add_argument("--width", type=int, help="容器宽度，默认 240")
    group.add_argument("--advances", type=_advances, help="不可拆分的各段宽度，默认 12,12,12,12,12")
    group.add_argument("--line-height", type=int, help="行高，默认 18")
    group.add_argument("--ascent", type=int, help="从行顶到基线，默认 14")
    group.add_argument("--scale", type=float, help="倍率，默认 1")
    group.add_argument("--direction", choices=("ltr", "rtl"), help="文字方向，默认 ltr")
    group.add_argument("--mode", choices=MODES, help="明暗，默认 light")
    group.add_argument("--accent", choices=ACCENTS, help="强调色，默认 blue")
    group.add_argument("--high-contrast", action="store_true", default=None, help="启用高对比度")
    interaction = group.add_mutually_exclusive_group()
    interaction.add_argument("--state", help="指定组合状态，如 selected+focus")
    interaction.add_argument("--events", help="按顺序输入事件，用逗号分隔")
    args = parser.parse_args()
    options = {k: v for k, v in vars(args).items() if k not in ("navigation", "variant") and v is not None}
    if options and not args.navigation:
        parser.error("请先用 --navigation 指定排列")
    if args.events is not None:
        options["events"] = args.events.split(",")
    inputs = dict(width=240, advances=[12] * 5, line_height=18, ascent=14, scale=1,
                  direction="ltr", mode="light", accent="blue", high_contrast=False) | options
    if sys.stdin.isatty():
        parser.error("请用 < 从 .tbtheme 文件读取数据")
    try:
        raw = sys.stdin.buffer.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("主题配置不能超过 64 KiB")
        data = parse_json(raw.decode("utf-8-sig"))
        tokens = parse_json((ROOT / "tokens.json").read_text(encoding="utf-8"))
        variants = resolve_theme(data, tokens)
        if args.variant is not None:
            if args.variant not in variants:
                raise ValueError(f"variants 中找不到变体 {args.variant!r}")
            variants = {args.variant: variants[args.variant]}
        if args.navigation:
            variants = {name: inspect_navigation(data, tokens, name, value,
                                                 orientation=args.navigation, **inputs)
                        for name, value in variants.items()}
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        print("请检查输入是否为有效的 UTF-8 JSON", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        message = str(exc)
        if message.startswith(("缺少字段", "未知字段", "未知部件", "未知导航")):
            message += "。请按主题格式补齐必需字段，删除或更正未知名称"
        print(message, file=sys.stderr)
        return 1
    print(json.dumps(variants, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
