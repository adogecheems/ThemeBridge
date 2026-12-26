# SPDX-License-Identifier: GPL-3.0-or-later
"""Theme definition and identity. No GUI, GNOME session or build-time dependencies."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import re

ACCENTS = "blue teal green yellow orange red pink purple slate".split()
COLORS = ("fill", "light", "dark")
METRICS = ("radius", "cardRadius", "controlHeight", "barHeight")
MIX = ("surface", "hover", "selected", "selectedHover", "selectedText")
IMPORT_MARKER = ".themebridge-import-v1"


def keys(data, names, section):
    if not isinstance(data, dict) or set(data) != set(names):
        raise ValueError(f"{section} 字段应为 {', '.join(names)}")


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

    def __init__(self, tokens, styles):
        validate_tokens(tokens)
        if not isinstance(styles, dict) or self.default not in styles:
            raise ValueError(f"styles.json 缺少默认主题 {self.default}")
        self.tokens = deepcopy(tokens)
        self.styles = {}
        self.profiles = {}
        self._resolved = {}
        self.families = {}
        self._index = {}
        self.add_styles(styles)

    def add_styles(self, styles, palette=None):
        """Validate the entire family before making any variant visible."""
        families = {}
        resolved = {}
        for key, item in styles.items():
            if not isinstance(key, str) or not re.fullmatch("[a-z][a-z0-9]*(-[a-z0-9]+)*", key):
                raise ValueError(f"无效的风格标识 {key!r}")
            if key in self.styles:
                raise ValueError(f"风格标识已存在 {key}")
            if not isinstance(item, dict):
                raise ValueError(f"{key} 应为对象")
            # These two display fields do not change stable engine identifiers.
            keys({k: v for k, v in item.items() if k not in ("family", "variant")},
                 ("name", "description", "metrics", "mix"), key)
            for label in ("name", "description", "family", "variant"):
                if label not in item:
                    continue
                if not isinstance(item[label], str) or not item[label].strip():
                    raise ValueError(f"{key}.{label} 不能为空")
            family = item.get("family", "其他主题")
            if family in self.families:
                raise ValueError(f"主题名称已存在 “{family}”")
            variants = families.setdefault(family, {})
            title = item.get("variant", item["name"])
            if title in variants.values():
                raise ValueError(f"{key} 在该主题下存在同名变体 {title}")
            variants[key] = title
            values = deepcopy(self.tokens)
            for group in ("metrics", "mix"):
                if not isinstance(item[group], dict):
                    raise ValueError(f"{key}.{group} 应为对象")
                values[group].update(item[group])
            validate_tokens(values)
            resolved[key] = values
        self.styles.update(deepcopy(styles))
        self.families.update(families)
        self._resolved.update(resolved)
        if palette is not None:
            for key, values in resolved.items():
                self.profiles[key] = dict(style=key, metrics=values["metrics"], mix=values["mix"],
                                          palette=palette)
        for style, accent, dark in product(styles, ACCENTS, (False, True)):
            self._index[self.theme_name(accent, dark, style)] = (style, accent, dark)
        self.themes = tuple(self._index)

    def refresh(self, catalog):
        """Keep references held by an open library and its preview worker valid."""
        self.styles.clear()
        self.styles.update(catalog.styles)
        self.families = catalog.families
        self._resolved = catalog._resolved
        self.profiles = catalog.profiles
        self._index = catalog._index
        self.themes = catalog.themes

    def resolve(self, style=default):
        if style not in self.styles:
            raise ValueError(f"未知风格 {style!r}")
        return deepcopy(self._resolved[style])

    def theme_name(self, accent, dark, style=default):
        if style not in self.styles or accent not in ACCENTS or type(dark) is not bool:
            raise ValueError(f"无效的主题组合 {style!r}, {accent!r}, {dark!r}")
        prefix = "" if style == self.default else f"{style}-"
        return f"ThemeBridge-{prefix}{accent}" + ("-dark" if dark else "")

    def identify(self, gtk_theme):
        """Return (style, accent, dark) or None for an unowned GTK theme."""
        return self._index.get(gtk_theme)

    def family_of(self, style):
        return self.styles[style].get("family", "其他主题")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"主题定义包含重复字段 {key}")
        result[key] = value
    return result


def load_catalog(root):
    def load(name):
        return json.loads((Path(root) / name).read_text(encoding="utf-8"), object_pairs_hook=_unique)
    return Catalog(load("tokens.json"), load("styles.json"))
