# SPDX-License-Identifier: GPL-3.0-or-later
"""Theme definition and identity. No GUI, GNOME session or build-time dependencies."""
from copy import deepcopy
from itertools import product
from pathlib import Path

from .packages import register_file
from .rules import ACCENTS, COLORS, NUMBERS, VERSION, parse_json, validate_tokens

METRICS = tuple(NUMBERS["metrics"])
MIX = tuple(NUMBERS["mix"])
IMPORT_MARKER = f".themebridge-import-v{VERSION}"


class Catalog:
    """Resolve sparse overrides once. The enhanced ID keeps the original GTK names."""
    default = "standard"

    def __init__(self, tokens):
        validate_tokens(tokens)
        self.tokens = deepcopy(tokens)
        self.styles = {}
        self.profiles = {}
        self.families = {}
        self._index = {}

    def add_styles(self, theme_id, family, resolved, prefix="", *, builtin=False):
        """先检查全部标识，再一起公布变体及独立的部署参数。"""
        if family in self.families:
            raise ValueError(f"主题名称已存在 “{family}”")
        styles, variants, profiles = {}, {}, {}
        for variant, item in resolved.items():
            key = prefix + variant
            if builtin and (key == "user" or key.startswith("user-")):
                raise ValueError(f"variants.{variant} 内置风格不能使用个人主题的 user- 前缀")
            if key in self.styles:
                raise ValueError(f"variants.{variant} 风格标识已存在 {key}")
            title = item["name"]
            variants[key] = title
            styles[key] = dict(theme_id=theme_id, variant_id=variant,
                               family=family, variant=title, name=f"{family} {title}",
                               description=item.get("description", title))
            profiles[key] = dict(version=VERSION, style=key)
            profiles[key].update((k, v) for k, v in item.items() if k not in ("name", "description"))
        self.styles.update(styles)
        self.families[family] = variants
        self.profiles.update(profiles)
        for style, accent, dark in product(styles, ACCENTS, (False, True)):
            self._index[self.theme_name(accent, dark, style)] = (style, accent, dark)
        self.themes = tuple(self._index)
        return next(iter(styles))

    def refresh(self, catalog):
        """Keep references held by an open library and its preview worker valid."""
        self.styles.clear()
        self.styles.update(catalog.styles)
        self.families = catalog.families
        self.profiles = catalog.profiles
        self._index = catalog._index
        self.themes = catalog.themes

    def selection(self, style):
        """按注册时的原始标识生成独立快照，不拆分可能含连字符的命令行标识。"""
        item = self.styles[style]
        return dict(theme=item["theme_id"], variant=item["variant_id"], style=style,
                    profile=deepcopy(self.profiles[style]))

    def resolve(self, style=default):
        if style not in self.styles:
            raise ValueError(f"未知风格 {style!r}")
        profile = self.profiles[style]
        return deepcopy(dict(accents=self.tokens["accents"], metrics=profile["metrics"], mix=profile["mix"]))

    def theme_name(self, accent, dark, style=default):
        if style not in self.styles or accent not in ACCENTS or type(dark) is not bool:
            raise ValueError(f"无效的主题组合 {style!r}, {accent!r}, {dark!r}")
        # 已部署的主题名随变体标识保持稳定，不能随默认选择重排。
        prefix = "" if style == "enhanced" else f"{style}-"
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
    tokens = parse_json((root / "tokens.json").read_text(encoding="utf-8"))
    catalog = Catalog(tokens)
    for path in builtin_files(root):
        try:
            register_file(catalog, path, builtin=True)
        except (OSError, ValueError) as exc:
            raise ValueError(f"内置主题 {path.name} 无效，{exc}") from exc
    if catalog.default not in catalog.styles:
        raise ValueError(f"内置主题缺少默认变体 {catalog.default}")
    return catalog
