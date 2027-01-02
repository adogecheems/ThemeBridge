# SPDX-License-Identifier: GPL-3.0-or-later
"""从已封存的请求和原始时点复算。各组合按实际采集顺序送交预算判定。"""
from collections import defaultdict
import re

from ..workspace.benchmark.paint import SWITCH_HOLD_NS
from ..workspace.benchmark.plan import digest, slots
from ..workspace.benchmark.report import accepted, slot_path
from ..workspace.benchmark.stats import ACTIONS
from ..workspace.measure.geometry import number
from ..workspace.measure.performance import assess_performance, summarize_batch
from ..workspace.replay.launch import verify_load
from ..workspace.replay.session import ROOT
from ..workspace.spec.validate import read_json


SWITCH = {"feedbackMs": "按下后缺少完整应用帧", "completeMs": "松开后缺少目标窗口完整应用帧"}


def paint_metric(key):
    return key in SWITCH or key.partition(".")[0] in ACTIONS


def check_environment(run, config, build, *, gtk4_delivery=None):
    env, raw = run["environment"], run["raw"]
    if env["data"] != build["spec"] or run["load"] != raw["loadStart"][0]:
        raise ValueError("数据或起始负载与原始记录不符")
    for key in ("renderer", "theme", "screenPx", "font", "xDamage"):
        if not env[key] or env[key] != raw["display"][key]:
            raise ValueError(f"显示环境不一致 {key}")
    rates = re.findall(r"\s(\d+(?:\.\d+)?)\*", raw["display"]["xrandr"])
    if len(rates) != 1 or float(rates[0]) != env["refreshHz"] or env["refreshHz"] <= 0:
        raise ValueError("环境刷新率与活动显示模式不符")
    options = dict(framework=env["framework"], style=config["style"], native=False, high_contrast=False)
    for phase in raw["phases"].values():
        load = phase["load"]
        mapped = {ROOT / path for path in load["mapped"]}
        if load != verify_load(options, env["theme"], phase["state"], mapped, recorded_gtk4=gtk4_delivery):
            raise ValueError("记录的插件映射与窗口样式不一致")
        versions = {k: load[k] for k in ("gtkVersion", "qtVersion", "adwVersion") if k in load}
        if not versions or versions != env["toolkit"]:
            raise ValueError("框架版本不符")


class Evidence:
    def __init__(self):
        self.ids = set()
        self.latest = 0
        self.series = defaultdict(lambda: defaultdict(list))
        self.order = []
        self.gaps = defaultdict(dict)

    def add(self, root, manifest, slot, side):
        key, layout, batch, index = slot
        group = f"{key}-{layout}"
        path = slot_path(root, slot)
        run = accepted(root, manifest, slot)
        if run is None:
            raise ValueError(f"缺少完整退出记录 {path}")
        if not run["id"] or run["id"] in self.ids:
            raise ValueError(f"运行标识缺失或重复 {path}")
        self.ids.add(run["id"])
        marker = read_json(path / "accepted.json")
        start, end = marker["startedUtcSeconds"], marker["endedUtcSeconds"]
        if not (number(start) and number(end) and 0 < start < end):
            raise ValueError(f"采集起止时刻无效 {path}")
        # 旧版填补失败项时可能跨批次。新对照与复测严格按计划串行，不跳过失败项。
        if batch in ("C", "D") and start < self.latest:
            raise ValueError(f"采集重叠或乱序 {path}")
        self.latest = max(self.latest, end)
        self.order.append(dict(group=group, batch=batch, side=side, index=index, id=run["id"], **marker))
        check_environment(run, manifest["config"], manifest["builds"][key],
                          gtk4_delivery=manifest["protocol"].get("gtk4Delivery"))
        series = self.series[group]
        if series and series["A"][0]["environment"] != run["environment"]:
            raise ValueError(f"{group} 的环境或采集方式发生变化")
        raw = run.pop("raw")
        period = round(1e9 / run["environment"]["refreshHz"])
        gaps = self.gaps[group]
        if "paint" in raw:
            for metric, reason in SWITCH.items():
                if run[metric] is None:
                    gaps[metric] = reason
        else:
            # 已复核 XDamage 原始时点。窗口更新不能进入切换预算或波动校准。
            for metric in SWITCH:
                run[metric] = None
        for action in (*ACTIONS, "switch"):
            phase = raw["phases"][action]
            for i, event in enumerate(phase["inputs"]):
                late = event["sentNs"] - i * period
                if event["scheduledNs"] != i * period or late < 0:
                    raise ValueError("输入排程与实际刷新率不符")
                if action == "switch" and "paint" in raw:
                    # 超过采集器规定的按住时长也会直接计入切换耗时。
                    late = max(late, event["releaseSentNs"] - event["sentNs"] - SWITCH_HOLD_NS)
                if late >= period:
                    gaps[action] = "输入迟到至少一个刷新周期"
            if not phase["settled"]:
                gaps[action] = "操作结束时窗口仍有更新"
            if action in ACTIONS and "paint" in raw and not run[action]["intervalsMs"]:
                gaps[action] = "同一操作不足两帧"
        series[batch].append(run)

    def baseline(self, directory, manifest):
        for slot in slots(manifest["config"]):
            self.add(directory, manifest, slot, "old")
        chronological = sorted(self.order, key=lambda row: row["startedUtcSeconds"])
        if any(a["endedUtcSeconds"] > b["startedUtcSeconds"] for a, b in zip(chronological, chronological[1:])):
            raise ValueError("旧版基线存在重叠运行")
        for series in self.series.values():
            for runs in series.values():
                summarize_batch(runs)
        return digest(self.order)

    def report(self, plan):
        smoke = plan["smoke"]
        groups, repeat = {}, []
        for group, runs in self.series.items():
            if smoke:
                groups[group] = dict(status="smoke", reason="仅核对入口和采集顺序")
                continue
            assessment = assess_performance(runs["A"], runs["B"], runs["C"], runs.get("D"),
                                            precision_ok=True)
            checks = assessment["checks"]
            paint = bool(runs["A"][0]["environment"].get("paint"))
            gaps = self.gaps[group]
            for key, check in checks.items():
                action = "switch" if key in SWITCH else key.partition(".")[0]
                reason = gaps.get(action) or gaps.get(key)
                if not paint and key in SWITCH:
                    reason = "XDamage 只能观察窗口更新"
                elif paint and not paint_metric(key):
                    reason = "启动与内存另用未插桩批次"
                elif not paint and action in ACTIONS:
                    reason = "未采集应用帧"
                check["precisionOk"] = not reason
                if reason:
                    check.update(status="pending", reason=reason)
            eligible = {k: v for k, v in checks.items() if paint_metric(k) == paint}
            review = [k for k, v in eligible.items() if v["precisionOk"] and
                      v["calibration"]["over"] is False and v["comparison"]["over"] and not v["repeat"]]
            if review:
                repeat.append(group)
            groups[group] = dict(environment=runs["A"][0]["environment"], checks=checks,
                                 status=status(checks), scopeStatus=status(eligible), needsRepeat=review,
                                 unstable=[k for k, v in eligible.items() if v["calibration"]["over"]])
        return dict(plan=digest(plan), order=self.order, groups=groups, needsRepeat=repeat,
                    status="smoke" if smoke else status(groups),
                    scopeStatus="smoke" if smoke else status(groups, "scopeStatus"))


def status(items, key="status"):
    states = {item[key] for item in items.values()}
    return "fail" if "fail" in states else "pass" if states == {"pass"} else "pending"
