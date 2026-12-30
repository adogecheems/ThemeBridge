# SPDX-License-Identifier: GPL-3.0-or-later
"""按共享清单列出适用状态。既有覆盖表只用于选择缺项。"""
from collections import defaultdict
from fnmatch import fnmatchcase
from hashlib import sha256
from itertools import product

from ..replay.session import WORKSPACE, fingerprint
from ..review import Coverage
from ..spec.validate import load_manifest, read_json, require, unique


def key(row):
    return tuple(row[k] for k in ("framework", "layout", "page", "object"))


def catalog(manifest):
    coverage = Coverage(manifest)
    for framework, layout, page in product(manifest["frameworks"], manifest["layouts"], manifest["pages"]):
        coverage.plan(dict(framework=framework, layout=layout, page=page, native=False))
    return {key(r): r for r in coverage.rows()}


def batches(rows, size):
    require(type(size) is int and 1 <= size <= 24, "每批对象数应在 1 至 24 之间")
    grouped = defaultdict(list)
    for row in rows:
        framework, layout, section, name = key(row)
        # 布局对象只计划一次。首选项对话框从传输页点击进入，保留关闭后的原控件。
        page = "transfers" if section == "layout" else section
        grouped[framework, layout, page].append(row)
    result = []
    for (framework, layout, page), targets in grouped.items():
        for start in range(0, len(targets), size):
            result.append(dict(framework=framework, layout=layout, page=page, targets=targets[start:start+size]))
    return result


def make(*, framework=None, layout=None, page=None, objects=(), states=(), missing=None, size=8,
         style="soft", accent="blue", scheme="default", scale=1, rtl=False, animations=False):
    manifest = load_manifest()
    available = catalog(manifest)
    selected = {}
    if missing:
        for item in read_json(missing):
            name = key(item)
            require(name in available and name not in selected, str(name), "覆盖表有重复或未知对象")
            flags = item["missing"]
            require(unique(flags, str(name), empty=True) <= set(available[name]["missing"]), str(name), "覆盖表状态不符")
            selected[name] = flags
    rows = []
    for name, item in available.items():
        if any(want and actual != want for actual, want in zip(name, (framework, layout, page))):
            continue
        if objects and not any(fnmatchcase(name[-1], pat) for pat in objects):
            continue
        flags = [flag for flag in item["missing"] if (not states or flag in states)
                 and (not missing or flag in selected.get(name, []))]
        if flags:
            rows.append(dict(zip(("framework", "layout", "page", "object"), name), states=flags))
    require(rows, "筛选没有匹配的适用状态")
    options = dict(style=style, accent=accent, scheme=scheme, scale=scale, rtl=rtl, animations=animations,
                   native=False, high_contrast=False, large_text=False, sizes=False, scenario="page")
    return dict(version=1, spec=fingerprint(WORKSPACE/"spec"), options=options, batchSize=size,
                missingSha256=sha256(missing.read_bytes()).hexdigest() if missing else None,
                batches=batches(rows, size))


def check(plan):
    manifest = load_manifest()
    require(plan["version"] == 1 and plan["spec"] == fingerprint(WORKSPACE/"spec"), "计划与当前规范不一致")
    options = plan["options"]
    for field in ("scale", "style", "accent", "scheme"):
        require(options[field] in manifest["environment"][field+"s"], field)
    require(type(options["scale"]) is int and all(type(options[k]) is bool for k in
            ("native", "large_text", "high_contrast", "sizes", "rtl", "animations")), "环境参数类型错误")
    require(not any(options[f] for f in ("native", "large_text", "high_contrast", "sizes"))
            and options["scenario"] == "page", "只接受受管页面")
    available = catalog(manifest)
    rows = [r for b in plan["batches"] for r in b["targets"]]
    require(rows and len({key(r) for r in rows}) == len(rows), "计划为空或目标重复")
    for row in rows:
        require(unique(row["states"], str(key(row))) <= set(available[key(row)]["missing"]), "未知状态")
    require(plan["batches"] == batches(rows, plan["batchSize"]), "批次与计划不符")
    return available


def options(plan, batch):
    return dict(plan["options"], **{k: batch[k] for k in ("framework", "layout", "page")})
