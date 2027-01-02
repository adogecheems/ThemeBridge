# SPDX-License-Identifier: GPL-3.0-or-later
"""为隔离实窗生成一份已确定排列、颜色和所有状态的导航参数。"""
import argparse
import json
from hashlib import sha256
from pathlib import Path

from themebridge.definition import resolve_theme
from themebridge.navigation_runtime import compile_navigation, compile_settings, layout_for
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


def resolve(theme, variant):
    tokens = parse_json((ROOT / "tokens.json").read_text(encoding="utf-8"))
    variants = resolve_theme(theme, tokens)
    if variant not in variants:
        raise ValueError(f"未定义变体 {variant!r}")
    selected = variants[variant]
    return selected, tokens


def settings_layout(theme, variant):
    selected, _ = resolve(theme, variant)
    return layout_for(selected)


def reference(options):
    """离线计算预期值，不向被测窗口注入参数。"""
    if "catalogSource" in options:
        from .workspace.replay.catalog import imported_selection
        imported_selection(options)
        return options["catalogSource"]
    if "navigation" in options:
        return options["navigation"]
    from themebridge.catalog import load_catalog
    item = load_catalog(ROOT).styles[options["style"]]
    theme = read_theme(ROOT / "builtins" / (item["theme_id"] + ".tbtheme"))
    return dict(theme=theme, variant=item["variant_id"])


def runtime_layout(options):
    if options["native"]:
        raise ValueError("原生参照不能载入表单规则")
    selected, tokens = resolve(**reference(options))
    mode = "dark" if options["scheme"] == "prefer-dark" else "light"
    return compile_settings(selected, tokens["accents"][options["accent"]], mode, options["high_contrast"])


def selection_color(options, layout):
    """普通选中填充使用原强调色。高对比度则以表单的前景与背景配对。"""
    if options["high_contrast"]:
        return layout["paint"]["accent"]
    selected, tokens = resolve(**reference(options))
    mode = "dark" if options["scheme"] == "prefer-dark" else "light"
    return selected["palette"][mode].get("accent", tokens["accents"][options["accent"]]["fill"])


def profile(theme, variant="standard", *, mode="light", accent="blue", high_contrast=False):
    selected, tokens = resolve(theme, variant)
    if "navigation" not in selected.get("controls", {}):
        raise ValueError(f"变体 {variant!r} 未声明 controls.navigation")
    if accent not in tokens["accents"]:
        raise ValueError(f"未定义强调色 {accent!r}")
    return compile_navigation(selected, tokens["accents"][accent], mode, high_contrast)


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def runtime(options):
    """所有后端消费相同字节，原生参照和日常预览不进入该路径。"""
    if options["native"]:
        raise ValueError("原生参照不能载入导航规则")
    data = reference(options)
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
    parser.add_argument("--settings-layout", action="store_true", help="输出同一变体的表单布局与绘制规则")
    try:
        args = parser.parse_args()
        args.theme = read_theme(args.theme)
        if vars(args).pop("settings_layout"):
            selected, tokens = resolve(args.theme, args.variant)
            print(encode(compile_settings(selected, tokens["accents"][args.accent],
                                          args.mode, args.high_contrast)))
        else:
            print(encode(profile(**vars(args))))
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
