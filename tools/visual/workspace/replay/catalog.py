# SPDX-License-Identifier: GPL-3.0-or-later
"""以正常导入和选择流程验证个人主题，复核时仅使用请求及仓库内置定义。"""
from hashlib import sha256
import json

from themebridge.catalog import load_catalog
from themebridge.packages import LIMIT, register
from .session import ROOT


def read_source(path, variant):
    """保存原定义供离线重算，不依赖导入时的文件或桌面目录。"""
    from themebridge.packages import read_theme
    if path.suffix.lower() != ".tbtheme":
        raise ValueError("请选择个人 .tbtheme 文件")
    return dict(theme=read_theme(path), variant=variant or "standard")


def style_key(source):
    if (not isinstance(source, dict) or not isinstance(source.get("theme"), dict)
            or not isinstance(source["theme"].get("id"), str) or not isinstance(source.get("variant"), str)):
        raise ValueError("个人主题或变体无效")
    return f'user-{source["theme"]["id"]}-{source["variant"]}'


def source_bytes(source):
    data = json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    if len(data) > LIMIT:
        raise ValueError("个人主题内容超过 64 KiB")
    return data


def imported_selection(options, catalog=None):
    source = options["catalogSource"]
    if (options["native"] or "navigation" in options or not isinstance(source, dict)
            or set(source) != {"theme", "variant"} or not isinstance(source["theme"], dict)):
        raise ValueError("个人主题需要独立导入，不能叠加原生参照或导航参数")
    source_bytes(source["theme"])
    if catalog is None:
        catalog = load_catalog(ROOT)
        register(catalog, source["theme"])
    style = options["style"]
    item = catalog.styles.get(style)
    if (not item or not style.startswith("user-") or item["theme_id"] != source["theme"]["id"]
            or item["variant_id"] != source["variant"]):
        raise ValueError("已选择风格与请求的个人主题或变体不符")
    return catalog.selection(style)


def manifest(options, catalog=None):
    selection = imported_selection(options, catalog)
    payload = json.dumps(selection, sort_keys=True, separators=(",", ":")).encode()
    return dict(catalogSelection=sha256(payload).hexdigest(),
                catalogSource=sha256(source_bytes(options["catalogSource"]["theme"])).hexdigest())


def install(options, home):
    from themebridge import core

    expected = manifest(options)
    path = home / "input.tbtheme"
    with path.open("xb") as stream:
        stream.write(source_bytes(options["catalogSource"]["theme"]))
    core.import_theme(path)
    core.check_engine(core.BUNDLE, options["style"])
    actual = manifest(options, core.CATALOG)
    if actual != expected:
        raise ValueError("实际导入的主题与请求不符")
    return actual
