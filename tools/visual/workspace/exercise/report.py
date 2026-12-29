# SPDX-License-Identifier: GPL-3.0-or-later
"""由原始操作重新计算覆盖。报告不直接采信工作进程的成功字段。"""
from collections import Counter
from html import escape

import cairo

from ..replay.session import write
from ..spec.validate import read_json, require
from . import evidence, plan

LABELS = {"observed": "已观察", "not-run": "未执行", "invisible": "对象不可见", "clipped": "目标被裁剪",
          "disabled": "目标禁用", "no-feedback": "未得到指定反馈", "error": "采集错误"}


def reason(frames, key, flag):
    visible = [f["state"] for f in frames if evidence.visible(f["state"], key)]
    if not visible:
        return "clipped" if any(key in f["state"]["objects"] for f in frames) else "invisible"
    if all("disabled" in evidence.flags(state, key) for state in visible) and flag not in ("disabled", "inactive"):
        return "disabled"
    if flag in evidence.STATIC:
        return "no-feedback"
    actions = {"hover": "hover", "selected-hover": "hover", "pressed": "press", "selected-pressed": "press",
               "release-outside": "release", "pointer": "hover", "drag": "drag", "selection": "select-all",
               "inactive": "deactivate", "focused": "tab", "dismiss": "escape", "refocus": "escape"}
    for frame in frames:
        event = frame["input"]
        if event["action"] == actions[flag] and (event.get("target") == key or
                flag in ("focused", "inactive") and evidence.visible(frame["state"], key)):
            return "no-feedback"
    return "not-run"


def batch_request(batch, spec, stamp):
    identity = {k: stamp[k] for k in ("workspace", "core", "commit")}
    return dict(batch=batch, options=plan.options(spec, batch), build=stamp["builds"][batch["framework"]],
                identity=identity)


def summarize(root, spec, stamp):
    catalog = plan.check(spec)
    rows, errors, runs = [], {}, set()
    for index, batch in enumerate(spec["batches"]):
        location = f"batches/{index:04d}"
        folder = root/location
        report = None
        if folder.exists():
            try:
                request = batch_request(batch, spec, stamp)
                report = evidence.audit(folder, request, request["build"])
                require(report["run"] not in runs, location, "运行重复")
                runs.add(report["run"])
            except (KeyError, ValueError, OSError, RuntimeError, TypeError, IndexError, cairo.Error, AttributeError) as error:
                report = None
                result = folder/"result.json"
                errors[location] = str(error)
                if result.is_file():
                    try:
                        errors[location] = read_json(result).get("error") or str(error)
                    except (OSError, ValueError, AttributeError):
                        pass
        for target in batch["targets"]:
            name = target["object"]
            row = dict(catalog[plan.key(target)], batch=location, evidence={}, missing=[], results={})
            if name in evidence.EXPECTED:
                trigger, field, value = evidence.EXPECTED[name]
                row["expectedError"] = dict(trigger=trigger, field=field, value=value)
            for flag in target["states"]:
                status = "error" if location in errors else "not-run"
                steps = []
                if report:
                    frames = report["frames"]
                    steps = evidence.proof(frames, name, flag)
                    status = "observed" if steps else reason(frames, name, flag)
                    if name in report["issues"]:
                        row["issue"] = report["issues"][name]
                    if steps:
                        row["evidence"][flag] = f'{location}/{frames[steps[-1]]["screenshot"]}'
                if not steps:
                    row["missing"].append(flag)
                row["results"][flag] = dict(status=status, frames=steps)
            rows.append(row)
    counts = Counter(r["status"] for row in rows for r in row["results"].values())
    expected = [dict(batch=r["batch"], object=r["object"], observed=list(r["evidence"]),
                     missing=r["missing"]) for r in rows if "expectedError" in r]
    summary = dict(batches=len(spec["batches"]), audited=len(runs), objects=len(rows),
                   states=sum(counts.values()), counts=counts, expectedErrors=expected, errors=errors)
    write(root/"coverage.json", rows)
    write(root/"summary.json", summary)
    render(root, rows, summary)
    return summary


def render(root, rows, summary):
    html = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>实窗状态补测</title>',
            '<style>body{font:16px/1.6 system-ui;margin:2em;color:#193040}td,th{padding:.6em;'
            'vertical-align:top;text-align:left;border-bottom:1px solid #bbb}a{color:#135b92}</style>',
            '<h1>实窗状态补测</h1><a href="plan.json">原计划</a>　<a href="coverage.json">对象与帧号</a>　'
            '<a href="summary.json">批次与错误</a><p>已观察只代表这一序列取得对应反馈，视觉质量另行评审。</p>',
            '<p>' + '　'.join(f"{LABELS[k]} {v}" for k, v in summary["counts"].items()) + '</p>',
            '<table><tr><th>框架与布局</th><th>对象</th><th>已观察的末帧</th><th>待补</th></tr>']
    for row in rows:
        name = escape(row["page"] + " / " + row["object"])
        if "expectedError" in row:
            name += "（预期错误提示）"
        file = row["batch"]+"/result.json"
        if (root/file).is_file():
            name = f'<a href="{file}">{name}</a>'
        seen = " ".join(f'<a href="{url}">{flag}</a>' for flag, url in row["evidence"].items())
        missing = "，".join(f'{flag} {LABELS[row["results"][flag]["status"]]}' for flag in row["missing"])
        issue = escape(row.get("issue", ""))
        html.append(f'<tr><td>{row["framework"]} {row["layout"]}</td><td>{name}</td>'
                    f'<td>{seen}</td><td>{missing} {issue}</td></tr>')
    (root/"index.html").write_text("\n".join([*html, "</table></html>"]), encoding="utf-8")
