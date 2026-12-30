# SPDX-License-Identifier: GPL-3.0-or-later
"""逐个业务对象追溯状态，保留只见到标记但不能证明操作的帧。"""
from collections import Counter, defaultdict
import os

from ..workspace.matrix import case_key
from ..workspace.exercise import evidence, plan
from ..workspace.replay.session import FRONTENDS
from ..workspace.spec.validate import load_manifest
from . import interactions


def replay_proof(frames, index, name, flag):
    """常规回放的输入与补测协议不同。只采用有对应输入和反馈的动态状态。"""
    item = frames[index]
    state, event = item["state"], item["input"]
    if not state["active"] or name == "tooltip" or flag not in replay_flags(item, name):
        return []
    if flag in evidence.STATIC:
        return evidence.expected_error(frames, name, [index])
    if not index:
        return []
    previous = frames[index-1]
    old = previous["state"]
    if (previous["xid"] != item["xid"] or event.get("beforeXid") != item["xid"]
            or not old["active"] or old["page"] != state["page"] or not evidence.visible(old, name)):
        return []
    prior = evidence.flags(old, name)
    action = event["action"]
    target = event.get("target")
    if flag == "focused" and state["focus"] == name and old["focus"] != name:
        if item.get("scenario") == "form-draft" and item.get("step") in interactions.NAVIGATION:
            return [index-1, index] if interactions.navigation(previous, item, name) else []
        if (action == "tab-to" and target == name and event.get("tabs", [])[-1:] == [name]
                and interactions.transition(previous, item)):
            return [index-1, index]
        if (action == "key" and event.get("keys") == "Tab" and item.get("step") == "tab"
                and state["page"] == "preferences" and name == "notify" and old["focus"] == "nav.network"
                and "focused" in evidence.flags(old, "nav.network")
                and old["values"].get("section") == state["values"].get("section") == "network"
                and (item["scenario"], target) in (("handoff", None), ("form-draft", "nav.network"))
                and interactions.transition(previous, item)):
            return [index-1, index]
    if target != name:
        return []
    if flag == "selection" and old["focus"] == state["focus"] == name and flag not in prior:
        if action == "select-all" or interactions.draft_selection(previous, item, name):
            return [index-1, index]
    if flag == "drag" and action == "drag":
        # 连续操作和文件专项各自已复核拖动路径、对象与业务变化。
        return [index-1, index]
    base = flag.removeprefix("selected-")
    if action in ("hover", "press") and base == ("hover" if action == "hover" else "pressed"):
        current = evidence.flags(state, name)
        if base not in current or flag != base and "selected" not in current:
            return []
        point = event.get("pointPx", [])
        if (len(point) == 2 and base not in prior and (flag == base or "selected" in prior)
                and evidence.contains(previous, name, point) and evidence.contains(item, name, point)):
            return [index-1, index]
    return []


def replay_flags(item, name):
    states = evidence.flags(item["state"], name)
    if "selected" in states:
        states.update("selected-" + k for k in ("hover", "pressed") if k in states)
    if item["input"].get("action") == "drag" and item["input"].get("target") == name:
        states.add("drag")
    return states


class Coverage:
    def __init__(self, output):
        self.output = output
        self.catalog = plan.catalog(load_manifest())
        self.results = {key: {flag: {} for flag in row["missing"]} for key, row in self.catalog.items()}
        self.conditions = defaultdict(set)
        self.reviews = []
        self.replaced = 0

    def replay(self, section, folder, data, checks):
        case = data["options"]
        path = os.path.relpath(folder, self.output)
        group = case["framework"], case["layout"]
        # 文件和编辑专项各自执行固定的宽窄切换，没有常规矩阵的 sizes 开关。
        common_case = case_key({"sizes": False, **case}).split("/", 1)[1]
        hits = []
        for i, item in enumerate(data["steps"]):
            state = item["state"]
            closed = interactions.popup(data["steps"], i)
            if closed:
                name, states = closed
                key = (*group, state["page"], name)
                if key not in self.results:
                    key = (*group, "layout", name)
                for flag in states:
                    hit = dict(status="observed", frames=[i-2, i-1, i], step=item["step"],
                               image=f'{path}/{item["screenshot"]}',
                               openedImage=f'{path}/{data["steps"][i-1]["screenshot"]}')
                    hits.append((key, flag, hit))
            for name in state["objects"]:
                key = (*group, state["page"], name)
                if key not in self.results:
                    key = (*group, "layout", name)
                if key not in self.results or not evidence.visible(state, name):
                    continue
                for flag in self.results[key].keys() & replay_flags(item, name):
                    proof = replay_proof(data["steps"], i, name, flag)
                    hit = dict(status="observed" if proof else "unconfirmed", frames=proof or [i],
                               step=item["step"], image=f'{path}/{item["screenshot"]}')
                    hits.append((key, flag, hit))
        # 输入或判据异常时整案不纳入，避免复核中途留下半份证据。
        for key, flag, hit in hits:
            result = self.results[key][flag]
            if section not in result or result[section]["status"] != "observed":
                result[section] = hit
            if hit["status"] == "observed":
                self.conditions[key, flag].add((section, common_case, hit["step"]))
        if checks:
            self.reviews.append(dict(path=path, options=case, checks=checks,
                                     images={s["step"]: s["screenshot"] for s in data["steps"]}))

    def exercise(self, root, rows):
        for row in rows:
            key = plan.key(row)
            section = "arrows" if "arrows" in row else "exercise"
            for flag, result in row.get("arrows", row["results"]).items():
                sources = self.results[key][flag]
                current = dict(result, batch=os.path.relpath(root/row["batch"], self.output))
                if section == "arrows" and "image" in current:
                    current["image"] = os.path.relpath(root/row["batch"]/current["image"], self.output)
                elif section == "exercise" and flag in row["evidence"]:
                    current["image"] = os.path.relpath(root/row["evidence"][flag], self.output)
                if "issue" in row:
                    current["issue"] = row["issue"]
                if section in sources:
                    self.replaced += 1
                sources[section] = current

    def finish(self):
        rows, comparisons = [], {}
        counts, by_flag, by_group = Counter(), defaultdict(Counter), defaultdict(Counter)
        by_source, exercise, arrows = Counter(), Counter(), Counter()
        diagnoses = defaultdict(Counter)
        for key, states in self.results.items():
            row = dict(self.catalog[key], results={}, missing=[], evidence={})
            rows.append(row)
            framework, layout, page, name = key
            for flag, sources in states.items():
                latest = sources.get("exercise", {})
                if latest:
                    exercise[latest["status"]] += 1
                direction = sources.get("arrows")
                if direction:
                    arrows[direction["status"]] += 1
                    if direction["status"] == "error" or latest.get("status", "not-run") == "not-run":
                        latest = direction
                observed = [k for k, v in sources.items() if v["status"] == "observed"]
                by_source.update(observed)
                status = latest.get("status", "not-run")
                if observed and status != "error":
                    status = "observed"
                    row["evidence"][flag] = sources[observed[0]]["image"]
                else:
                    row["missing"].append(flag)
                    if "diagnosis" in latest:
                        diagnoses[latest["diagnosis"]["reason"]][framework] += 1
                    if status == "not-run" and any(v["status"] == "unconfirmed" for v in sources.values()):
                        status = "unconfirmed"
                entry = comparisons.setdefault(
                    (layout, page, name, flag), dict(layout=layout, page=page, object=name, state=flag, frameworks={}))
                entry["frameworks"][framework] = status
                row["results"][flag] = dict(sources, status=status)
                counts[status] += 1
                by_flag[flag][status] += 1
                by_group[f"{framework}/{layout}"][status] += 1
        for (layout, page, name, flag), entry in comparisons.items():
            conditions = [self.conditions[(f, layout, page, name), flag] for f in FRONTENDS]
            entry["commonSteps"] = sorted(set.intersection(*conditions))
            entry["exerciseAll"] = all(self.results[f, layout, page, name][flag].get("exercise", {}).get("status")
                                       == "observed" for f in FRONTENDS)
        groups = list(comparisons.values())
        stats = dict(objects=len(rows), states=counts.total(), counts=counts, byFlag=by_flag, byGroup=by_group,
                     bySource=by_source, exercise=exercise, arrows=arrows, diagnoses=diagnoses,
                     comparisons=len(groups), replaced=self.replaced,
                     allObserved=sum(set(g["frameworks"].values()) == {"observed"} for g in groups),
                     commonSteps=sum(bool(g["commonSteps"]) for g in groups),
                     exerciseAll=sum(g["exerciseAll"] for g in groups),
                     mixed=sum("observed" in g["frameworks"].values() and len(set(g["frameworks"].values())) > 1
                               for g in groups))
        return rows, groups, stats
