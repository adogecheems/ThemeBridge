# SPDX-License-Identifier: GPL-3.0-or-later
"""离线逐窗核对普通入口、应用身份、原图和交互反馈。"""
from functools import partial
import json
import re

from tools.takeover.applications import expected_css
from tools.takeover.contract import SOURCE
from .app_display import hover_position, target
from .app_focus import console_ready, mapped_dialog, verify_switch
from .app_geometry import review_geometry
from .app_plan import DESKTOP, MIME, PHASES, ROUTES, TARGETS, invocation, personal_evidence, valid_action
from .display import pointed
from .protocol import check, digest, expected_env, schedule, validate_action, validate_actions, validate_sessions, write


def view_matches(view, pid, app):
    check(view["pid"] == pid and view["focused"] is True and view["hidden"] is False
          and view["mapped"] is True and view["overview"] is False and view["client"] == 0 and view["sequence"] > 0
          and view["appId"] == DESKTOP[app] and view["title"]
          and 0 < view["since"] <= view["stamp"] - 1000000, "目标实窗不在 Wayland 前台或尚未稳定")
    x, y, w, h = view["frame"]
    check(min(x, y) >= 0 and w >= 480 and h >= 300 and x + w <= 1280 and y + h <= 800, "目标未完整显示")


def same_window(row):
    views = [row[key] for key in ("before", "middle", "after")]
    app = row["application"]
    first, mid, last = views
    for view in views:
        view_matches(view, row["pid"], app)
        check(all(view[k] == first[k] for k in ("since", "sequence", "frame", "appId", "wmClass", "title")),
              "采样期间窗口身份、位置或前台状态变化")
    start = row["start"]
    check(row["hz"] == 100 and start // 10000 <= row["ticks"] <= first["since"] // 10000
          and start < first["stamp"] < mid["stamp"] < last["stamp"] < row["exited"], "实际操作和进程时间不符")
    check(len(mid["cursor"]) == 2 and all(abs(v - 12) <= 3 for v in mid["cursor"]), "常态鼠标未移出控件")
    position = hover_position(app, first["frame"])
    check(all(abs(a - b) <= 3 for a, b in zip(last["cursor"], position, strict=True)),
          "操作鼠标未移入目标控件")
    if app == "nautilus":
        check(first["title"] == "archive", "没有打开样例目录")
    elif app == "qbittorrent":
        check(first["title"].startswith("qBittorrent"), "未显示传输主窗")
    else:
        check(first["title"] == "KDE Connect", "未显示设备主窗")
    if (app, row["entry"]) == ("qbittorrent", "file"):
        dialog = row["dialog"]
        view_matches(dialog, row["pid"], app)
        cancel = row["cancel"]
        view_matches(cancel, row["pid"], app)
        check(start < dialog["stamp"] < cancel["stamp"] < first["stamp"]
              and dialog["title"] == "Test.pdf" and dialog["sequence"] != first["sequence"]
              and all(cancel[k] == dialog[k] for k in ("sequence", "frame", "title", "since"))
              and [first["sequence"], first["title"]] in dialog["windows"]
              and all(seq != dialog["sequence"] for seq, _ in first["windows"]),
              "未从打开种子的对话框回到主窗")
    else:
        check("dialog" not in row and "cancel" not in row, "非种子入口出现意外弹窗")


def review_instance(row, account):
    app, entry, phase = row["application"], row["entry"], row["phase"]
    required = {"pid", "ticks", "env", "exe", "plugins", "libraries", "parent"}
    if app == "nautilus":
        required.add("owner")
        check(row["owned"] is False and row["owner"] == row["pid"], "Nautilus 总线没有归属当前新实例")
    check(set(row["last"]) == required and all(row[k] == row["last"][k] for k in required),
          "取样前后的进程或插件变化")
    check(row["prior"] == [] and row["remaining"] == [] and row["exe"] == app
          and all(type(n) is int and n > 1 for n in (row["pid"], row["ticks"])), "缺少新实例及自然退出证据")
    check(row["command"] == invocation(account, app, entry), "启动命令或参数与普通入口不符")
    if entry == "terminal":
        term = row["terminal"]
        check(term["exe"] == "bash" and term["pid"] == row["parent"] and term["elapsed"] > 0
              and re.fullmatch(r"/dev/pts/[0-9]+", term["tty"])
              and row["start"] // 10000 <= term["ticks"] <= row["ticks"], "未从实际交互终端创建新进程")
        owner, view, sent = term.get("console"), term.get("view"), term.get("dispatched")
        check(isinstance(owner, dict) and owner.get("exe") == "kgx" and type(owner.get("pid")) is int
              and owner["pid"] == term.get("parent") and owner["pid"] > 1 and owner["pid"] != term["pid"]
              and type(owner.get("ticks")) is int and 0 < owner["ticks"] <= term["ticks"]
              and console_ready(view, owner["pid"], row["start"]), "缺少当前 Console 的前台与进程证据")
        check(type(sent) is int and 0 <= sent - view["stamp"] < 2000000
              and term["ticks"] <= sent // 10000 <= row["ticks"] and sent < row["before"]["since"],
              "应用启动与终端前台时间不符")
    if entry == "file":
        check(row["returncode"] == 0 and row["mime"] == MIME[app] and row["association"] == DESKTOP[app],
              "文件关联类型或默认应用不符")
    if entry == "dbus":
        check(row["output"] == "()", "总线打开目录未成功返回")
    libraries = {"nautilus": {"libgtk-4.so", "libadwaita-1.so"},
                 "qbittorrent": {"libQt6Widgets.so"}, "kdeconnect-app": {"libQt6Quick.so", "libQt6Widgets.so"}}
    check(libraries[app] <= set(row["libraries"]), "缺少目标应用实际加载的框架库")
    same_window(row)
    active = phase in TARGETS
    env = expected_env(account, active)
    issues = []
    # 两个测试账号都没有旧版导入路径。受管登录模板会把条件展开为空串，撤下模板后才缺省。
    if row["env"] != dict(env, GTK_THEME=None, QML2_IMPORT_PATH="" if active else None):
        issues.append("environment")
    if entry == "terminal" and row["terminal"]["env"] != env:
        issues.append("terminal")
    if row["gtk"] != TARGETS.get(phase, "Adwaita"):
        issues.append("gtk-theme")
    if row["css"] != (expected_css(phase) if active and app == "nautilus" else []):
        issues.append("css")
    plugins = {"nautilus": ["gtk4"], "kdeconnect-app": ["kirigami", "quick", "widgets"], "qbittorrent": ["widgets"]}
    if row["plugins"] != (plugins[app] if active else []):
        issues.append("plugins")
    return issues


def review_requests(index, row, requests, dest, images):
    app, entry, phase = row["application"], row["entry"], row["phase"]
    prefix = f"{index:02}-{phase}-{app}-{entry}-"

    def image(label):
        name = prefix + label + ".png"
        check(name not in images and (dest / name).is_file(), "缺少或重复图像 " + name)
        images[name] = digest(dest / name)
        return name

    def take(op):
        check(requests, "缺少桌面操作 " + op)
        step = requests.pop(0)
        check(step["kind"] == "request" and step["index"] == index
              and step["action"] == f"{phase}-{app}-{entry}-{op}", "操作次序不符")
        data = step["app"]
        valid_action(index, step["action"], data)
        return data.get("view")

    if entry == "menu":
        take("menu")
        locate = partial(target, app)
        position = locate(dest / image("menu"))
        check(pointed(dest / image("point"), position, locate), "缺少相应的 GNOME 搜索高亮")
        check(all(abs(a - b) <= 3 for a, b in zip(row["before"]["pointer"], position, strict=True)),
              "Shell 实际指针不在对应的桌面应用")
    if requests and requests[0]["app"]["operation"] == "focus":
        source = take("focus")
        image("focus")
        process = {key: row[key] for key in ("pid", "ticks", "exe")}
        switched = row["switch"]
        verify_switch(source, switched, process, DESKTOP[app], row["start"])
        switched_view = switched["view"]
        check(any(switched_view["sequence"] == other["sequence"] and switched_view["stamp"] <= other["stamp"]
                  for other in (row["before"], row.get("dialog", row["before"]))),
              "切窗后未对原窗口取样")
        if (app, entry) not in (("nautilus", "menu"), ("qbittorrent", "file")):
            check(switched_view == row["before"], "切窗后主窗与实际取样窗口不符")
    else:
        check("switch" not in row, "缺少对应的切窗操作和原图")
    if app == "nautilus" and entry == "menu":
        initial = take("folder")
        view_matches(initial, row["pid"], app)
        check(initial["sequence"] == row["before"]["sequence"] and initial["stamp"] < row["before"]["stamp"],
              "未在同一菜单新窗中打开样例目录")
        if requests and requests[0]["app"]["operation"] == "retry":
            retry = take("retry")
            view_matches(retry, row["pid"], app)
            check(retry["sequence"] == initial["sequence"]
                  and initial["stamp"] < retry["stamp"] < row["before"]["stamp"], "目录重试使用了另一个窗口")
    dialog, frame = None, None
    if app == "qbittorrent" and entry == "file":
        if requests and requests[0]["app"]["operation"] == "cycle":
            process = {key: row[key] for key in ("pid", "ticks", "exe")}
            check(requests[0]["app"]["process"] == process, "切换种子窗口前目标进程不符")
            prior = take("cycle")
            view_matches(prior, row["pid"], app)
            check(prior["sequence"] == row["before"]["sequence"]
                  and mapped_dialog(prior) == row["dialog"]["sequence"]
                  and row["start"] < prior["stamp"] < row["dialog"]["since"],
                  "未从已映射的种子弹窗切换到前台")
        check(take("dialog") == row["dialog"] and take("cancel") == row["cancel"],
              "种子文件对话框缺少对应的操作")
        dialog, frame = image("dialog"), row["dialog"]["frame"]
    for operation, key in (("main", "before"), ("active", "middle"), ("exit", "after")):
        check(take(operation) == row[key], "串口和前台记录不符")
    return dict(image=image("main"), active=image("active"), frame=row["before"]["frame"],
                dialog=dialog, dialogFrame=frame, dialogView=row.get("dialog"))


def review_switches(record):
    phase = record["phase"]
    if phase == "apply":
        return
    evidence = personal_evidence(SOURCE)
    check(record.get("retained") == evidence, "撤销或重登后个人主题不完整")
    if phase == "active":
        check(record.get("imported") == evidence, "导入的个人主题不符")
        switches = record.get("switches", {})
        check(set(switches) == set(TARGETS) - {"soft", "enhanced"}, "缺少变体切换或有未计划的操作")
        for style, action in switches.items():
            validate_action(record["account"], style, TARGETS[style], False, action, activation=True)
            check(action["activation"] == "unchanged" and action["userManager"] == record["userManager"],
                  "切换变体改变了登录环境")


def raw_windows(dest, events, mode="apps"):
    cursor = 1
    records, images, windows, seen, conflicts = [], {}, [], set(), []
    previous_exit = 0
    geometry = {}
    for i, (account, phase) in enumerate(schedule(mode)):
        check(cursor < len(events) and events[cursor] == dict(kind="start", index=i, account=account, phase=phase), "账号或登录阶段不符")
        cursor += 1
        requests = []
        while cursor < len(events) and events[cursor]["kind"] == "request":
            step, ack = events[cursor:cursor + 2]
            action = step["action"]
            op = step["app"]["operation"]
            labels = [action] if op in ("menu", "main", "active", "dialog", "focus") else []
            if op == "menu":
                labels.append(action.removesuffix("menu") + "point")
            valid_action(i, action, step["app"])
            names = [f"{i:02}-{label}.png" for label in labels]
            check(ack == dict(kind="captured", index=i, action=action,
                              hashes={name: digest(dest / name) for name in names}), "原图与串口确认不符")
            requests.append(step)
            cursor += 2
        expected = [(app, entry, stage) for stage in PHASES[phase] for app, entry in ROUTES]
        group = events[cursor:cursor + len(expected) + 2]
        cursor += len(group)
        check([v["kind"] for v in group] == ["window"] * len(expected) + ["session", "logout"]
              and all(v["index"] == i for v in group), "窗口、桌面或注销记录缺失")
        record, logout = group[-2]["data"], group[-1]
        check(logout["session"] == record["session"]["Id"] and logout["retained"] is False,
              "未完整注销对应登录会话")
        records.append(record)
        validate_actions(record, activation=True, apps=True)
        review_switches(record)
        if phase == "active":
            check(record["watching"] is True, "同步自动启动未生效")
        for event, spec in zip(group[:-2], expected, strict=True):
            row = event["data"]
            check(tuple(row[k] for k in ("application", "entry", "phase")) == spec, "应用或入口错序、遗漏")
            identity = row["pid"], row["ticks"]
            check(identity not in seen and row["start"] > previous_exit, "实例复用或上一个程序尚未退出")
            previous_exit = row["exited"]
            seen.add(identity)
            if row["entry"] == "menu" and row["application"] != "nautilus":
                check(row["parent"] == record["shell"], "菜单目标不是桌面搜索启动的实例")
            issues = review_instance(row, account)
            files = review_requests(i, row, requests, dest, images)
            if row["application"] == "qbittorrent":
                row = dict(row, geometry=review_geometry(row, account, geometry))
            else:
                check("geometry" not in row, "其他应用不能使用种子程序的主窗设置")
            style = row["phase"] if phase == "active" else None
            windows.append(dict(row, **files, account=account, session=record["session"]["Id"],
                                manager=record["manager"], style=style, issues=issues))
        check(not requests, "出现未登记的桌面操作")
    check(events[cursor:] == [dict(kind="done", count=len(records))], "各账号未完成全部注销")
    check(images == json.loads((dest / "images.json").read_text()), "原图缺失或摘要已变化")
    validate_sessions(mode, records)
    for record in records:
        account, phase = record["account"], record["phase"]
        if phase == "restored":
            continue
        action = record["apply"]
        if (action["activation"] != ("refresh" if phase == "apply" else "unchanged")
                or action["userManager"] != expected_env(account, True)):
            conflicts.append(dict(account=account, phase=phase, source="apply.userManager"))
        if phase == "active" and record["restore"]["userManager"] != expected_env(account, False):
            conflicts.append(dict(account=account, phase=phase, source="restore.userManager"))
    return records, images, windows, conflicts


def verify_apps(dest, plan, events):
    check(plan["foreground"] == 5 and plan["activationReview"] is True, "缺少应用与登录设置预检")
    records, images, windows, conflicts = raw_windows(dest, events, plan["mode"])
    try:
        from .app_images import measure
    except ModuleNotFoundError as error:
        raise ValueError("尚无窗口与交互图像复核，不能确认普通入口生效") from error
    # 同一轮使用冻结的可执行文件。跨账号或变体换用其他版本的画面不可混入。
    titles = {w["before"]["title"] for w in windows if w["application"] == "qbittorrent"}
    check(len(titles) <= 1, "同批传输主窗的版本标题不一致")
    baselines = {}
    expected = dict(before="baseline", restored="restored", **dict.fromkeys(TARGETS, "effective"))
    # 只从完整串口重建的同一批窗口中配对。原始入口、进程和每帧摘要已经独立核对。
    paired = {(w["account"], w["phase"], w["application"], w["entry"]): w for w in windows
              if w["phase"] in TARGETS and w["entry"] in ("menu", "terminal")}
    for row in windows:
        phase = row["phase"]
        key = row["account"], row["application"], row["entry"]
        other = {"menu": "terminal", "terminal": "menu"}.get(row["entry"])
        reference = paired.get((row["account"], phase, row["application"], other))
        if reference and {images[row[k]] for k in ("image", "active")} & {
                images[reference[k]] for k in ("image", "active")}:
            row["issues"].append("reused-frame")
        result = measure(dest, row, baselines[key] if phase == "restored" else None, reference=reference)
        check(result.get("measured") and result["verdict"] in (expected[phase], "pending", "conflict"),
              "图像判定或取样数据不符")
        if phase == "before":
            baselines[key] = result["measured"]
        row.update(measured=result["measured"], verdict=result["verdict"])
        if row["verdict"] != expected[phase]:
            row["issues"].append("images")
        if row["issues"]:
            if row["issues"] != ["images"]:
                row["verdict"] = "conflict"
            conflicts.append({key: row[key] for key in ("account", "application", "entry", "phase",
                                                        "issues", "verdict")})
    state = ("failed" if any(c.get("verdict") != "pending" for c in conflicts)
             else "pending" if conflicts else "captured")
    result = dict(mode=plan["mode"], records=records, images=images, windows=windows, status=state,
                  conflicts=conflicts, **events[0]["source"])
    write(dest / "results.json", result)
    check(state != "failed", "实际入口与预期冲突，见 results.json")
    return result
