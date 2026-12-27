#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""从标准输入检查版本 2 主题草稿，输出继承后的参数，不导入主题。"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from themebridge.packages import LIMIT
from themebridge.rules import parse_json
from tools.theme_definition import resolve_theme


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     epilog="示例  %(prog)s < tests/fixtures/lakeside.tbtheme")
    parser.add_argument("--variant", help="只输出指定变体，仍校验整份主题")
    args = parser.parse_args()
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
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        print("请检查输入是否为有效的 UTF-8 JSON", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print(json.dumps(variants, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
