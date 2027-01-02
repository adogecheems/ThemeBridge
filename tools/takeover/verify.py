# SPDX-License-Identifier: GPL-3.0-or-later
"""根据原计划重算多应用的实窗、实例、入口和恢复结论。"""
from pathlib import Path
import re

import cairo

from themebridge.diagnostics import COMPONENT_LABELS
from .applications import APPS, OBSERVATIONS, command, expected_css, feedback, identify_app, matrix, read_frame
from .contract import digest
from .review import validate_plan


def _frames(folder, row, record):
    _, app, entry, _ = row
    location = folder / "-".join(row)
    shots = ["main", "active"]
    if app == "qbittorrent" and entry == "file":
        shots.append("file")
    for name in shots:
        path = location / (name + ".png")
        if not path.is_file() or digest(path) != record["hashes"][name]:
            raise ValueError(f"{location.name} 缺少实窗或图像已改变")
        if name == "file":
            image = cairo.ImageSurface.create_from_png(str(path))
            if image.get_width() < 500 or image.get_height() < 400:
                raise ValueError("文件关联没有显示添加对话框")
        elif record[name] != read_frame(path, app):
            raise ValueError("实窗记录与取色不符")
    observed = identify_app(app, record["main"])
    changed = feedback(app, record["main"], record["active"])
    if record["observed"] != observed or record["feedback"] is not changed:
        raise ValueError("变体识别或交互证据不符")


def _runtime(request, record, previous, root):
    style, app, entry, mode = (record[k] for k in ("phase", "app", "entry", "mode"))
    loaded = set(record["plugins"]["managed"])
    status = record["status"]
    if style in ("before", "after"):
        if loaded or status != "baseline" or record["requested"] is not None or "component" in record:
            raise ValueError("未接管窗口仍有受管插件或标记为已生效")
        return
    if record["requested"] != style or record["configured"] is not True or record["probe"] != style:
        raise ValueError("部署和探针与本步目标不符")
    component = record.get("component")
    if (not isinstance(component, dict) or (component.get("name"), component.get("effect")) != OBSERVATIONS[app]
            or status not in COMPONENT_LABELS or component.get("status") != status
            or component.get("label") != COMPONENT_LABELS[status] or not component.get("reason")):
        raise ValueError("控件、效果或接管判定与本次操作不符")
    results = {(stage, outcome) for stage, outcome, detail in record["evidence"] if detail}
    if ("instance", "resident" if mode == "resident" else "new") not in results:
        raise ValueError("缺少实例新旧证据")
    env = record["environment"]
    qt = app != "nautilus"
    styles = ("QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE")
    if qt and entry == "terminal" and request["profile"] in ("override", "combined"):
        old = {"libqtadwaita6.so"}
        if app == "kdeconnect-app":
            old.add("libqtadwaitatheme.so")
        if (status != "conflict" or loaded or set(record["plugins"]["old"]) != old
                or ("entry", "conflict") not in results or record["observed"] == style
                or not all(env.get(k) == "QtAdwaita" for k in styles)):
            raise ValueError("旧 QtAdwaita 反例未复现")
        return
    if mode == "resident" and record["observed"] == previous["requested"]:
        if status != "pending" or not record["feedback"] or ("instance", "restart") not in results:
            raise ValueError("旧实例仍采用上一变体，缺少重开提示")
        return
    expected = "unknown" if entry == "run" else "loaded" if mode == "resident" else "effective"
    if record["observed"] != style or not record["feedback"] or status != expected:
        raise ValueError(f"{app} {style} {entry} 实窗未通过，{record.get('reason', '无法确认')}")
    checks = {("entry", "match"), ("config", "match"), ("window", "observed"), ("control", "match")}
    if qt:
        plugins = {"qt6"} if app == "qbittorrent" else {"qt6", "quick", "kirigami"}
        if loaded != plugins or record["plugins"]["old"] or not all(env.get(k) == "ThemeBridgeQt" for k in styles):
            raise ValueError("实际插件或入口样式不符")
        paths = {"QT_PLUGIN_PATH": "qt6"}
        if app == "kdeconnect-app":
            paths["QML_IMPORT_PATH"] = "qml"
        for key, subdir in paths.items():
            if env.get(key, "").split(":")[0] != str(root / "build/bundle/qt" / subdir):
                raise ValueError("实际实例的插件或 QML 搜索路径被抢先")
        checks.update((key, "match") for key in plugins if key != "qt6" or app == "qbittorrent")
    else:
        if record["css"] != expected_css(style) or env.get("GTK_THEME"):
            raise ValueError("缺少受管样式读取或存在强制 GTK 主题")
        folders = env.get("GIO_EXTRA_MODULES", "").split(":")
        modules = str(root / "build/bundle/gtk4/modules")
        if (folders[0] != modules or folders.count(modules) != 1
                or loaded != {"gtk4-module"} or record["plugins"]["old"]):
            raise ValueError("GTK 4 引导目录或控件模块与本次部署不符")
        checks.update({("libadwaita-profile", "match"), ("gtk4-module", "match")})
    if not checks <= results or any(value in ("conflict", "unknown", "restart") for _, value in results):
        raise ValueError("目标进程、资源或交互证据未通过")


def audit_matrix(folder, request, report):
    profile = request["profile"]
    rows = list(matrix(profile, request["styles"], request["apps"], request["entries"]))
    if report.get("error"):
        raise ValueError(f'原采集失败，{report["error"]}')
    if (request["plan"] != rows or report.get("request") != request or not report.get("session")
            or report.get("checking") or report.get("incomplete")
            or not re.fullmatch("[0-9a-f]{64}", request["build"]) or len(report["entries"]) != len(rows)
            or report.get("restored") is not True or not report.get("restore")
            or not report.get("before") or report["before"] != report["after"]):
        raise ValueError("计划不符、未完成或配置未恢复")
    if [step["style"] for step in report["steps"]] != request["styles"]:
        raise ValueError("步骤缺少变体")
    # 工程目录可能在归档后改变，以本次原始生成器输出复核排障命令与路径。
    source = Path(report["steps"][0]["config"]["generated"]["QT_PLUGIN_PATH"].split(":")[0])
    if not source.is_absolute() or source.parts[-4:] != ("build", "bundle", "qt", "qt6"):
        raise ValueError("部署目录不符")
    root = source.parents[3]
    for index, step in enumerate(report["steps"]):
        style, review = step["style"], step["review"]
        validate_plan(review, profile, style, index == 0)
        probe = folder / style / "probe.log"
        if (step["output"]["status"] != "configured" or step["configured"] is not True
                or any(step["output"][k] != review[k] for k in ("operation", "style", "target", "login_changed"))
                or step["gtkTheme"] != review["target"] or step["config"]["entries"] != [step["gtkTheme"]]
                or step["probe"] != style or not probe.is_file() or digest(probe) != step["probeDigest"]):
            raise ValueError("部署、登录顺序或独立检查不完整")
    seen, originals = set(), {}
    previous = None
    for row, item in zip(rows, report["entries"]):
        phase, app, entry, mode = row
        spec = APPS[app]
        identity = tuple(item["instance"])
        if (row != [item[k] for k in ("phase", "app", "entry", "mode")]
                or item["build"] != request["build"] or item["exited"] is not True
                or len(identity) != 2 or not all(type(n) is int and n > 0
                                               for n in (*identity, item["xid"], item["startedAfter"]))
                or item["command"] != command(app, entry, profile, root) or item["desktop"] != spec.desktop
                or item["mime"] != (spec.mime if entry == "file" else None)
                or (spec.service and item.get("serviceActivation") is not (entry != "terminal"))
                or item["busInstance"] != (item["instance"] if spec.service else None)):
            raise ValueError("目标应用、入口或进程不符")
        if mode == "resident":
            if (previous["mode"] != "hold" or previous["instance"] != item["instance"]
                    or previous["xid"] == item["xid"] or identity[1] >= item["startedAfter"]):
                raise ValueError("无法确认原进程关窗后复用")
        elif identity in seen or identity[1] <= item["startedAfter"]:
            raise ValueError("无法确认新实例")
        seen.add(identity)
        _frames(folder, row, item)
        _runtime(request, item, previous, root)
        if phase in ("before", "after"):
            baseline = [item[k] for k in ("environment", "plugins", "main", "active")]
            if phase == "before":
                originals[app, entry] = baseline
            elif originals[app, entry] != baseline:
                raise ValueError(f"{app} {entry} 恢复后实窗或入口不同")
        previous = item
    return report
