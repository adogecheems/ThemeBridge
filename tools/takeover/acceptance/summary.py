# SPDX-License-Identifier: GPL-3.0-or-later
"""逐组重放离线检查，失败不覆盖已有记录，也不回退到上一次成功。"""
import re

import cairo

from . import ADDITIONAL, FRAMEWORKS, MEDIAWRITER, MODES, NEGATIVE, plan
from .review import read, review
from .run import attempts, records
from ..faults.audit import require

ERRORS = (OSError, ValueError, RuntimeError, TypeError, KeyError, AttributeError, IndexError,
          ImportError, cairo.Error)


def check_manifest(manifest):
    signature = manifest["signature"]
    writer = "mediawriter" in (signature.get("additional") or {})
    require(manifest["plan"] == plan(mediawriter=writer), "联合计划不同，请用原版本复核")
    binaries = signature["binaries"]
    require(re.fullmatch("[0-9a-f]{40}", signature["commit"]) and signature["kernel"]
            and len(binaries) == 8 and all(re.fullmatch("[0-9a-f]{64}", digest) for digest in (
                signature["build"], signature["bundle"], signature["harness"], *binaries.values())),
            "源码、应用或构建身份不完整")
    if extra := signature.get("additional"):
        require(re.fullmatch("[0-9a-f]{64}", extra["harness"]) and extra["sources"]
                and all(re.fullmatch("[0-9a-f]{64}", d) for d in extra["sources"].values()),
                "附加程序或脚本身份不完整")
        if writer:
            sources = extra["mediawriter"]
            require("mediawriter" in sources and all(re.fullmatch("[0-9a-f]{64}", d) for d in sources.values()),
                    "普通 Quick 应用程序身份不完整")
    return signature


def assess(root, group, signature):
    try:
        history = attempts(root, group)
    except ERRORS as error:
        return dict(state="failed", reason=str(error))
    if not history:
        return dict(state="missing", reason="未采集")
    current = history[-1]
    result = dict(attempts=[p.name for p in history], raw=str((current / "raw").relative_to(root)))
    stamp = dict(group=group, signature=signature)
    try:
        require(read(current / "start.json") == stamp, "采集前源码或构建不符")
        end = read(current / "end.json")
        code = end["code"]
        require(type(code) is int and end == stamp | dict(code=code, records=records(current / "raw")),
                "采集结束记录或原始资料已变化")
        details = review(current / "raw", group, signature)
        result.update(details, code=code)
        if group in ADDITIONAL or group in MEDIAWRITER:
            require(not details["conflicts"] and not details["pending"], "附加应用入口仍有冲突或待确认窗口")
        if group in MODES:
            if group in ("full", "rapid"):
                require(details["activationReview"], "旧版桌面资料不能证明服务管理器刷新")
            require(code == 0 and details["status"] == "captured" and not details["conflicts"]
                    and all(row["status"] in ("baseline", "effective", "restored") for row in details["rows"]),
                    "桌面会话存在冲突、待确认项或采集中断")
        require(code == 0, "采集程序未正常结束")
        result["state"] = "reproduced" if group in NEGATIVE else "verified"
    except ERRORS as error:
        result.update(state="failed", reason=str(error) or type(error).__name__)
    return result


def audit(root):
    manifest = read(root / "manifest.json")
    signature = check_manifest(manifest)
    results = {group: assess(root, group, signature) for group in manifest["plan"]["groups"]}
    actual = {name: [] for name in FRAMEWORKS}
    conflicts = []
    gaps = []
    examples = []
    for group, data in results.items():
        if data["state"] in ("failed", "missing"):
            gaps.append(group)
        for issue in data.get("conflicts", []):
            conflicts.append(dict(group=group, detail=issue))
        if data["state"] != "verified":
            continue
        for row in data.get("rows", []):
            if row["role"] == "example" and row["status"] == "effective":
                examples.append(dict(group=group, detail=row))
            if row["role"] == "ordinary" and row.get("status") == "effective":
                key = row["framework"]
                route = [group, row["app"], row["entry"]]
                if route not in actual[key]:
                    actual[key].append(route)
    missing = [framework for framework, rows in actual.items() if not rows]
    pending = manifest["plan"]["pendingRoutes"]
    if set(gaps).intersection(MEDIAWRITER):
        pending = dict(quick=dict(app="mediawriter", reason="两组 Media Writer 尚未全部复核通过"))
    return dict(signature=signature, results=results, incomplete=gaps, conflicts=conflicts,
                pendingRoutes=pending, exampleWindows=examples,
                effectiveRoutes=actual, missingFrameworkWindows=missing, limits=manifest["plan"]["limits"],
                product="未通过" if conflicts else "待验证")
