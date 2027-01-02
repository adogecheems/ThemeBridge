# SPDX-License-Identifier: GPL-3.0-or-later
"""重读原始记录，区分场景复现、独立检查和普通入口生效。"""
import errno
import json
from itertools import product
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from . import (ADDITIONAL, APP_PHASES, EXTRA_APPS, FRAMEWORKS, MEDIAWRITER, MEDIA_APPS, MODES, PHASES, TESTS, additional_plan,
               application_plan, expected_status)
from .login import check_login, private_restore
from ..applications import APPS, ENTRIES, compatible
from ..contract import PROFILES, audit
from ..faults import CASES, MANUAL
from ..faults.audit import audit as audit_faults, require


def read(path):
    return json.loads(path.read_text())


def private_activation(plan, output):
    # X11 实测使用 keyfile 和私有总线，不能把宿主的用户管理器当成测试服务。
    require(plan.get("activation") == output.get("activation") == "unavailable",
            "私有总线不能声称已刷新用户服务管理器")
    if plan["login_changed"]:
        require("完整注销" in output["next_step"], "用户管理器不可用时未提示完整注销")


def check_deployment(folder, step):
    output = step["output"]
    private_activation(step["review"], output)
    actual = output["configured_frameworks"]
    require(len(actual) == len(FRAMEWORKS) and set(actual) == set(FRAMEWORKS)
            and output["issues"] == step["review"]["issues"] and output["next_step"].strip(),
            "提交的配置范围、冲突或下一步不完整")
    config = step["config"]
    require(config["gtk"] == repr(step["gtkTheme"]), "实际 GTK 选择和部署目标不符")
    # 旧覆盖反例中，必须重现独立探针正常而普通终端回退。
    lines = (folder / step["style"] / "probe.log").read_text().splitlines()
    probes = [json.loads(line.split("ThemeBridge:", 1)[1]) for line in lines if "ThemeBridge:" in line]
    require(len(probes) == 1 and probes[0]["loaded"] is True
            and probes[0]["styleId"] == step["style"] and not probes[0]["fallbackReason"]
            and not probes[0]["drawingFallbackReason"], "独立探针原始记录不符")


def application_rows(profile, entries):
    rows = []
    for item in entries:
        phase, entry, mode = (item[key] for key in ("phase", "entry", "mode"))
        require(item["status"] in expected_status(phase, entry, mode, profile), "入口判定与预期不符")
        row = {key: item[key] for key in ("phase", "app", "entry", "mode", "instance",
                                          "requested", "observed", "status")}
        if item["status"] in ("pending", "conflict", "unknown"):
            reason, advice = item.get("reason"), item.get("nextStep")
            require(isinstance(reason, str) and reason.strip() and isinstance(advice, str) and advice.strip(),
                    "旧实例、冲突或排障结果缺少原因或下一步")
            if item["status"] == "pending":
                require("完全退出" in advice and "原入口" in advice, "旧实例未提示完全退出并从原入口重开")
            row.update(reason=reason, nextStep=advice)
        row["framework"] = APPS[item["app"]].framework
        row["role"] = ("diagnostic" if entry == "run" else "resident" if mode == "resident"
                       else "baseline" if phase in ("before", "after") else "ordinary")
        rows.append(row)
    return rows


def applications(folder, profile, signature):
    request = read(folder / "request.json")
    require(request == application_plan(profile) | dict(build=signature["build"]),
            "普通入口构建、应用、变体或计划不同")
    result = audit(folder)
    check_login(result, profile, signature["root"])
    third_party = profile in ("existing", "combined")
    from tools.desktop_session.host import HERE, tree_digest
    from tools.desktop_session.protocol import review_apply
    require(tree_digest(HERE) == signature["harness"], "预检复核脚本与采集时不同")
    for index, step in enumerate(result["steps"]):
        # 两类账号的 Qt 配置相同，沿用客体的逐键确认规则。私有总线不应出现 manager。
        review_apply("existing" if third_party else "fresh", step["style"], step["gtkTheme"],
                     index == 0, step["review"], activation=True)
        check_deployment(folder, step)
    rows = application_rows(profile, result["entries"])
    return dict(rows=rows, restored=result["restored"],
                conflicts=[r for r in rows if r["status"] == "conflict"])


def faults(folder, signature):
    request = read(folder / "request.json")
    require(request == dict(version=1, cases=list(CASES), build=signature["build"], requireScope=True),
            "缺少严格模式、故障场景或同一构建")
    summary = audit_faults(folder, require_scope=True)
    rows = []
    for case, (framework, app) in CASES.items():
        for name in ("apply", "retry", *(["reapply"] if case in MANUAL else [])):
            step = read(folder / case / (name + ".json"))
            if step["result"]["code"] == 0:
                private_activation(step["plan"]["body"], step["result"]["body"])
        private_restore(read(folder / case / "restore.json")["body"])
        failed = read(folder / case / "fault/window.json")
        recovered = read(folder / case / "recovered/window.json")
        rows.append(dict(case=case, framework=framework, app=app, entry="terminal",
                         role="fixture" if case == "gtk3" else "ordinary",
                         repair="fixture" if case in MANUAL else "product",
                         faultInstance=failed["instance"], recoveredInstance=recovered["instance"]))
    return dict(rows=rows, summary=summary)


def additional_rows(entries, profile, apps=EXTRA_APPS):
    rows = []
    for item, expected in zip(entries, additional_plan(profile, apps), strict=True):
        require(all(item[key] == value for key, value in expected.items()) and item["manager"] is None,
                "附加应用入口、会话、账号或框架不符")
        status = item["verdict"]
        require(status in (PHASES[item["phase"]][1], "pending", "conflict")
                and (status != "effective" or item["observed"] == item["style"]),
                "附加窗口阶段或实际变体与判定不符")
        app = item["application"]
        rows.append(dict(account=item["account"], app=app, framework=item["framework"],
                         entry=item["entry"], phase=item["phase"], status=status,
                         instance=[item["pid"], item["ticks"]], image=item["image"],
                         requested=item["style"], observed=item["observed"],
                         role="example" if app == "checklist" else "ordinary"))
    return dict(rows=rows, conflicts=[r for r in rows if r["status"] == "conflict"],
                pending=[r for r in rows if r["status"] == "pending"])


def additional(folder, profile, signature, *, mediawriter=False):
    request = read(folder / "request.json")
    extra = signature.get("additional")
    apps = MEDIA_APPS if mediawriter else EXTRA_APPS
    routes = MEDIA_APPS["mediawriter"][1] if mediawriter else None
    key = "mediawriter" if mediawriter else "sources"
    require(extra and extra.get(key) and request == dict(version=1, profile=profile, apps=list(apps), entries=routes,
            plan=additional_plan(profile, apps), root=signature["root"], build=signature["build"], sources=extra[key]),
            "附加应用、程序摘要、采集路径或完整入口计划不同")
    from tools.desktop_session.host import HERE, tree_digest
    from ..additional import FRAMEWORKS as frameworks, ROUTES, audit as verify
    from ..additional import plan as protocol
    require(tree_digest(HERE) == signature["harness"], "预检复核脚本与采集时不同")
    require(tree_digest(Path(protocol.__file__).parent) == extra["harness"]
            and {app: (frameworks[app], ROUTES[app]) for app in apps} == apps,
            "附加应用复核脚本或入口定义与采集时不同")
    entries = verify(folder, require_activation=True)
    from tools.desktop_session.protocol import review_apply
    result = read(folder / "result.json")
    private_restore(result["restore"])
    for index, step in enumerate(result["steps"]):
        review_apply("existing" if profile == "existing" else "fresh", step["style"], step["review"]["target"],
                     index == 0, step["review"], activation=True)
    return additional_rows(entries, profile, apps)


def session_verify(folder, *, historical=False, apps=False):
    # TB-189 的复核函数会重写 results.json。临时目录只提供原始输入，防止沿用旧汇总。
    from tools.desktop_session.host import HERE, tree_digest, verify
    if not historical:
        require(tree_digest(HERE) == read(folder / "plan.json")["harness"], "本地桌面复核脚本与采集时不同")
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        for path in folder.iterdir():
            if path.name == "results.json":
                continue
            target = work / path.name
            if apps:
                require(not path.is_symlink(), "应用实窗原始证据不能是符号链接")
                if path.suffix == ".png":
                    # 图像复核只接受普通文件。临时目录位于其他文件系统时使用副本。
                    require(path.is_file(), "实窗原图不是普通文件")
                    try:
                        target.hardlink_to(path)
                    except OSError as exc:
                        if exc.errno != errno.EXDEV:
                            raise
                        shutil.copyfile(path, target)
                    continue
            target.symlink_to(path.resolve())
        try:
            return verify(work)
        except ValueError:
            # 快速登录发生窗口冲突时，复核器先写明实测结果，再以异常报告失败。
            if not (work / "results.json").is_file():
                raise
            result = read(work / "results.json")
            if result.get("status") != "failed" or not result.get("conflicts"):
                raise
            return result


def gnome_apps(result, signature):
    require(all(result[key] == signature[key] for key in ("build", "bundle", "harness")),
            "桌面应用记录与联合构建不符")
    expected = {(account, phase, app, entry)
                for account, phase, app, entry in product(("fresh", "existing"), APP_PHASES, APPS, ENTRIES)
                if compatible(app, entry)}
    seen, images, rows = set(), set(), []
    for window in result["windows"]:
        key = tuple(window[k] for k in ("account", "phase", "application", "entry"))
        require(key in expected, "实际桌面入口重复或不适用")
        expected.remove(key)
        account, phase, app, entry = key
        style, verdict = APP_PHASES[phase]
        require(window["style"] == style and window["verdict"] in (verdict, "conflict", "pending"),
                "目标变体或窗口判定不符")
        identity = (window["pid"], window["ticks"])
        require(all(type(n) is int and n > 0 for n in identity) and identity not in seen
                and window["exe"] == app and window["image"] in result["images"]
                and window["image"] not in images
                and re.fullmatch("[0-9a-f]{64}", result["images"][window["image"]])
                and "plugins" in window and "env" in window
                and window["measured"] and window["session"] and window["manager"],
                "目标实例、会话或窗口证据缺失")
        measured = window["measured"]
        require(tuple(measured[k] for k in ("account", "phase", "application", "entry")) == key,
                "取样和窗口的账号、阶段或入口不符")
        observed = measured.get("observed")
        if window["verdict"] == verdict:
            expected_style = style or ("standard" if app == "nautilus" else "native")
            require(observed == expected_style and measured.get("feedback") is True
                    and measured.get("main") and measured.get("active") and not measured.get("reason")
                    and ((app, entry) != ("qbittorrent", "file") or measured.get("dialog")),
                    "实测变体、控件反馈或文件对话框与判定不符")
        seen.add(identity)
        images.add(window["image"])
        rows.append(dict(account=account, phase=phase, app=app, framework=APPS[app].framework, entry=entry,
                         instance=list(identity), status=window["verdict"], requested=style,
                         image=window["image"], role="ordinary", observed=observed,
                         reason=measured.get("reason"), issues=window.get("issues", [])))
    require(not expected, f"缺少 {len(expected)} 个桌面入口窗口")
    return rows


def activation_conflicts(records):
    """用完整重登核实过的管理器环境对照操作后即时读数。快速重登的结论另存。"""
    conflicts = []
    by_phase = {(r["account"], r["phase"]): r for r in records}
    for (user, phase), record in by_phase.items():
        if phase not in ("apply", "active"):
            continue
        first = phase == "apply"
        action = record["apply"]
        expected = by_phase[user, "active"]["userManager"]
        if (action["review"]["style"] != ("soft" if first else "enhanced")
                or action["activation"] != ("refresh" if first else "unchanged")
                or not expected or action["userManager"] != expected):
            conflicts.append(dict(account=user, phase=phase, source="apply.userManager"))
        if not first and record["restore"]["userManager"] != by_phase[user, "restored"]["userManager"]:
            conflicts.append(dict(account=user, phase=phase, source="restore.userManager"))
    return conflicts


def rapid_terminal(records):
    """快速重登后的 status 只能确认终端配置，不能推断真实应用窗口。"""
    summary = []
    for record in records:
        phase = record["phase"]
        if phase not in ("quick-apply", "quick-restore"):
            continue
        expected = "configured" if phase == "quick-apply" else "unknown"
        checks = record["status"]["frameworks"]
        require(set(checks) == set(FRAMEWORKS), "快速重登的终端诊断缺少框架")
        for name, item in checks.items():
            config = item["config"]["status"]
            entry = item["entries"]["terminal"]["status"]
            summary.append(dict(phase=phase, framework=name, config=config, entry=entry,
                                matches=config == entry == expected))
    return summary


def session_archive(folder):
    """只读核对独立的登录专项，不向同版采集目录写入或补充任何组。"""
    from tools.desktop_session.host import HERE, tree_digest
    request = read(folder / "plan.json")
    require(request["mode"] in ("full", "rapid") and request["foreground"] >= 5,
            "单独复核只接受第五版起的完整或快速重登计划")
    require((folder / "results.json").is_file(), "尚未完成注销和汇总，不能计入复核")
    local = tree_digest(HERE)
    data = desktop(folder, request["mode"], request, historical=True)
    return dict(scope="standalone", mode=request["mode"], commit=request["commit"],
                harnessMatch=local == request["harness"], build=request["build"],
                bundle=request["bundle"], **data)


def desktop(folder, mode, signature, *, historical=False):
    request = read(folder / "plan.json")
    require(request["mode"] == mode and request["foreground"] >= 4 and all(
        request[key] == signature[key] for key in ("commit", "bundle", "harness", "kernel")),
        "桌面计划、源码、内核、采集工具或客体构建不符")
    if request["foreground"] >= 5 or "build" in request:
        require(request["build"] == signature["build"], "客体所用普通入口构建摘要不符")
    result = session_verify(folder, historical=historical, apps=mode == "apps")
    require(result["mode"] == mode and result["commit"] == signature["commit"], "客体记录与计划不符")
    activation = request.get("activationReview") is True and request["foreground"] >= 5
    if request["foreground"] >= 5:
        require(result.get("activationReview") is request["activationReview"] and (activation or historical),
                "客体没有核实新版本的服务管理器和预检确认范围")
        require(all(result[key] == signature[key] for key in ("build", "bundle", "harness")),
                "串口返回的程序或构建与采集计划不同")
    require(result["status"] in ("captured", "pending", "failed"), "未知桌面复核状态")
    if mode == "apps":
        require(request["foreground"] >= 5, "应用实窗需要新版本的接管确认记录")
        rows = gnome_apps(result, signature)
        conflicts = [c for c in result["conflicts"] if c.get("verdict") != "pending"]
        pending = [r for r in rows if r["status"] == "pending"]
        for row in rows:
            if row["status"] != "conflict":
                continue
            key = dict(account=row["account"], phase=row["phase"], application=row["app"], entry=row["entry"])
            if not any(key.items() <= item.items() for item in conflicts):
                conflicts.append(dict(key, source="window", image=row["image"]))
        return dict(rows=rows, conflicts=conflicts, pending=pending, status=result["status"])
    probes, rows = [], []
    for i, record in enumerate(result["records"]):
        account, phase = record["account"], record["phase"]
        for check in record.get("checks", []):
            require(set(check["frameworks"]) == set(FRAMEWORKS), "缺少七框架探针")
            probes.append(dict(account=account, style=check["style"], frameworks=list(FRAMEWORKS)))
        if "menu" in record:
            menu = record["menu"]
            image = f"{i:02}-window.png"
            rows.append(dict(account=account, phase=phase, app=menu["exe"], framework="kirigami",
                             entry="menu", instance=[menu["pid"], menu["ticks"]],
                             status=result["colors"][image]["verdict"], image=image, role="device-page"))
    require(len(probes) == (4 if mode == "full" else 2) and rows, "缺少切换检查或目标窗口")
    immediate = activation_conflicts(result["records"]) if activation else []
    diagnostics = rapid_terminal(result["records"]) if activation and mode == "rapid" else []
    if activation and mode == "rapid":
        require(len(diagnostics) == 2 * len(FRAMEWORKS), "快速重登未核实应用和恢复两次终端配置")
        immediate.extend(dict(phase=item["phase"], source="terminal.status", framework=item["framework"])
                         for item in diagnostics if not item["matches"])
    return dict(rows=rows, probes=probes, activationReview=activation, logins=len(result["records"]),
                terminalDiagnostics=diagnostics,
                conflicts=result["conflicts"] + immediate,
                status="failed" if immediate else result["status"])


def review(folder, group, signature):
    if group in PROFILES:
        return applications(folder, group, signature)
    if group in MEDIAWRITER:
        return additional(folder, MEDIAWRITER[group], signature, mediawriter=True)
    if group in ADDITIONAL:
        return additional(folder, ADDITIONAL[group], signature)
    if group == "faults":
        return faults(folder, signature)
    if group in MODES:
        return desktop(folder, group, signature)
    checks = read(folder / "checks.json")
    require(group == "checks" and checks == dict(passed=list(TESTS), count=len(TESTS)),
            "事务、分包或限制测试缺失、跳过或失败")
    return checks
