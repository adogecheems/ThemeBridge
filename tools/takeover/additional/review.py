# SPDX-License-Identifier: GPL-3.0-or-later
"""只重读归档数据，不需要被测工作树、显示、应用或原始账号。"""
import json
from pathlib import Path
import re

from . import hover
from .images import Region, measure, require
from .plan import PLUGINS, SIZES, command, folder, plan
from .routes import DESKTOP, describe
from ..applications import expected_css
from ..contract import HOME, digest
from ..review import validate_plan

# X11 校验的是固定尺寸下的实际控件，Qt 5 只量时长编辑框。
CONTROLS = {app: area for app, (_, area) in hover.TARGETS.items()}
CONTROLS.update({"qmleasing-qt5": (1105, 22, 1249, 80), "checklist": (15, 85, 84, 149)})
LIBS = {"gtk3": "libgtk-3.so.", "gtk4": "libgtk-4.so.", "qt5": "libQt5Widgets.so.",
        "qt6": "libQt6Widgets.so.", "quick": "libQt6QuickControls2.so."}
TITLES = {"xournalpp": "Unsaved Document - Xournal++", "rygel-preferences": "Rygel Preferences",
          "vlc": "VLC media player", "qmleasing-qt5": "QML Easing Curve Editor", "checklist": "每日清单",
          "mediawriter": "Fedora Media Writer"}
FILE_TITLES = {"xournalpp": "notes.xopp - Xournal++", "vlc": "silence.wav - VLC media player"}


def check_action(app, entry, action):
    expected = FILE_TITLES[app] if entry == "file" else TITLES[app]
    wmclass = {"xournalpp": "com.github.xournalpp.xournalpp", "checklist": "qml6"}.get(app, app)
    before = action["before"]
    require(before == action["after"] and len(before) == 2 and before[0].startswith(f'WM_CLASS(STRING) = "{wmclass}",')
            and before[1] == f'_NET_WM_NAME(UTF8_STRING) = "{expected}"', "取样窗口或实际打开的文档不符")
    if app == "qmleasing-qt5":
        require(action["duration"] == "730", "未能从真实时长编辑框读回输入")
    if app == "checklist":
        for name in ("tasks", "checked", "reset"):
            tasks = action[name]
            require(tasks == [{"name": "abc", "done": name == "checked"}]
                    and type(tasks[0]["done"]) is bool, "清单任务未保存、未勾选或未恢复")


def check_runtime(row, request, generated):
    key, style = row["framework"], row["style"]
    libs = tuple(row["libraries"])
    require(any(lib.startswith(LIBS[key]) for lib in libs), "未见所选框架的控件库")
    if key == "gtk4":
        require(not any(lib.startswith("libadwaita") for lib in libs), "普通 GTK 4 不能由 libadwaita 代替")
    if key == "quick":
        require(not any(lib.startswith("libKF6Kirigami") for lib in libs), "普通 Quick 不能由 Kirigami 代替")
    expected = expected_css(style) if key == "gtk4" and style else []
    require(row["css"] == expected, "GTK 样式读取顺序不完整")
    require(row["env"] == {k: v for k, v in generated.items() if v}, "入口与实际实例环境不同")
    enabled = {key} if style else set()
    if style and row.get("application") == "mediawriter":
        # QApplication 加载 Widgets 样式，首屏的单选和按钮由 Quick Controls 绘制。
        enabled.add("qt6")
    # Qt 5 编辑器可间接加载 GTK 3。其模块不证明 Qt 5 时长框已接管。
    optional = {"gtk3"} if style and key == "qt5" else set()
    require(enabled <= row["plugins"].keys() <= enabled | optional, "受管插件与框架不匹配")
    for plugin, item in row["plugins"].items():
        require(item["path"] == str(Path(request["root"]) / "build/bundle" / PLUGINS[plugin])
                and item["digest"] == request["sources"][plugin] and len(item["identity"]) == 3
                and all(type(i) is int and i >= 0 for i in item["identity"]) and item["identity"][2] > 0,
                "插件身份、位置或摘要不符")


def check_config(report, *, require_activation=False):
    request = report["request"]
    require(report.get("completed") is True and report.get("restore") and report["before"] == report["after"]
            and report["before"]["gtk"] == "'Adwaita'" and not report["before"]["entries"],
            "配置缺失、未完成或未恢复")
    initial = report["before"]["generated"]
    existing = request["profile"] == "existing"
    prior = {"QT_PLUGIN_PATH": f"{HOME}/other tools:{HOME}/plugins", "QML_IMPORT_PATH": f"{HOME}/modules",
             "QT_STYLE_OVERRIDE": "Fusion", "QT_QUICK_CONTROLS_STYLE": "Basic"} if existing else {}
    original = "config/environment.d/80-existing.conf"
    baseline = report["before"]["files"]
    require(initial == prior and set(baseline) == {"config/gtk-4.0/gtk.css"} | ({original} if existing else set())
            and all(re.fullmatch("[0-9a-f]{64}", h) for h in baseline.values()), "原有登录配置不符")
    environments = {"before": initial, "restored": initial}
    require([item["style"] for item in report["steps"]] == ["soft", "enhanced"], "缺少应用或切换步骤")
    for index, step in enumerate(report["steps"]):
        style, review, output, config = (step[key] for key in ("style", "review", "output", "config"))
        validate_plan(review, request["profile"], style, not index)
        if require_activation or "activation" in review or "activation" in output:
            require(review.get("activation") == output.get("activation") == "unavailable"
                    and (not review["login_changed"] or "完整注销" in output["next_step"]),
                    "私有总线会话管理器状态或完整注销提示不符")
        require(output["status"] == "configured" and all(output[k] == review[k]
                for k in ("operation", "style", "target", "login_changed"))
                and output["issues"] == review["issues"] and output["next_step"].strip()
                and len(output["configured_frameworks"]) == 7
                and set(output["configured_frameworks"]) == set(LIBS) | {"libadwaita", "kirigami"},
                "实际配置范围、冲突或后续提示与预检结果不同")
        env = config["generated"]
        files = config["files"]
        require(files.get(original) == baseline.get(original)
                and {"config/autostart/themebridge-sync.desktop", "data/themebridge/.themebridge-integration.json",
                     "config/gtk-4.0/gtk.css"} <= files.keys(), "原登录文件已改变或受管记录缺失")
        bundle = Path(request["root"]) / "build/bundle"
        for name, target in (("QT_PLUGIN_PATH", f"{bundle}/qt/qt6:{bundle}/qt/qt5"),
                             ("QML_IMPORT_PATH", f"{bundle}/qt/qml")):
            require(env[name] == (target + ":" + prior[name] if existing else target),
                    "受管路径顺序或用户原有路径发生变化")
        require(config["gtk"] == repr(review["target"]) and config["entries"] == [review["target"]]
                and not env.get("GTK_THEME") and env["GTK3_MODULES"] == str(bundle / PLUGINS["gtk3"])
                and env.get("GIO_EXTRA_MODULES") == str(bundle / "gtk4/modules")
                and env["QT_STYLE_OVERRIDE"] == env["QT_QUICK_CONTROLS_STYLE"] == "ThemeBridgeQt",
                "登录顺序或受管主题入口不符")
        environments[style] = env
    return environments


def frames(root, row):
    app, entry = row["application"], row["entry"]
    paths = {name: root / folder(row) / (name + ".png") for name in ("main", "active")}
    require(row["image"] == folder(row) + "/main.png"
            and row["hashes"] == {name: digest(path) for name, path in paths.items()}, "原图或摘要不符")
    bounds = [0, 0, *SIZES[app]]
    images = [Region(p, bounds) for p in paths.values()]
    require(all((image.image.get_width(), image.image.get_height()) == SIZES[app] for image in images),
            "窗口尺寸与原计划不同")
    main, active = [measure(path, app, entry, bounds) for path in paths.values()]
    require(main == active, "操作后主窗口或取色发生意外变化")
    if app == "mediawriter":
        from .mediawriter import selection
        pixels = selection(*images, row["action"]["option"], main["style"])
        return dict(main, changedPixels=pixels)
    area = CONTROLS[app]
    pixels = sum(a != b for a, b in zip(*(image.area(*area, 1) for image in images)))
    require(pixels >= hover.MIN_CHANGED, "目标控件没有可辨认的反馈")
    return dict(main, changedPixels=pixels)


def audit(root, *, require_activation=False):
    root = Path(root)
    request = json.loads((root / "request.json").read_text())
    report = json.loads((root / "result.json").read_text())
    rows = plan(request["profile"], request["apps"], request["entries"])
    if "mediawriter" in request["apps"]:
        from .mediawriter import HASHES
        require(all(request["sources"].get(key) == value for key, value in HASHES.items()),
                "第三方 Quick 程序或桌面文件版本不符")
    names = set(PLUGINS) | set(request["apps"]) | {DESKTOP[app] for app in request["apps"] if DESKTOP[app]}
    names.update(name for app, name in (("checklist", "Checklist.qml"), ("vlc", "vlc-qt"),
                                        ("xournalpp", "xournalpp-wrapper")) if app in request["apps"])
    require(request["version"] == 1 and request["plan"] == rows and report["request"] == request
            and re.fullmatch("[a-f0-9]{32}", report["session"]) and Path(request["root"]).is_absolute()
            and len(report["rows"]) == len(rows) and names == request["sources"].keys()
            and all(re.fullmatch("[a-f0-9]{64}", s) for s in (request["build"], *request["sources"].values())),
            "计划、程序、构建或窗口记录缺失")
    environments = check_config(report, require_activation=require_activation)
    seen, originals = set(), {}
    for planned, row in zip(rows, report["rows"]):
        app, entry, phase, style = (planned[k] for k in ("application", "entry", "phase", "style"))
        spec = describe(app, entry, HOME)
        require(all(row[k] == v for k, v in planned.items()) and row["session"] == report["session"]
                and row["manager"] is None and row["build"] == request["build"]
                and row["command"] == command(app, entry, request["root"]) and row["exe"] == spec["exe"]
                and row["desktop"] == spec["appId"] and row["mime"] == spec["mime"],
                "应用或入口与计划不符")
        identity = row["pid"], row["ticks"]
        require(identity not in seen and all(type(n) is int and n > 0 for n in
                (*identity, row["startedAfter"], row["xid"])) and row["ticks"] > row["startedAfter"]
                and row["exited"] is True, "无法确认新进程、窗口或正常退出")
        seen.add(identity)
        check_action(app, entry, row["action"])
        check_runtime(row, request, environments[phase])
        if app in hover.TARGETS:
            row["hoverReview"] = hover.audit(root, row)
        observed = frames(root, row)
        measured = observed["measured"]
        row.update(measured=measured, observed=observed["style"], changedPixels=observed["changedPixels"])
        if phase == "before":
            originals[app, entry] = measured
            verdict = "baseline" if not row["observed"] else "conflict"
        elif phase == "restored":
            verdict = "restored" if measured == originals[app, entry] and not row["observed"] else "conflict"
        else:
            verdict = "effective" if style == row["observed"] else "conflict" if row["observed"] else "pending"
        row["verdict"] = verdict
    return report["rows"]
