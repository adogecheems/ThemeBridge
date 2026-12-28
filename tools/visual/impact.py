# SPDX-License-Identifier: GPL-3.0-or-later
"""复核 TB-42 历史对照，逐场景和框架检查单字段改动影响的控件与状态。"""
import argparse
from itertools import product
import json
from pathlib import Path
import re
import sys

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from themebridge.capabilities import FRAMEWORKS
from themebridge.catalog import ACCENTS
from themebridge.engines import REGISTRY
from tools.visual import compare
from tools.visual.cases import GROUPS, check_kirigami, scenarios

STYLES = {scene.name: scene.style for scene in scenarios(GROUPS)}
OTHER_KINDS = ("native", "official", "canvas", "variant", "preview", "equivalent", "distinct")


def expected_frames(framework):
    # TB-72 按框架扩充了常规场景。旧采集器只有一份公共清单。
    if hasattr(compare, "frames"):
        return compare.frames(framework, False)
    return compare.FRAMES


def check_probe(probe, case, framework):
    """只接受常规配色且没有回退的实际控件。"""
    folder = f"{case}/{framework}"
    if not isinstance(probe, dict) or probe.get("highContrast") is not False:
        raise ValueError(f"{folder} 缺少常规配色的探针结果")
    accent, scheme, _, scene = case.split("/")
    dark = scheme == "dark"
    if framework in ("gtk3", "gtk4", "adw", "libadwaita") and probe.get("dark") is not dark:
        raise ValueError(f"{folder} 缺少明暗信息或与场景不符")
    if framework in ("gtk3", "gtk4"):
        if probe.get("css") != "ok":
            raise ValueError(f"{folder} 样式表未通过检查")
        if framework == "gtk4":
            return
        theme = probe.get("theme")
    elif framework in ("adw", "libadwaita"):
        if not isinstance(probe.get("accent"), str) or not probe["accent"].strip():
            raise ValueError(f"{folder} 缺少强调色")
        if framework == "adw":
            if "overlay" in probe:
                raise ValueError(f"{folder} 原生参考不应加载叠加样式")
            return
        theme = probe.get("overlay")
        rules = probe.get("overlayRules")
        if type(rules) is not int or rules < 0:
            raise ValueError(f"{folder} 缺少有效的 overlayRules")
        # 隔离应用通过用户 gtk.css 的统一入口加载，预览直接加载所选配色。
        if scene.startswith("applied-"):
            accent, dark = "blue", False
    else:
        if framework == "kirigami":
            try:
                check_kirigami(probe)
            except ValueError as exc:
                raise ValueError(f"{folder} {exc}") from exc
        style = probe.get("styleId")
        if (not isinstance(style, str) or not style.strip() or probe.get("fallbackReason") != ""
                or probe.get("validationField", "") != "" or probe.get("drawingFallbackReason", "") != ""):
            raise ValueError(f"{folder} 缺少样式标识或出现回退")
        if probe.get("requestedTheme") != style or STYLES.get(scene.removeprefix("applied-"), style) != style:
            raise ValueError(f"{folder} 主题变体与场景不符")
        return
    suffix = f"-{accent}" + ("-dark" if dark else "")
    if not isinstance(theme, str) or not theme.startswith("ThemeBridge-") or not theme.endswith(suffix):
        raise ValueError(f"{folder} 缺少匹配的主题名或 overlay")
    style = STYLES.get(scene.removeprefix("applied-"), probe.get("styleId"))
    if style:
        prefix = "" if style == "enhanced" else f"-{style}"
        if theme != f"ThemeBridge{prefix}{suffix}" or probe.get("styleId", style) != style:
            raise ValueError(f"{folder} 主题变体与场景不符")


def baseline_pixels(row, tolerance, scale):
    case, framework = row["case"], row["framework"]
    control, state = row.get("control"), row.get("state")
    path = f"{case}/{framework}/{control}-{state}.png"
    if ((control, state) not in expected_frames(framework)
            or row.get("actual") != path or row.get("reference") != f"baseline/{path}"):
        raise ValueError(f"{path} 未知控件状态或历史对照路径不符")
    changed, total, delta = row.get("changed"), row.get("pixels"), row.get("maxDelta")
    threshold = row.get("tolerance", tolerance)
    # TB-42 将所有历史差异标记为失败。先核对原始计数，再按字段预期判定。
    if (not all(type(value) is int for value in (changed, total, delta, threshold))
            or total != 256 * 72 * scale ** 2 or not 0 <= changed <= total
            or threshold != tolerance or not 0 <= delta <= 255 or (delta > tolerance) != (changed > 0)
            or row.get("failed") is not (changed > 0)):
        raise ValueError(f"{path} 历史对照的像素统计或判定无效")
    return changed


def history(report, cases, frameworks):
    """按声明的范围收集历史对照，不能从剩下的有效行反推应测范围。"""
    if not isinstance(report, dict) or report.get("errors") != []:
        raise ValueError("报告无效或包含采集错误")
    if report.get("normalOnly", False) is not False:
        raise ValueError("仅采集常态无法检查其他交互状态")
    if not all(isinstance(report.get(k), str) and report[k].strip() for k in ("commit", "baselineCommit")):
        raise ValueError("缺少本次或历史基线的提交记录")
    rows, probes, tolerance = report.get("comparisons"), report.get("probes"), report.get("tolerance")
    if (not isinstance(rows, list) or not rows or not isinstance(probes, dict)
            or type(tolerance) is not int or not 0 <= tolerance < 255):
        raise ValueError("缺少对照、探针信息或有效的通道容差")

    groups = set(product(cases, frameworks))
    scales = {}
    for case in cases:
        match = re.fullmatch(r"[a-z0-9-]+/(light|dark)/([12])x/[a-z0-9-]+", case)
        if not match or case.split("/", 1)[0] not in ACCENTS:
            raise ValueError(f"无效场景 {case}")
        scales[case] = int(match[2])
        # 同配色的变体共用原生参考。TB-42 将其放在 enhanced 下，TB-72 单列 native。
        for name in ("native", "enhanced"):
            native = f"{case.rsplit('/', 1)[0]}/{name}"
            scales[native] = scales[case]
            if f"{native}/adw" in probes:
                groups.add((native, "adw"))

    counts = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("无效对照记录")
        if row.get("kind") != "baseline":
            if row.get("kind") not in OTHER_KINDS or row.get("failed") is not False:
                raise ValueError(f"其他对照无效或失败，{row.get('actual')}")
            continue
        case, framework = row.get("case"), row.get("framework")
        if not isinstance(case, str) or framework not in (*FRAMEWORKS, "adw"):
            raise ValueError("历史对照缺少场景或框架无效")
        if framework == "adw" and case in scales:
            groups.add((case, framework))
        if (case, framework) not in groups:
            continue
        changed = baseline_pixels(row, tolerance, scales[case])
        key = case, framework, row["control"], row["state"]
        if key in counts:
            raise ValueError(f"历史对照重复 {row['actual']}")
        counts[key] = changed

    return groups, counts


def check_impact(report, cases, frameworks=None, control="button", state=None):
    """返回目标变化和失败项。缺测、采集异常及无效记录抛出 ValueError。"""
    if frameworks is None:
        # 使用采集时的安装记录，不能因结果漏了一组就缩减检查范围。
        absent = report.get("uninstalledFrameworks", []) if isinstance(report, dict) else []
        optional = tuple(key for key, target in REGISTRY.items() if target.optional)
        if not isinstance(absent, list) or any(key not in optional for key in absent):
            raise ValueError("未安装框架记录无效")
        frameworks = [key for key in FRAMEWORKS if key not in absent]
    cases, frameworks = tuple(cases), tuple(frameworks)
    if not cases or not frameworks or any(key not in FRAMEWORKS for key in frameworks):
        raise ValueError("请指定场景和实际应用主题的框架，原生 adw 仅作参考")
    required = (control, "normal" if state is None else state)
    for framework in frameworks:
        if required not in expected_frames(framework):
            raise ValueError(f"{framework} 未知目标控件或状态 {required}")
    groups, counts = history(report, cases, frameworks)
    probes = report["probes"]
    changes, failures = [], []
    for case, framework in sorted(groups):
        folder = f"{case}/{framework}"
        check_probe(probes.get(folder), case, framework)
        for widget, frame in expected_frames(framework):
            key = case, framework, widget, frame
            name = f"{folder}/{widget}-{frame}"
            if key not in counts:
                raise ValueError(f"缺少历史对照 {name}")
            allowed = framework != "adw" and widget == control and (state is None or frame == state)
            if pixels := counts[key]:
                if allowed:
                    changes.append(f"目标变化 {name}，{pixels} 像素")
                else:
                    failures.append(f"无关变化 {name}，{pixels} 像素")
            elif allowed and (widget, frame) == required:
                failures.append(f"目标未生效 {name}")
    return changes, failures


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="带 --baseline 的 results.json")
    parser.add_argument("--case", nargs="+", required=True, help="完整场景名，可多选，如 teal/light/1x/enhanced")
    parser.add_argument("--framework", nargs="+", choices=FRAMEWORKS, help="默认检查七个框架，跳过报告列为未安装的可选框架")
    parser.add_argument("--control", default="button", help="目标控件，默认普通按钮 button")
    parser.add_argument("--state", help="只允许该状态变化，省略时要求常态变化并允许该控件其他状态变化")
    args = parser.parse_args(argv)
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        changes, failures = check_impact(report, args.case, args.framework, args.control, args.state)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    for line in changes:
        print(line)
    for line in failures:
        print(line, file=sys.stderr)
    print(f"目标变化 {len(changes)} 帧，失败 {len(failures)} 项")
    return int(bool(failures))


if __name__ == "__main__":
    sys.exit(main())
