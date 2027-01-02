# SPDX-License-Identifier: GPL-3.0-or-later
"""综合样例协议。只用标准库，读写状态无需图形环境。"""
import argparse
import json
import math
from pathlib import Path
import re
import tempfile


ROOT = Path(__file__).resolve().parent
FRAMEWORKS = {"gtk3", "gtk4", "libadwaita", "qt5", "qt6", "quick", "kirigami"}
PAGES = {"transfers", "files", "devices", "preferences", "editor", "controls"}
LAYOUTS = {"modern", "classic"}
ROWS = {"row": "transfers", "progress": "transfers", "file": "files", "fileCheck": "files",
        "device": "devices", "category": "categories"}
TARGETS = {"click", "ctrl-click", "double-click", "right-click", "tab-to", "hover", "press",
           "release-at", "scroll", "type"}
ARGUMENTS = {"resize": "size", "type": "text", "scroll": "ticks", "key": "key"}
VALUES = {
    "filter": str, "selected": list, "scroll": (int, float), "notify": bool, "draftNotify": bool,
    "narrow": bool, "section": str, "transferStatus": str, "detail": str, "category": str,
    "view": str, "choosing": bool, "error": str, "device": str, "expanded": bool, "share": bool,
    "deviceStatus": str, "dirty": bool, "mode": str, "zoom": (int, float), "activations": int,
    "loading": bool,
}


def require(condition, path, reason="值无效"):
    if not condition:
        raise ValueError(f"{path} {reason}")


def fields(obj, required, path, optional=()):
    require(isinstance(obj, dict), path, "应为对象")
    missing = set(required) - obj.keys()
    require(not missing, path, f"缺少字段 {sorted(missing)}")
    if optional is not None:
        unknown = obj.keys() - set(required) - set(optional)
        require(not unknown, path, f"未知字段 {sorted(unknown)}")


def unique(items, path, *, empty=False):
    require(isinstance(items, list) and (items or empty), path, "应为列表且不能为空" if not empty else "应为列表")
    require(all(isinstance(s, str) and s.strip() for s in items), path)
    require(len(set(items)) == len(items), path, "标识重复")
    return set(items)


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def vector(value, size, path):
    require(isinstance(value, list) and len(value) == size and all(map(number, value)), path)
    if size == 4:
        require(min(value[2:]) > 0, path, "宽高应为正数")


def read_json(path):
    def pairs(entries):
        obj = {}
        for key, value in entries:
            require(key not in obj, f"{path} {key}", "字段重复")
            obj[key] = value
        return obj

    def invalid(value):
        raise ValueError(f"{path} 非有限数 {value}")

    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=pairs,
                      parse_constant=invalid)


def write_state(path, state):
    """仅样例进程调用。回放端不在同一文件中传命令。"""
    path = Path(path)
    text = json.dumps(state, ensure_ascii=False, allow_nan=False)
    stream = tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            stream.write(text)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def version(obj, path):
    require(type(obj.get("version")) is int and obj["version"] == 1, path, "仅支持版本 1")


def validate_data(data):
    tables = {"pages": ["icon"], "navigation": ["icon"], "categories": [],
              "transfers": ["category", "progress", "status", "sizeMiB"],
              "devices": ["status", "battery", "share"], "files": ["kind", "parent", "checked"]}
    groups = {"window": "wide small breakpoint", "preferences": "notify mode connections volume path protocol protocols",
              "editor": "text paper image zoom", "controls": "date color font tooltip notice readonly empty",
              "errors": "denied timeout invalid dirty failed"}
    fields(data, ["version", "title", "clock", "pairTimeoutMs", *tables, *groups], "data")
    version(data, "data")
    for key, names in groups.items():
        fields(data[key], names.split(), key)
    ids = {}
    for key, extra in tables.items():
        require(isinstance(data[key], list), key)
        for index, item in enumerate(data[key]):
            path = f"{key}[{index}]"
            fields(item, ["id", "name", *extra], path)
            for name in ("id", "name"):
                require(isinstance(item[name], str) and item[name].strip(), f"{path}.{name}")
            require(re.fullmatch("[a-z][a-z0-9-]*", item["id"]), path)
        ids[key] = unique([item["id"] for item in data[key]], key)
    require(ids["pages"] == PAGES, "data.pages", "需要全部六页")
    require(ids["navigation"] == {"general", "network"}, "navigation")
    for row in data["transfers"]:
        require(row["category"] in ids["categories"] and row["category"] != "all", row["id"])
        require(type(row["progress"]) is int and 0 <= row["progress"] <= 100, row["id"])
        require(row["status"] in ("running", "paused", "done"), row["id"])
        require(type(row["sizeMiB"]) is int and row["sizeMiB"] > 0, row["id"])
    folders = {item["id"] for item in data["files"] if item["kind"] == "folder"}
    for item in data["files"]:
        require(item["parent"] in {"home", *folders} - {item["id"]}, item["id"])
        require(isinstance(item["checked"], bool), item["id"])
    for item in data["devices"]:
        require(isinstance(item["share"], bool) and item["status"] in ("new", "offline", "paired"), item["id"])
        require(type(item["battery"]) is int and 0 <= item["battery"] <= 100, item["id"])
    win = data["window"]
    for size in ("wide", "small"):
        vector(win[size], 2, size)
        require(min(win[size]) > 0, size)
    require(number(win["breakpoint"]) and win["small"][0] < win["breakpoint"] <= win["wide"][0], "window")
    require(isinstance(data["preferences"]["notify"], bool), "preferences.notify")
    require(type(data["pairTimeoutMs"]) is int and data["pairTimeoutMs"] > 0, "pairTimeoutMs")
    return ids


def expand(entries, ids):
    """把清单中的重复行转换为真实记录标识，不使用排序后的行号。"""
    result = {}
    for key, value in entries.items():
        names = [key]
        if key.endswith(".*"):
            prefix = key[:-2]
            require(prefix in ROWS, key, "未知行类型")
            names = [f"{prefix}.{item}" for item in sorted(ids[ROWS[prefix]])]
        for name in names:
            require(name not in result, name, "对象重复")
            result[name] = value
    return result


def check_values(values, manifest, path, history=None):
    require(isinstance(values, dict), path)
    for key, value in values.items():
        place = f"{path}.{key}"
        if key not in VALUES:
            require(history is None, place, "未知预期")
            continue  # 允许界面报告与当前场景无关的业务字段。
        if history is not None and isinstance(value, dict):
            require(key == "scroll" and (set(value) == {"gt"} and number(value["gt"]) or
                    set(value) == {"same"} and value["same"] in history), place, "未知比较或步骤")
            continue
        kind = VALUES[key]
        require(number(value) if isinstance(kind, tuple) else type(value) is kind, place)
        if key == "selected":
            rows = manifest["pages"]["transfers"]["objects"]
            require(all(f"row.{i}" in rows for i in unique(value, place, empty=True)), place, "未知传输记录")
        if key in ("scroll", "activations"):
            require(value >= 0, place)


def check_predicate(test, manifest, path, history):
    fields(test, ["page"], path, ["values", "focus", "states", "absent"])
    page = test["page"]
    require(page in PAGES, path, "未知页面")
    objects = manifest["pages"][page]["objects"]
    # 共用场景中只能引用两布局都存在的对象。
    common = set.intersection(*(set(items) for items in manifest["layouts"].values()))
    known = common | objects.keys()
    if "focus" in test:
        require(test["focus"] in known, path, "未知焦点对象")
    if "absent" in test:
        require(unique(test["absent"], path) <= known, path, "未知隐藏对象")
    check_values(test.get("values", {}), manifest, path, history)
    states = test.get("states", {})
    require(isinstance(states, dict), path)
    for key, wanted in states.items():
        require(key in known, path, f"未知对象 {key}")
        profile = (objects | manifest["layouts"]["modern"])[key]
        require(unique(wanted, path) <= set(manifest["profiles"][profile]), path, "未知状态")
    return known


def check_scenario(name, scenario, manifest):
    fields(scenario, ["start", "before", "steps"], name)
    history = set()
    known = check_predicate(scenario["before"], manifest, name, history)
    require(scenario["start"] == scenario["before"]["page"], name, "起始页冲突")
    steps = scenario["steps"]
    require(isinstance(steps, list) and steps, name, "缺少步骤")
    pressed = False
    for index, step in enumerate(steps):
        path = f"{name}.steps[{index}]"
        base = {"id", "action", "expect", "sample"}
        fields(step, base, path, None)
        key, action = step["id"], step["action"]
        require(isinstance(key, str) and re.fullmatch("[a-z][a-z0-9-]*", key), path)
        require(key not in history, path, "步骤重复")
        require(isinstance(action, str) and action in TARGETS | {"key", "resize", "wait"}, path, "未知操作")
        if action in TARGETS:
            base.add("target")
        if action in ARGUMENTS:
            base.add(ARGUMENTS[action])
        fields(step, base, path, ["atMs", "target"] if action == "key" else ["atMs"])
        if "target" in step:
            require(step["target"] in known, path, f"未知目标对象 {step['target']}")
        if action == "resize":
            require(step["size"] in ("wide", "small"), path)
        elif action == "scroll":
            require(type(step["ticks"]) is int and step["ticks"] != 0, path)
        elif action in ("type", "key"):
            value = step[ARGUMENTS[action]]
            require(isinstance(value, str) and value, path)
        if "atMs" in step or action == "press":
            require(type(step.get("atMs")) is int and step["atMs"] >= 0, path, "缺少有效取样时间")
        require(pressed == (action == "release-at"), path, "按下与释放必须配对")
        pressed = action == "press"
        known = check_predicate(step["expect"], manifest, path, history)
        samples = unique(step["sample"], path)
        require(samples <= known, path, f"未知取样对象 {sorted(samples - known)}")
        require(not samples.intersection(step["expect"].get("absent", [])), path, "取样对象不可隐藏")
        history.add(key)
    require(not pressed, name, "未释放按键")


def load_manifest(path=ROOT / "manifest.json"):
    path = Path(path)
    manifest = read_json(path)
    fields(manifest, "version data frameworks environment evidence profiles layouts layoutChecks pages scenarios".split(),
           "manifest")
    version(manifest, "manifest")
    require(manifest["data"] == "data.json", "manifest.data")
    ids = validate_data(read_json(path.with_name("data.json")))
    require(unique(manifest["frameworks"], "frameworks") == FRAMEWORKS, "frameworks", "需要七个框架")
    fields(manifest["pages"], PAGES, "pages")
    fields(manifest["layouts"], LAYOUTS, "layouts")
    fields(manifest["environment"], "sizes schemes scales styles accents extra".split(), "environment")
    for key, choices in manifest["environment"].items():
        if key == "scales":
            require(choices == [1, 2], key)
        else:
            unique(choices, key)
    required = "run build framework layout page scenario step timestamp load state originPx sizePx screenshot"
    require(set(required.split()) <= unique(manifest["evidence"], "evidence"), "evidence")
    profiles = manifest["profiles"]
    require(isinstance(profiles, dict) and profiles, "profiles")
    for key, states in profiles.items():
        unique(states, key)
    fields(manifest["layoutChecks"], LAYOUTS, "layoutChecks")
    for layout, roles in manifest["layouts"].items():
        require(isinstance(roles, dict) and roles and set(roles.values()) <= profiles.keys(), layout)
        checks = manifest["layoutChecks"][layout]
        fields(checks, roles, layout)
        require(all(isinstance(s, str) and s.strip() for s in checks.values()), layout, "缺少布局检查预期")
    for page, entry in manifest["pages"].items():
        fields(entry, ["objects", "checks"], page)
        for key in ("objects", "checks"):
            require(isinstance(entry[key], dict) and entry[key], f"{page}.{key}")
            entry[key] = expand(entry[key], ids)
        objects = entry["objects"]
        for roles in manifest["layouts"].values():
            require(roles.keys().isdisjoint(objects), page, "布局与页面对象重复")
        require(set(objects.values()) <= profiles.keys(), page, "未知状态组")
        require(entry["checks"].keys() <= objects.keys(), page, "检查指向未知对象")
        require(all(isinstance(s, str) and s.strip() for s in entry["checks"].values()), page, "缺少检查预期")
    scenarios = manifest["scenarios"]
    require(isinstance(scenarios, dict) and "handoff" in scenarios, "scenarios", "缺少联调场景")
    for name, scenario in scenarios.items():
        check_scenario(name, scenario, manifest)
    require({s["start"] for s in scenarios.values()} == PAGES, "scenarios", "需覆盖全部起始页")
    return manifest


def validate_state(state, manifest):
    """检查一次快照的结构。加载证据和布局差异由回放、量测程序独立判定。"""
    fields(state, ["status", "version", "seq"], "state", None)
    version(state, "state")
    require(type(state["seq"]) is int and state["seq"] > 0, "seq")
    if state["status"] == "error":
        fields(state, ["status", "version", "seq", "code", "message"], "state")
        require(all(isinstance(state[k], str) and state[k].strip() for k in ("code", "message")), "error")
        return
    require(state["status"] == "ready", "status")
    fields(state, "version status seq framework layout page active focus window objects values".split(),
           "state", None)
    require(state["framework"] in FRAMEWORKS, "framework")
    require(state["layout"] in LAYOUTS, "layout")
    require(state["page"] in PAGES, "page")
    require(type(state["active"]) is bool, "active")
    window = state["window"]
    fields(window, ["title", "width", "height", "scale"], "window", None)
    require(isinstance(window["title"], str) and window["title"].strip(), "window.title")
    for key in ("width", "height", "scale"):
        require(number(window[key]) and window[key] > 0, f"window.{key}")
    known = manifest["layouts"][state["layout"]] | manifest["pages"][state["page"]]["objects"]
    objects = state["objects"]
    require(isinstance(objects, dict) and objects, "objects")
    require(state["focus"] is None or state["focus"] in objects, "focus", "焦点对象不可见")
    states = set().union(*manifest["profiles"].values())
    for key, item in objects.items():
        require(key in known, key, "未知对象")
        fields(item, ["rect", "states"], key, None)
        for field in ("rect", "clip", "icon", "text", "focusRect", "headingRect", "headingClip"):
            if field in item:
                vector(item[field], 4, f"{key}.{field}")
        if "hit" in item:
            vector(item["hit"], 2, f"{key}.hit")
        if "baseline" in item:
            require(number(item["baseline"]), f"{key}.baseline")
        require(unique(item["states"], key) <= states, key, "未知状态")
    check_values(state["values"], manifest, "values")


def matches(state, expect, history=None, sample=()):
    """在已校验的快照上判断本步是否到达，缺测与零分开。"""
    if state["status"] != "ready" or not state["active"] or state["page"] != expect["page"]:
        return False
    if "focus" in expect and state["focus"] != expect["focus"]:
        return False
    objects = state["objects"]
    if not set(sample) <= objects.keys() or not objects.keys().isdisjoint(expect.get("absent", [])):
        return False
    for key, wanted in expect.get("states", {}).items():
        if key not in objects or not set(wanted) <= set(objects[key]["states"]):
            return False
    for key, wanted in expect.get("values", {}).items():
        if key not in state["values"]:
            return False
        actual = state["values"][key]
        if isinstance(wanted, dict):
            if "gt" in wanted:
                if not number(actual) or actual <= wanted["gt"]:
                    return False
                continue
            prior = (history or {}).get(wanted["same"])
            if not prior or prior["status"] != "ready" or key not in prior["values"]:
                return False
            wanted = prior["values"][key]
        if isinstance(actual, bool) != isinstance(wanted, bool) or actual != wanted:
            return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=ROOT / "manifest.json")
    parser.add_argument("--state", type=Path, help="检查样例状态快照")
    parser.add_argument("--scenario", help="按名称核对场景起始条件")
    parser.add_argument("--step", help="核对指定步骤的预期与取样对象")
    parser.add_argument("--history", type=Path, help="以步骤标识为键的先前状态")
    parser.add_argument("--plan", action="store_true", help="输出各页控件、状态和场景清单")
    args = parser.parse_args()
    try:
        spec = load_manifest(args.manifest)
        if args.plan:
            for layout, chrome in spec["layouts"].items():
                for page, entry in spec["pages"].items():
                    actions = [k for k, s in spec["scenarios"].items() if s["start"] == page]
                    print(layout, page, ",".join(actions))
                    checks = spec["layoutChecks"][layout] | entry["checks"]
                    for key, profile in (chrome | entry["objects"]).items():
                        print(" ", key, ",".join(spec["profiles"][profile]), checks.get(key, ""))
        require(not args.scenario or args.state, "--scenario", "需指定 --state")
        require(not args.step or args.scenario, "--step", "需指定 --scenario")
        if args.state:
            state = read_json(args.state)
            validate_state(state, spec)
            if state["status"] == "error":
                raise ValueError(f"{state['code']} {state['message']}")
            if args.scenario:
                require(args.scenario in spec["scenarios"], args.scenario, "未知场景")
                scenario = spec["scenarios"][args.scenario]
                test, sample = scenario["before"], []
                history = read_json(args.history) if args.history else {}
                require(isinstance(history, dict), "history")
                for snapshot in history.values():
                    validate_state(snapshot, spec)
                if args.step:
                    step = next((s for s in scenario["steps"] if s["id"] == args.step), None)
                    require(step, args.step, "未知步骤")
                    test, sample = step["expect"], step["sample"]
                require(matches(state, test, history, sample), args.step or args.scenario, "实测状态未达到预期")
        count = sum(len(item["steps"]) for item in spec["scenarios"].values())
        print(f"协议 1，{len(FRAMEWORKS)*len(LAYOUTS)*len(PAGES)} 个页面组合，"
              f"{len(spec['scenarios'])} 个场景，{count} 步，格式检查通过")
    except (ValueError, OSError, TypeError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
