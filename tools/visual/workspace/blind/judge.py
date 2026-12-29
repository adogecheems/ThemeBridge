# SPDX-License-Identifier: GPL-3.0-or-later
"""两轮均结束后再核对。程序只标出可复查线索，不能代人签署通过。"""
from copy import deepcopy
from itertools import product
import re
import unicodedata

from ..replay.session import FRONTENDS
from ..spec.validate import fields, require
from .samples import LAYOUTS

FAMILIES = {"gtk3": "gtk", "gtk4": "gtk", "libadwaita": "gtk",
            "qt5": "qt", "qt6": "qt", "quick": "qt", "kirigami": "qt"}
ALIASES = {"gtk3.0": "gtk3", "gtk4.0": "gtk4", "adw": "libadwaita", "qt5widgets": "qt5",
           "qt6widgets": "qt6", "qtquick": "quick", "qt6quick": "quick"}


def normal(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text)).casefold()


def structure(data):
    """允许换显示内容，不允许换对象、状态或窗口约束。"""
    result = deepcopy(data)
    for key in ("transfers", "files", "devices", "navigation", "categories"):
        for item in result[key]:
            item.pop("name")
    for key, names in (("preferences", ("path",)), ("editor", ("text", "paper")),
                       ("controls", ("notice", "readonly", "empty", "tooltip"))):
        for name in names:
            result[key].pop(name)
    return result


def check_retest(first, second):
    require(first["previous"] is None and second["previous"] == first["pack"]
            and first["pack"] != second["pack"], "轮次或配对有误")
    require(first["protocol"] == second["protocol"] and first["scenario"] == second["scenario"]
            and first["condition"] == second["condition"], "规程不同")
    require(first["data"] != second["data"] and structure(first["data"]) == structure(second["data"]),
            "复测必须换用新的等价内容")
    seen = {r["run"] for r in first["samples"]}
    hashes = {f["sha256"] for r in first["samples"] for f in r["frames"]}
    before = {(r["options"]["framework"], r["options"]["layout"]): r for r in first["samples"]}
    for sample in second["samples"]:
        opts = sample["options"]
        original = before[opts["framework"], opts["layout"]]
        require(opts == original["options"] and sample["environment"] == original["environment"]
                and dict(original["build"], spec=sample["build"]["spec"]) == sample["build"],
                "复测环境、选项或构建已变化")
        require(sample["run"] not in seen and all(f["sha256"] not in hashes for f in sample["frames"]),
                "复测重复运行或原图")
        for a, b in zip(original["frames"], sample["frames"], strict=True):
            require(all(a[k] == b[k] for k in ("page", "step", "action", "target", "sizePx")),
                    "复测页面、状态、顺序或尺寸不同")
    for layout in LAYOUTS:
        orders = [[r["options"]["framework"] for r in batch["samples"] if r["options"]["layout"] == layout]
                  for batch in (first, second)]
        require(orders[0] != orders[1], "复测请重新乱序")


def review(batch, record):
    fields(record, ("pack", "reviewer", "independent", "demo", "rows"), "记录")
    require(record["pack"] == batch["pack"] and record["independent"] is True and record["demo"] is False,
            "轮次错误，非独立评审或演示记录")
    require(isinstance(record["reviewer"], str) and normal(record["reviewer"]), "评审代号")
    rows = record["rows"]
    require([r["id"] for r in rows] == [s["id"] for s in batch["samples"]], "记录缺项、重复或乱序")
    judgments = []
    for sample, row in zip(batch["samples"], rows):
        fields(row, "id kind guess view control state reason leak seen".split(), "判断")
        require(row["leak"] is False, "身份提示泄露")
        require(all(isinstance(row[k], str) and normal(row[k]) for k in ("control", "state", "reason"))
                and row["view"] in ("整窗", "局部", "操作片段"), "缺少具体依据")
        require(all(type(i) is int for i in row["seen"]) and
                sorted(row["seen"]) == list(range(len(sample["frames"]))), "未查看全部画面")
        require(isinstance(row["guess"], str), "框架名称")
        guess = normal(row["guess"])
        guess = ALIASES.get(guess, guess)
        options = {"framework": FRONTENDS, "family": {"gtk", "qt"}, "unknown": {""}}
        require(guess in options.get(row["kind"], ()), "无法识别名称，请由本人核实记录")
        name = sample["options"]["framework"]
        family = FAMILIES[name]
        # 猜错具体版本仍可能稳定认出同一族。
        judgments.append(dict(row, framework=name, layout=sample["options"]["layout"],
                              exact=guess == name, family=family if FAMILIES.get(guess, guess) == family else None))
    return judgments


def compare(first, second, records):
    check_retest(first, second)
    batches = {b["pack"]: b for b in (first, second)}
    reviews = {k: {} for k in batches}
    for record in records:
        require(record["pack"] in batches, "不属于本次盲测")
        batch = batches[record["pack"]]
        entries = reviews[batch["pack"]]
        reviewer = normal(record["reviewer"])
        require(reviewer not in entries, "评审者重复")
        verdict = review(batch, record)
        require(verdict not in entries.values(), "整份判断完全重复，请核实独立性")
        entries[reviewer] = verdict
    left, right = reviews.values()
    require(len(left) == 2 and left.keys() == right.keys(), "需要相同两名评审者各自完成两轮")
    repeated, candidates = [], []
    for reviewer in sorted(left):
        for a, b in product(left[reviewer], right[reviewer]):
            if not a["family"] or a["family"] != b["family"]:
                continue
            exact = a["exact"] and b["exact"] and a["framework"] == b["framework"]
            hit = dict(reviewer=reviewer, target=a["framework"] if exact else a["family"],
                       first=a["id"], second=b["id"])
            # 同义不同字、跨布局、跨同族版本的线索都保留给人工逐对复核。
            same = all(normal(a[k]) == normal(b[k]) for k in ("control", "state", "reason"))
            (repeated if same else candidates).append(hit)
    differences = first["findings"]["sizeDifferences"] or second["findings"]["sizeDifferences"]
    status = "待验证"
    if repeated and not differences:
        status = "未通过，需复核重复线索"
    return dict(status=status, sizeDifferences=differences, repeated=repeated,
                needsReview=candidates, judgments=reviews,
                note="请人工核实独立性、身份遮挡、等价内容及同义线索。程序不签署通过。")
