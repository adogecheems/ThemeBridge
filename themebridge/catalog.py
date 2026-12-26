# SPDX-License-Identifier: GPL-3.0-or-later
"""Theme definition and identity. No GUI, GNOME session or build-time dependencies."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import re

from .packages import _unique, keys, register_file

ACCENTS = "blue teal green yellow orange red pink purple slate".split()
COLORS = ("fill", "light", "dark")
METRICS = ("radius", "cardRadius", "controlHeight", "barHeight")
MIX = ("surface", "hover", "selected", "selectedHover", "selectedText")
IMPORT_MARKER = ".themebridge-import-v1"


def validate_tokens(data):
    keys(data, ("accents", "metrics", "mix"), "tokens.json")
    keys(data["accents"], ACCENTS, "accents")
    for name, entry in data["accents"].items():
        keys(entry, ("label", *COLORS), name)
        if not isinstance(entry["label"], str) or not entry["label"].strip():
            raise ValueError(f"{name}.label 不能为空")
        for role in COLORS:
            value = entry[role]
            if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                raise ValueError(f"{name}.{role} 应为 #RRGGBB")
    for group, names, lower, upper in (("metrics", METRICS, 1, 256), ("mix", MIX, 0, 100)):
        keys(data[group], names, group)
        for role, number in data[group].items():
            if type(number) is not int or not lower <= number <= upper:
                raise ValueError(f"{group}.{role} 应为 {lower} 到 {upper} 之间的整数")
    m = data["metrics"]
    if not (4 <= m["radius"] <= m["cardRadius"] and
            2 * m["radius"] <= m["controlHeight"] and
            26 <= m["controlHeight"] <= m["barHeight"]):
        raise ValueError("圆角、控件高度或标题栏高度不匹配")


class Catalog:
    """Resolve sparse overrides once. The enhanced ID keeps the original GTK names."""
    default = "enhanced"

    def __init__(self, tokens):
        validate_tokens(tokens)
        self.tokens = deepcopy(tokens)
        self.styles = {}
        self.profiles = {}
        self.families = {}
        self._index = {}

    def add_styles(self, family, styles, palette):
        """Validate the entire family before making any variant visible."""
        if family in self.families:
            raise ValueError(f"主题名称已存在 “{family}”")
        variants = {}
        profiles = {}
        for key, item in styles.items():
            if key in self.styles:
                raise ValueError(f"风格标识已存在 {key}")
            title = item["variant"]
            if title in variants.values():
                raise ValueError(f"{key} 在该主题下存在同名变体 {title}")
            variants[key] = title
            values = deepcopy(self.tokens)
            for group in ("metrics", "mix"):
                if not isinstance(item[group], dict):
                    raise ValueError(f"{key}.{group} 应为对象")
                values[group].update(item[group])
            validate_tokens(values)
            profiles[key] = dict(style=key, metrics=values["metrics"], mix=values["mix"], palette=palette)
            if "drawingStyle" in item:
                profiles[key]["drawingStyle"] = item["drawingStyle"]
            elif key.startswith("user-"):
                # 仅为缺少绘制标识的旧版完整副本恢复原来的搜索框样式。
                for original, base in self.profiles.items():
                    if not original.startswith("user-") and "drawingStyle" in base and all(
                            base[group] == profiles[key][group] for group in ("metrics", "mix", "palette")):
                        profiles[key]["drawingStyle"] = base["drawingStyle"]
                        break
        self.styles.update(deepcopy(styles))
        self.families[family] = variants
        self.profiles.update(deepcopy(profiles))
        for style, accent, dark in product(styles, ACCENTS, (False, True)):
            self._index[self.theme_name(accent, dark, style)] = (style, accent, dark)
        self.themes = tuple(self._index)

    def refresh(self, catalog):
        """Keep references held by an open library and its preview worker valid."""
        self.styles.clear()
        self.styles.update(catalog.styles)
        self.families = catalog.families
        self.profiles = catalog.profiles
        self._index = catalog._index
        self.themes = catalog.themes

    def resolve(self, style=default):
        if style not in self.styles:
            raise ValueError(f"未知风格 {style!r}")
        profile = self.profiles[style]
        return deepcopy(dict(accents=self.tokens["accents"], metrics=profile["metrics"], mix=profile["mix"]))

    def theme_name(self, accent, dark, style=default):
        if style not in self.styles or accent not in ACCENTS or type(dark) is not bool:
            raise ValueError(f"无效的主题组合 {style!r}, {accent!r}, {dark!r}")
        prefix = "" if style == self.default else f"{style}-"
        return f"ThemeBridge-{prefix}{accent}" + ("-dark" if dark else "")

    def identify(self, gtk_theme):
        """Return (style, accent, dark) or None for an unowned GTK theme."""
        return self._index.get(gtk_theme)

    def family_of(self, style):
        return self.styles[style]["family"]


def builtin_files(root):
    return sorted((root / "builtins").glob("*.tbtheme"))


def load_catalog(root):
    """Load only bundled definitions. Invalid built-ins must fail the build."""
    root = Path(root)
    tokens = json.loads((root / "tokens.json").read_text(encoding="utf-8"), object_pairs_hook=_unique)
    catalog = Catalog(tokens)
    for path in builtin_files(root):
        try:
            register_file(catalog, path, builtin=True)
        except (OSError, ValueError) as exc:
            raise ValueError(f"内置主题 {path.name} 无效，{exc}") from exc
    if catalog.default not in catalog.styles:
        raise ValueError(f"内置主题缺少默认变体 {catalog.default}")
    return catalog
