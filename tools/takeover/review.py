# SPDX-License-Identifier: GPL-3.0-or-later
"""仅确认本次隔离场景预置的冲突。计划变化或未知写入一律停止。"""
import json
import re

from .contract import ROOT


def validate_plan(review, profile, style, first):
    target = "ThemeBridge-pink" if style == "enhanced" else f"ThemeBridge-{style}-pink"
    expected = first and profile in ("existing", "combined")
    if (review.get("operation") != "apply" or review.get("style") != style
            or review.get("target") != target
            or review.get("needs_confirmation") is not expected
            or review.get("login_changed") is not first or not isinstance(review.get("issues"), list)):
        raise ValueError("预检目标或确认范围与本次隔离计划不同")
    confirmed = set()
    for issue in review["issues"]:
        keys = set(issue["keys"])
        if (not expected or issue["framework"] not in ("qt5", "qt6", "quick", "kirigami")
                or issue["source"] not in ("existing", "session")
                or issue["action"] not in ("confirm", "prepend")
                or not keys or not keys <= {"QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE",
                                            "QT_PLUGIN_PATH", "QML_IMPORT_PATH"}):
            raise ValueError("出现未预设的冲突，停止应用")
        if issue["action"] == "confirm":
            confirmed.update(keys)
    if expected and not {"QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE"} <= confirmed:
        raise ValueError("未检测到预设的旧样式冲突")


def apply_reviewed(run, env, step, profile, first):
    style = step["style"]
    cli = [ROOT / "bin/themebridge", "apply", "--style", style]
    review = json.loads(run(*cli, "--preflight", "--json", env=env))
    token = review.pop("token")
    if not isinstance(token, str) or not re.fullmatch("[0-9a-f]{64}", token):
        raise ValueError("预检未提供有效的确认摘要")
    step["review"] = review
    validate_plan(review, profile, style, first)
    # 只提交一次预检返回的摘要，失败时不尝试另一份计划。
    result = json.loads(run(*cli, "--confirm", token, "--json", env=env))
    if (result.get("status") != "configured"
            or any(result.get(key) != review[key] for key in ("operation", "style", "target", "login_changed"))):
        raise ValueError("提交结果与已确认的计划不同")
    step["output"] = result
