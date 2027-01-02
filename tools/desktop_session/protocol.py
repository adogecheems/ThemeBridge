# SPDX-License-Identifier: GPL-3.0-or-later
"""记录客体实际登录顺序，拒绝把同一桌面上的重复探针记为重新登录。"""
import hashlib
import json
from pathlib import Path
import re


APPS_MODES = ("apps", "apps-smoke")
MODES = ("smoke", "full", "rapid", *APPS_MODES)
KEYS = ("QT_PLUGIN_PATH", "QML_IMPORT_PATH", "QT_STYLE_OVERRIDE", "QT_QUICK_CONTROLS_STYLE",
        "GTK3_MODULES", "GIO_EXTRA_MODULES")
FRAMEWORKS = ("gtk3", "gtk4", "libadwaita", "qt5", "qt6", "quick", "kirigami")
PREFIX = "TBSESSION "
GUEST = "themebridge.test=disposable"


def schedule(mode):
    if mode == "smoke":
        return [("fresh", "smoke")]
    if mode == "apps-smoke":
        return [("fresh", "apply"), ("fresh", "active")]
    if mode in ("full", "apps"):
        phases = ("apply", "active", "restored")
        return [(account, phase) for account in ("fresh", "existing") for phase in phases]
    if mode == "rapid":
        return [("existing", phase) for phase in ("apply", "quick-apply", "active", "quick-restore", "restored")]
    raise ValueError("未知登录计划")


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, item):
    tmp = path.with_name("." + path.name + ".tmp")
    tmp.write_text(json.dumps(item, ensure_ascii=False, indent=2) + "\n")
    tmp.replace(path)


def guard(cmdline, home, uid):
    check(GUEST in cmdline.split() and (uid, str(home)) in (
        (0, "/root"), (1001, "/home/fresh"), (1002, "/home/existing")),
        "仅在约定的隔离客体账号下运行")


def sync_running(units):
    # GNOME 会话服务直接启动的程序属于 scope，systemd 生成器另有对应的 service。
    # 两者都须匹配完整名称，避免把 D-Bus 临时激活服务计为同步进程。
    for line in units.splitlines():
        if not line.strip():
            continue
        unit = line.split(maxsplit=1)[0]
        if (unit == r"app-themebridge\x2dsync@autostart.service"
                or re.fullmatch(r"app-gnome-themebridge\\x2dsync-[1-9][0-9]*\.scope", unit)):
            return True
    return False


def expected_env(user, active):
    home = "/home/existing"
    old = [f"{home}/my qt/plugins:{home}/other", f"{home}/my qt/qml",
           "Fusion", "Basic", None, None] if user == "existing" else [None] * len(KEYS)
    if not active:
        return dict(zip(KEYS, old))
    bundle = "/opt/tb/build/bundle"
    paths = (f"{bundle}/qt/qt6:{bundle}/qt/qt5", f"{bundle}/qt/qml")
    paths = [p + (":" + extra if extra else "") for p, extra in zip(paths, old)]
    return dict(zip(KEYS, [*paths, "ThemeBridgeQt", "ThemeBridgeQt", f"{bundle}/gtk3/libthemebridge-gtk3.so",
                           f"{bundle}/gtk4/modules"], strict=True))


def validate_foreground(app):
    before, after = app.get("before"), app.get("after")
    check(before and after, "缺少截图前后实际前台身份")
    for view in (before, after):
        check(view["pid"] == app["pid"] and view["focused"] is True and view["hidden"] is False
              and view["overview"] is False and view["sequence"] > 0
              and view["appId"] == "org.kde.kdeconnect.app.desktop", "目标应用未在桌面前台")
        x, y, width, height = view["frame"]
        check(x >= 0 and y >= 0 and width >= 520 and height >= 320 and x + width <= 1280
              and y + height <= 800, "目标窗口边界无效或未完全显示")
    check(0 < before["since"] <= before["stamp"] - 1000000 and after["stamp"] > before["stamp"]
          and {k: v for k, v in before.items() if k != "stamp"}
          == {k: v for k, v in after.items() if k != "stamp"}, "截图期间窗口或焦点发生变化")


def process_environments(item, instances):
    shell, dbus = item["shellProcess"], item["dbus"]
    check(shell["exe"] == "gnome-shell" and shell["pid"] == item["shell"] and shell["ticks"] > 0,
          "GNOME Shell 进程与服务不符")
    check(dbus["exe"].split(".")[0] == "python3" and dbus["pid"] > 1 and dbus["pid"] != shell["pid"]
          and dbus["ticks"] >= shell["ticks"], "总线激活未取得本次登录的新服务")
    identity = dbus["pid"], dbus["ticks"]
    check(identity not in instances, "总线激活重复使用旧实例")
    instances.add(identity)
    return {"shellProcess": shell["env"], "dbus": dbus["env"]}


def validate_sessions(mode, records, *, processes=True):
    order = schedule(mode)
    check([(item["account"], item["phase"]) for item in records] == order, "登录顺序或数量不符")
    check(len({item["session"]["Id"] for item in records}) == len(order), "重复使用了旧会话")
    check(len({item["shell"] for item in records}) == len(order), "GNOME Shell 未重新启动")
    previous, original, warnings, owners = None, {}, [], set()
    instances = set()
    for item in records:
        user, phase, session = item["account"], item["phase"], item["session"]
        check(all(session[key] == value for key, value in (
            ("Type", "wayland"), ("Service", "gdm-autologin"), ("State", "active"), ("Class", "user"))),
            "缺少实际 GDM Wayland 会话")
        check(session["User"] == {"fresh": "1001", "existing": "1002"}[user]
              and session["Id"].isdigit(), "用户或会话标识不符")
        check(item["desktop"] == "GNOME" and item["shell"] > 1 and item["manager"], "缺少桌面或用户管理器身份")
        quick = phase.startswith("quick-")
        if previous:
            check((previous["manager"] == item["manager"]) == quick, "用户管理器复用与计划不符")
        if not quick:
            check(item["manager"] not in owners, "完整登录重复使用了旧用户管理器")
        owners.add(item["manager"])
        previous = item
        original.setdefault(user, item["original"])
        check(item["original"] == original[user], "第三方登录配置已改变")
        check((user == "existing") == bool(item["original"]), "原始配置与账号不符")
        active = phase in ("active", "quick-apply")
        expected = expected_env(user, active)
        channels = {key: item[key] for key in ("launcher", "userManager", "terminal")}
        if processes:
            channels.update(process_environments(item, instances))
        for channel, env in channels.items():
            check(set(env) == set(KEYS), f"{channel} 主题环境键缺失")
            if env != expected:
                check(quick, f"{phase} 的 {channel} 登录变量不符")
                warnings.append(dict(account=user, phase=phase, source=channel,
                                     keys=[k for k in KEYS if env.get(k) != expected[k]]))
        if quick:
            status = item["status"]
            check(set(status["frameworks"]) == set(FRAMEWORKS), "缺少快速登录诊断")
            if (status["style"] != ("soft" if active else None)
                    or item["gtk"] != ("ThemeBridge-soft-pink" if active else "Adwaita")
                    or item["watching"] is not active):
                warnings.append(dict(account=user, phase=phase, source="config",
                                     keys=["style", "gtk-theme", "watching"]))
            for row in status["frameworks"].values():
                check(row["entries"]["terminal"]["status"] in ("unknown", "configured", "pending", "conflict"),
                      "终端自检不能代替目标应用的实窗证据")
                check(all(entry["status"] == "unknown" for name, entry in row["entries"].items()
                          if name != "terminal"), "命令行诊断越过终端判断了其他入口")
        if phase == "apply":
            check(item["confirmed"] == (user == "existing"), "预检未正确区分原有样式覆盖")
            check(item["entry"] == "ThemeBridge-soft-pink", "首次应用后入口不符")
        if phase == "active" and mode not in APPS_MODES:
            check(item["watching"] is True, "重新登录后同步服务未运行")
            check(item["entries"] == ["ThemeBridge-soft-pink", "ThemeBridge-soft-teal",
                                      "ThemeBridge-soft-teal-dark", "ThemeBridge-teal-dark"],
                  "改色、暗色或切换后 GTK 入口不符")
            check([x["style"] for x in item["checks"]] == ["soft", "enhanced"], "缺少切换前后实测")
            for measurement, entry in zip(item["checks"], (item["entries"][0], item["entries"][-1])):
                check(measurement["entry"] == entry, "实测样式与实际选中入口不符")
                actual = measurement["frameworks"]
                check(set(actual) == set(FRAMEWORKS), "缺少框架")
                for key in FRAMEWORKS:
                    value = actual[key]
                    if key.startswith("gtk") or key == "libadwaita":
                        check(value["marker"] and value["mapped"], f"{key} 未取得窗口样式标志")
                        if key != "libadwaita":
                            check(value["theme"] == measurement["entry"], f"{key} 主题名不符")
                        check(value.get("module") is True, f"{key} 未加载当前控件模块")
                    else:
                        check(value["styleId"] == measurement["style"]
                              and not value["fallbackReason"] and not value["drawingFallbackReason"],
                              f"{key} 变体不符")
                        if key in ("quick", "kirigami"):
                            check(value["loaded"] is True, f"{key} 实控件未加载")
        if phase != "apply" and mode not in APPS_MODES:
            app = item["menu"]
            check(app["exe"] == "kdeconnect-app" and app["pid"] > 1 and app["ticks"] > 0,
                  "菜单未进入 KDE Connect 实例")
            validate_foreground(app)
            if not quick:
                check(app["plugins"] == (["kirigami", "quick", "widgets"] if active else []),
                      "菜单启动实例的插件集合不符")
            if quick or "env" in app:
                check(set(app["env"]) == set(KEYS), "缺少菜单目标环境")
                changed = [k for k in KEYS if k.startswith(("QT_", "QML_")) and app["env"][k] != expected[k]]
                if changed:
                    check(quick, "完整登录的菜单实例继承不符")
                    warnings.append(dict(account=user, phase=phase, source="menu", keys=changed))
        if phase == "restored":
            check(not item["residue"] and not item["watching"] and item["gtk"] == "Adwaita",
                  "恢复后仍有受管入口或自动启动")
            choice = ["pink", "default"] if mode in APPS_MODES else ["teal", "prefer-dark"]
            check(item["manual"] == choice, "恢复覆盖了用户后续选择")
    return warnings


def review_apply(account, style, target, first, review, *, activation):
    """只确认测试账号预设的影响，按实际计划原样记录，排除确认值。"""
    check(account in ("fresh", "existing"), "未知隔离账号")
    conflict = first and account == "existing"
    common = dict(operation="apply", style=style, target=target, login_changed=first)
    if activation:
        check(review.get("activation") in ("refresh" if first else "unchanged", "unavailable"),
              "本次用户服务刷新计划不符")
        common["activation"] = review["activation"]
    check(set(review) == {*common, "needs_confirmation", "issues"}
          and review["login_changed"] is first and review["needs_confirmation"] is conflict
          and all(review[key] == value for key, value in common.items()), "应用目标或确认范围超出预设")
    fields = {
        "qt5": ("QT_STYLE_OVERRIDE", "QT_PLUGIN_PATH"),
        "qt6": ("QT_STYLE_OVERRIDE", "QT_PLUGIN_PATH"),
        "quick": ("QT_QUICK_CONTROLS_STYLE", "QML_IMPORT_PATH"),
        "kirigami": ("QT_QUICK_CONTROLS_STYLE", "QML_IMPORT_PATH", "QT_PLUGIN_PATH"),
    }
    sources = ["existing", "session"] if conflict else []
    if conflict and review.get("activation") == "refresh":
        sources.append("manager")
    expected = {(src, framework, keys) for src in sources for framework, keys in fields.items()}
    check(isinstance(review["issues"], list), "预检缺少冲突列表")
    for issue in review["issues"]:
        check(set(issue) == {"framework", "source", "action", "keys"} and issue["action"] == "confirm"
              and isinstance(issue["keys"], list), "预检有未预设的操作")
        identity = issue["source"], issue["framework"], tuple(issue["keys"])
        check(identity in expected, "预检有未预设的冲突或重复项")
        expected.remove(identity)
    check(not expected, "预检没有检出全部预设冲突")


def review_result(review, output, *, activation):
    check("token" not in output and output["status"] == "configured"
          and output["login_changed"] is review["login_changed"]
          and all(output[k] == review[k] for k in ("operation", "style", "target")), "提交结果与预检目标不符")
    if activation:
        check(output["activation"] == review["activation"] and output["issues"] == review["issues"]
              and sorted(output["configured_frameworks"]) == sorted(FRAMEWORKS),
              "提交后框架或冲突与预检不符")


def validate_action(account, style, target, first, action, *, activation):
    review = action["review"]
    review_apply(account, style, target, first, review, activation=activation)
    review_result(review, action["output"], activation=activation)
    check(action["activation"] == review.get("activation") and set(action["userManager"]) == set(KEYS),
          "应用后未核实用户管理器")


def validate_actions(item, *, activation, apps=False):
    phase = item["phase"]
    if phase not in ("apply", "active"):
        return
    first = phase == "apply"
    action = item["apply"]
    style, target = ("soft", "ThemeBridge-soft-pink") if first else ("enhanced", "ThemeBridge-teal-dark")
    if not first and apps:
        target = "ThemeBridge-pink"
    validate_action(item["account"], style, target, first, action, activation=activation)
    if not first:
        check(item["restore"]["output"] and set(item["restore"]["userManager"]) == set(KEYS),
              "恢复后未核实用户管理器")
