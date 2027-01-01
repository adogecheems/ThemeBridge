# SPDX-License-Identifier: GPL-3.0-or-later
"""为隔离实窗生成一份已确定排列、颜色和所有状态的导航参数。"""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from themebridge.definition import resolve_theme
from themebridge.navigation import ORIENTATIONS
from themebridge.navigation_states import STATES, evaluate
from themebridge.packages import LIMIT
from themebridge.rules import ACCENTS, MODES, parse_json

ROOT = Path(__file__).resolve().parents[2]
VARIABLE = "THEMEBRIDGE_NAVIGATION"


def read_theme(theme):
    with Path(theme).open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("主题配置不能超过 64 KiB")
    return parse_json(raw.decode("utf-8-sig"))


def profile(theme, variant="standard", *, mode="light", accent="blue", high_contrast=False):
    tokens = parse_json((ROOT / "tokens.json").read_text(encoding="utf-8"))
    variants = resolve_theme(theme, tokens)
    if variant not in variants:
        raise ValueError(f"未定义变体 {variant!r}")
    selected = variants[variant]
    navigation = selected.get("controls", {}).get("navigation")
    if not navigation:
        raise ValueError(f"变体 {variant!r} 未声明 controls.navigation")
    if accent not in tokens["accents"]:
        raise ValueError(f"未定义强调色 {accent!r}")
    result = {"version": 1}
    for orientation in ORIENTATIONS:
        row = navigation[orientation]
        states = {state: evaluate(row, selected, tokens["accents"][accent], state,
                                  mode=mode, high_contrast=high_contrast)["values"]
                  for state in STATES}
        result[orientation] = {"values": row["values"], "states": states}
    return result


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def runtime(options):
    """所有后端消费相同字节，原生参照和日常预览不进入该路径。"""
    if options["native"]:
        raise ValueError("原生参照不能载入导航规则")
    data = options["navigation"]
    mode = "dark" if options["scheme"] == "prefer-dark" else "light"
    compiled = profile(data["theme"], data["variant"], mode=mode, accent=options["accent"],
                       high_contrast=options["high_contrast"])
    payload = encode(compiled)
    return payload, sha256(payload.encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("theme", type=Path)
    parser.add_argument("--variant", default="standard")
    parser.add_argument("--accent", choices=ACCENTS, default="blue")
    parser.add_argument("--mode", choices=MODES, default="light")
    parser.add_argument("--high-contrast", action="store_true")
    try:
        args = parser.parse_args()
        args.theme = read_theme(args.theme)
        print(encode(profile(**vars(args))))
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
