# SPDX-License-Identifier: GPL-3.0-or-later
"""把每一步的预期、操作和原图连到一起。采集结论与视觉检查分别显示。"""
from collections import Counter
from html import escape
import json
import os

import cairo

from .matrix import attempt_paths, verify_case
from .replay.session import write
from .replay.worker import scenario_for
from .review import Coverage, review
from .spec import validate

STATUS = {"difference": "有偏差", "missing": "缺测", "pass": "符合", "explained": "已说明", "observed": "仅实测"}
CSS = """html{color-scheme:light dark;font:15px/1.6 system-ui,sans-serif;background:light-dark(#f3f5f8,#151921);
color:light-dark(#19253a,#e3eaf5)}body{margin:0 auto;padding:3vw;max-width:1360px}
h1{font-size:clamp(22px,3vw,34px);line-height:1.24;margin:.55em 0}h2{font-size:19px}
nav,footer{display:flex;gap:1.3em;flex-wrap:wrap}a{color:light-dark(#1758a4,#99caff);text-underline-offset:3px}
nav,code,small{font-size:13px}table{border-collapse:collapse;width:100%;text-align:left}
td,th{padding:.55em .9em;border-bottom:1px solid #8088a13b;vertical-align:top}th{position:sticky;top:0;
background:light-dark(#e2e9f4,#272f3d);white-space:nowrap}td{font-variant-numeric:tabular-nums}
section,article{padding:1.3em;margin:1.3em 0;border-radius:14px;background:light-dark(white,#202630)}
article{overflow:auto;padding:0}img{display:block;max-width:100%;height:auto;margin:.8em auto;border-radius:5px}
pre,code{word-break:break-word;white-space:pre-wrap}summary{cursor:pointer}details{margin:.45em 0}
.bad{color:light-dark(#ae2a20,#fe9d8d)}.ok{color:light-dark(#106348,#82d7bb)}
input,select{font:inherit;padding:.4em .65em;border:1px solid #8088a18a;border-radius:7px}
input{min-width:min(400px,70vw)}#filters{display:flex;gap:1em;align-items:center;flex-wrap:wrap}
tr:target{background:#92bfff4d}strong{font-weight:630}.numeric{font-size:1.35em}"""
FILTERS = """<div id="filters"><input type="search" id="q" aria-label="筛选" placeholder="搜索框架、布局、场景或变体">
<select id="s" aria-label="结果"><option value="">全部结果</option><option>失败</option><option>有偏差</option>
<option>缺测</option><option>原生</option></select><output id="count"></output></div>"""
SCRIPT = r"""<script>
const q=document.querySelector('#q'),s=document.querySelector('#s'),rows=[...document.querySelectorAll('tbody tr')];
function show(){let n=0;for(const row of rows){
 const displayed=q.value.toLowerCase().split(/\s+/).every(part=>row.textContent.toLowerCase().includes(part))
                   &&row.textContent.includes(s.value);
 row.hidden=!displayed;if(displayed)n++;}
 document.querySelector('#count').textContent=n+' 条';}
q.addEventListener('input',show);s.addEventListener('change',show);show();
</script>"""


def page(path, title, body):
    text = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{escape(title)}</title><style>{CSS}</style><body>{body}</body></html>')
    temp = path.with_suffix(".html.tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def show(data):
    return escape(json.dumps(data, ensure_ascii=False))


def detail(root, path, key, report, records, manifest):
    scenario = scenario_for(manifest, report["options"])
    expected = [scenario["before"], *(s["expect"] for s in scenario["steps"])]
    summary = [f'<nav><a href="{os.path.relpath(root / "index.html", path)}">全部场景</a>'
               '<a href="result.json">状态与计时</a><a href="measure.json">实测值</a>'
               f'<a href="session.log">运行日志</a></nav><h1>{escape(key)}</h1>']
    if records:
        summary.append('<article><table><thead><tr><th>检查</th><th>预期</th><th>实测</th><th>差值</th>'
                       '<th>结论</th></tr></thead><tbody>')
        for name, rec in records.items():
            for part, check in rec.get("checks", {"": rec}).items():
                cls = {"pass": "ok", "missing": "bad", "difference": "bad"}.get(check["status"], "")
                values = check.get("expected"), check.get("actual", check.get("metrics")), check.get("delta")
                cells = "".join(f'<td>{show(value)}</td>' for value in values)
                summary.append(f'<tr><td>{escape(name)} {escape(part)}</td>{cells}<td class="{cls}">{STATUS[check["status"]]} '
                               f'{escape(check.get("reason",""))}</td></tr>')
        summary.append("</tbody></table></article>")
    for step, expect in zip(report["steps"], expected):
        state = step["state"]
        file = escape(step["screenshot"])
        summary.append(f'<section id="{step["step"]}"><h2>{step["step"]} / {step["page"]}</h2>'
                       f'<p>预期 <code>{show(expect)}</code></p><p>实际焦点 <code>{show(state["focus"])}</code>'
                       f'，状态序号 {state["seq"]}，采样时刻 {step["responseMs"]} ms</p>'
                       f'<details><summary>输入、加载与业务结果</summary><pre>{show(step["input"])}\n'
                       f'{show(step["load"])}\n{show(state["values"])}</pre></details>'
                       f'<a href="{file}"><img src="{file}" loading="lazy" alt="{step["step"]} 实窗原图"></a></section>')
    page(path / "index.html", key, "".join(summary))


def checklist(root, coverage):
    rows = list(coverage.rows())
    write(root / "coverage.json", rows)
    html = ['<nav><a href="index.html">全部场景</a><a href="coverage.json">完整清单</a></nav>'
            '<h1>控件与适用状态</h1><p>链接指向首次观察到该状态的原图。未观察到的状态单列为缺测。'
            '该表不能证明全部命中区或人工交互已经核实。</p>', FILTERS,
            '<article><table><thead><tr><th>框架与布局</th><th>页面与控件</th><th>已观察</th>'
            '<th>待补</th></tr></thead><tbody>']
    for row in rows:
        observed = " ".join(f'<a href="{escape(src)}">{escape(k)}</a>' for k, src in row["evidence"].items())
        missing = "缺测 " + " ".join(row["missing"]) if row["missing"] else ""
        html.append(f'<tr><td>{row["framework"]} {row["layout"]}</td><td>{row["page"]} {row["object"]}<br>'
                    f'<small>{escape(row["check"] or "")}</small></td><td>{observed}</td><td>{missing}</td></tr>')
    page(root / "coverage.html", "控件与适用状态", "".join(html) + "</tbody></table></article>" + SCRIPT)
    return dict(objects=len(rows), unseenStates=sum(len(x["missing"]) for x in rows))


def index(root, result):
    counts = result["measurements"]
    body = [f"""<nav><a href="plan.json">原计划</a><a href="build.json">构建</a><a href="coverage.html">逐控件清单</a>
<a href="results.json">原始汇总</a></nav><h1>传输与设备管理中心</h1>
<section><strong class="numeric">采集 {result['passed']} / {result['total']} 组</strong>
<p>最新一次失败 {len(result.get("failed", []))} 组，未执行 {len(result.get("unattempted", []))} 组，
有重试记录 {len(result.get("retried", []))} 组。</p>
<p>受管起始页 {len(result['pages'])} / {len(result['plannedPages'])}，另有 {result['native']} 组独立原生参照。
筛选结果只覆盖所列计划。下表中的差异对照首轮设计值，每项保留原图和数字。</p>
<p>视觉检查有 {counts.get('difference', 0)} 项偏差，{counts.get('missing', 0)} 项缺测，
{counts.get('observed', 0)} 项只记录实测值。
控件清单中尚有 {result['unseenStates']} 个状态未观察到。操作通过不代表外观、人工盲测或性能达标。</p>
<p>分数倍率、真实触摸与输入法须在支持的会话另测。重绘与内存计量由独立的无截图运行提供。</p></section>""",
            FILTERS, '<article><table><thead><tr><th>框架与布局</th><th>场景</th><th>外观与条件</th>'
            '<th>采集</th><th>视觉检查</th><th>历次记录</th></tr></thead><tbody>']
    for key, row in sorted(result["cases"].items(), key=lambda kv: kv[1]["passed"]):
        f, layout, scene, flags = key.split("/")
        cls = "ok" if row["passed"] else "bad"
        links = " ".join(f'<a href="{escape(p)}/session.log">{i+1}</a>' for i, p in enumerate(row["attempts"]))
        loc = row["attempts"][-1] if row["attempts"] else ""
        if row["passed"]:
            title = f'<a href="{loc}/index.html">{scene}</a>'
            label = f'通过 {row["frames"]} 帧'
        else:
            title = scene
            label = '失败 ' + escape(row["error"]) if row["attempts"] else '未执行'
            if (root / loc / "result.json").exists():
                label += f' <a href="{loc}/result.json">末状态</a>'
            if (root / loc / "failed.png").exists():
                label += f' <a href="{loc}/failed.png">现场</a>'
        marks = "，".join(STATUS[v] + " " + k for k, v in row["checks"].items() if v != "pass")
        if not marks:
            marks = "抽检符合" if row["checks"] else "原生参照" if row["native"] else "仅记录"
        body.append(f'<tr><td>{f} / {layout}</td><td>{title}</td><td>{flags}</td>'
                    f'<td class="{cls}">{label}</td><td>{marks}</td><td>{links}</td></tr>')
    page(root / "index.html", "七框架工作区验证", "".join(body) + "</tbody></table></article>" + SCRIPT)


def publish(root, plan, stamp):
    manifest = validate.load_manifest()
    coverage = Coverage(validate.read_json(validate.ROOT / "manifest.json"))
    counts = Counter()
    result = {"cases": {}, "total": len(plan["cases"]), "passed": 0, "native": 0, "measurements": counts}
    for key, case in plan["cases"].items():
        coverage.plan(case)
        attempts = attempt_paths(root, key)
        locations = [p.relative_to(root).as_posix() for p in attempts]
        row = dict(passed=False, attempts=locations, checks={}, native=case["native"])
        result["cases"][key] = row
        try:
            if not attempts:
                raise ValueError("尚未执行")
            path = attempts[-1]
            report = verify_case(path, case, stamp)
            records = review(path, report)
            write(path / "measure.json", records)
            detail(root, path, key, report, records, manifest)
            coverage.observe(case, report, locations[-1])
            row.update(passed=True, frames=len(report["steps"]), checks={n: r["status"] for n, r in records.items()})
            counts.update(row["checks"].values())
            result["passed"] += 1
            result["native"] += int(case["native"])
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, AttributeError, cairo.Error) as error:
            row["error"] = str(error)
            if attempts and (attempts[-1] / "result.json").is_file():
                try:
                    data = validate.read_json(attempts[-1] / "result.json")
                    if data.get("error"):
                        row["error"] = data["error"]
                except (ValueError, OSError, AttributeError):
                    pass
    result.update(checklist(root, coverage))
    result["unattempted"] = [k for k, row in result["cases"].items() if not row["attempts"]]
    result["failed"] = [k for k, row in result["cases"].items() if row["attempts"] and not row["passed"]]
    result["retried"] = [k for k, row in result["cases"].items() if len(row["attempts"]) > 1]
    result.update(complete=result["passed"] == result["total"], pages=sorted(coverage.pages & coverage.planned),
                  plannedPages=sorted(coverage.planned))
    write(root / "results.json", result)
    index(root, result)
    return result
