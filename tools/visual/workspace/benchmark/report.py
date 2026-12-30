# SPDX-License-Identifier: GPL-3.0-or-later
"""只汇总已完整退出并封存的采集，不用失败记录补足每批次数。"""
from hashlib import sha256
from math import ceil

from ..replay.session import write
from ..spec.validate import read_json
from .plan import request, slots
from .paint import check as check_paint
from .stats import ACTIONS, derive, observation_summary, updates, variation


def slot_path(root, slot):
    framework, layout, batch, index = slot
    return root / f"{framework}-{layout}" / f"{batch}-{index:03d}"


def verify(run, req):
    opts = req["options"]
    env = run["environment"]
    if (run["id"] != req["id"] or run["version"] != req["version"] or env["machine"] != req["machine"]
            or env["actionCount"] != req["count"] or any(env[k] != opts[k] for k in ("framework", "layout", "scale"))):
        raise ValueError("记录与采集请求的机器、构建或环境不匹配")
    raw = run["raw"]
    phases = raw["phases"]
    for name in ("cold", "warm", *ACTIONS, "restore", "switch", "cancel"):
        phase = phases[name]
        state = phase["state"]
        if (not state["active"] or state["page"] != ("preferences" if name == "switch" else "transfers")
                or state["pid"] != phases["cold" if name == "cold" else "warm"]["state"]["pid"]
                or any(state[k] != env[k] for k in ("framework", "layout"))
                or state["window"]["scale"] != env["scale"] or not phase["load"]["managed"]):
            raise ValueError(f"{name} 窗口身份、加载或页面不符")
        if name in ACTIONS and len(phase["inputs"]) != req["count"]:
            raise ValueError(f"{name} 操作长度不符")
        if name in ("cold", "warm") and not updates(phase):
            raise ValueError(f"{name} 缺少首个窗口更新")
    if phases["cold"]["state"]["pid"] == phases["warm"]["state"]["pid"]:
        raise ValueError("首次和预热后启动复用了同一进程")
    original = phases["warm"]["state"]["window"]["xid"]
    settings = phases["switch"]["state"]["window"]["xid"]
    if ((original != settings) != (env["layout"] == "classic")
            or phases["cancel"]["state"]["window"]["xid"] != original):
        raise ValueError("首选项窗口身份或返回窗口不符")
    if any(sample["pid"] != phases["warm"]["state"]["pid"] for sample in raw["memory"].values()):
        raise ValueError("常驻内存不是同一进程")
    if env.get("paint") != req.get("paint"):
        raise ValueError("应用绘制计时配置不符")
    check_paint(raw, req.get("paint"))
    if any(run[key] != value for key, value in derive(raw).items()):
        raise ValueError("统计结果与原始时点不匹配")


def accepted(root, plan, slot):
    path = slot_path(root, slot)
    marker = path / "accepted.json"
    if not marker.exists():
        return
    entry = read_json(marker)
    attempt = entry["attempt"]
    if type(attempt) is not int or attempt < 1:
        raise ValueError("运行序号无效")
    directory = path / f"try-{attempt}"
    record = directory / "run.json"
    if sha256(record.read_bytes()).hexdigest() != entry["sha256"]:
        raise ValueError(f"{record} 原始数据已变更")
    req = read_json(directory / "request.json")
    if req != request(plan, slot, req["id"]):
        raise ValueError(f"{directory} 采集计划或构建不一致")
    result = read_json(record)
    verify(result, req)
    return result


def summarize(root, plan):
    groups, identifiers, missing = {}, set(), []
    for slot in slots(plan["config"]):
        key, layout, label, _ = slot
        series = groups.setdefault(f"{key}-{layout}", {})
        batch = series.setdefault(label, [])
        run = accepted(root, plan, slot)
        if run is None:
            missing.append(str(slot_path(root, slot).relative_to(root)))
            continue
        if run["id"] in identifiers:
            raise ValueError("运行标识重复")
        identifiers.add(run["id"])
        batch.append(run)
    tables = {}
    for name, series in groups.items():
        expected = plan["config"]["runs"]
        all_runs = sum(series.values(), [])
        if not all_runs:
            continue
        env = all_runs[0]["environment"]
        if any(r["environment"] != env or r["version"] != all_runs[0]["version"] for r in all_runs):
            raise ValueError(f"{name} 两批环境或版本不一致")
        batches = {}
        for label, runs in series.items():
            if not runs:
                continue
            metrics = observation_summary(runs)
            if len(runs) != expected:
                for entry in metrics.values():
                    entry["ready"] = False
            batches[label] = dict(ids=[r["id"] for r in runs], metrics=metrics)
        diff = variation(batches["A"]["metrics"], batches["B"]["metrics"]) if len(batches) == 2 else {}
        diagnostics = {}
        for action in ACTIONS:
            series_data = [r["raw"]["phases"][action] for r in all_runs]
            diagnostics[action] = dict(
                unobserved=[r[action]["unobserved"] for r in all_runs],
                maxDispatchLateMs=[max(e["sentNs"] - e["scheduledNs"] for e in phase["inputs"]) / 1e6
                                   for phase in series_data],
                unsettled=sum(not phase["settled"] for phase in series_data))
        if env.get("paint"):
            writes = []
            for run in all_runs:
                seen = set()
                for frame in run["raw"]["paint"]["frames"]:
                    if frame["xid"] in seen:
                        writes.append(frame["previousWriteNs"])
                    seen.add(frame["xid"])
            writes.sort()
            diagnostics["switch"] = dict(
                indices=[r["switchFrames"] for r in all_runs],
                insufficientIntervals=sum(None in r["switchFrames"].values() for r in all_runs),
                unsettled=sum(not r["raw"]["phases"]["switch"]["settled"] for r in all_runs))
            diagnostics["paint"] = dict(method=env["paint"], writes=len(writes),
                                         writeP95Us=writes[ceil(.95 * len(writes)) - 1]/1000 if writes else None,
                                         writeMaxUs=writes[-1]/1000 if writes else None)
            for action in ACTIONS:
                counts = [len(r[action]["frameIndices"]) for r in all_runs]
                diagnostics[action]["applicationFrames"] = counts
                diagnostics[action]["insufficientIntervals"] = sum(n < 2 for n in counts)
        tables[name] = dict(environment=env, version=all_runs[0]["version"], batches=batches, variation=diff,
                            diagnostics=diagnostics, over=[key for key, item in diff.items() if item["over"]])
    limits = ["首次启动使用新用户目录，不清除文件系统页缓存",
              "XDamage 更新间距与输入至下次更新仅为窗口服务器观察值",
              "缺少指标或不足五次时不判定波动，采集完成不代表性能通过"]
    if plan["config"].get("paint"):
        limits.extend(["应用帧只比较同一绘制方法和场景，不代表物理显示帧或 GPU 耗时",
                       "写入耗时不包括所有计时开销，未观察到的帧不由窗口更新补足"])
    else:
        limits.append("未采集应用帧间距与重绘区间")
    gaps = []
    if plan["config"].get("paint"):
        for name, table in tables.items():
            for key in (*ACTIONS, "switch"):
                action = table["diagnostics"][key]
                if action["insufficientIntervals"] or action["unsettled"]:
                    gaps.append(dict(group=name, action=key, insufficient=action["insufficientIntervals"],
                                     unsettled=action["unsettled"]))
    report = dict(status="pending", complete=not missing, missing=missing, validPairs=len(identifiers),
                  applicationFrames=dict(requested=bool(plan["config"].get("paint")), gaps=gaps,
                                         complete=bool(plan["config"].get("paint")) and not (missing or gaps)),
                  groups=tables, precisionOk=False, limits=limits)
    write(root / "report.json", report)
    return report
