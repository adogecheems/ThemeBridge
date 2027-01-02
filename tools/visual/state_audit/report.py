# SPDX-License-Identifier: GPL-3.0-or-later
"""链接原操作和整窗图。对比状态可复查性与几何、焦点、取色偏差。"""
from collections import Counter, defaultdict
from html import escape
from urllib.parse import quote

from ..workspace.exercise.report import LABELS as ORIGINAL_LABELS
from ..workspace.replay.session import FRONTENDS, write
from ..workspace.report import FILTERS, SCRIPT, STATUS, page, show


LABELS = dict(ORIGINAL_LABELS, unreached="Tab 未到目标", transit="Tab 仅经过目标")
SOURCES = {"matrix": "常规", "journeys": "连续", "files": "文件", "editor": "编辑", "arrows": "方向键", "exercise": "补测"}


def measurements(records):
    totals, parts = Counter(), defaultdict(Counter)
    examples = {}
    for record in records:
        framework = record["options"]["framework"]
        for key, check in record["checks"].items():
            status = check["status"]
            totals[status] += 1
            if status not in ("difference", "missing"):
                continue
            parts[key][framework] += 1
            detail = next((v for v in check.get("checks", {}).values() if v["status"] == status), check)
            examples.setdefault(key, dict(path=record["path"], status=status, detail=detail))
    return dict(counts=totals, problems=parts, examples=examples)


def link(path, label):
    return f'<a href="{quote(path)}">{escape(label)}</a>'


def table(headers, rows):
    return ('<article><table><thead><tr>' + "".join(f"<th>{escape(h)}</th>" for h in headers)
            + '</tr></thead><tbody>' + "".join(f'<tr>{"".join(f"<td>{c}</td>" for c in cells)}</tr>'
                                               for cells in rows) + '</tbody></table></article>')


def detail(row):
    cells = [row["framework"] + " / " + row["layout"], row["page"] + " / " + row["object"]
             + "<br><small>" + escape(row["check"] or "") + "</small>"]
    for section in SOURCES:
        labels = []
        for flag, entry in row["results"].items():
            hit = entry.get(section)
            if not hit:
                continue
            if "image" in hit:
                text = flag if hit["status"] == "observed" else flag + "（仅标记）"
                if "openedImage" in hit:
                    labels.append(link(hit["openedImage"], "打开") + " → " + link(hit["image"], text))
                else:
                    labels.append(link(hit["image"], text))
            elif hit["status"] != "not-run" or "diagnosis" in hit:
                label = flag + " " + LABELS[hit["status"]]
                if "review" in hit:
                    label += "（原判为" + LABELS[hit["rawStatus"]] + "，" + escape(hit["review"]) + "）"
                if "diagnosis" in hit:
                    detail = hit["diagnosis"]
                    frames = "、".join(map(str, detail["frames"]))
                    label += "（" + link(hit["batch"]+"/result.json", detail["reason"]+"，帧 "+frames) + "）"
                labels.append(label)
        cells.append("，".join(labels))
    missing = [flag + " " + LABELS[row["results"][flag]["status"]] for flag in row["missing"]]
    cells.append("缺测 " + "，".join(missing) if missing else "已观察")
    return cells


def render(output, summary, rows, groups, reviews):
    write(output/"coverage.json", rows)
    write(output/"comparisons.json", groups)
    write(output/"measurements.json", reviews)
    write(output/"summary.json", summary)
    page(output/"coverage.html", "逐控件状态",
         '<nav><a href="index.html">汇总</a><a href="coverage.json">来源和帧号</a></nav>'
         '<h1>逐控件状态</h1><p>点击状态名查看原图。仅标记代表缺少验证该操作所需的连续证据。</p>'
         + FILTERS.replace("<option>失败</option><option>有偏差</option>", "<option>采集错误</option>")
         .replace("<option>原生</option>", "<option>仅标记</option>")
         + table(["框架和布局", "页面和控件", *SOURCES.values(), "待补"], map(detail, rows)) + SCRIPT)
    stats = summary["coverage"]
    measured = summary["visual"]
    cases = summary["replays"]
    problems = measured["problems"]
    body = ['<h1>七框架状态核验</h1><nav><a href="coverage.html">逐控件原图</a>'
            '<a href="comparisons.json">七端逐项对照</a><a href="measurements.json">几何和取色</a>'
            '<a href="cases.json">逐案复核</a><a href="summary.json">构建、失败和重试</a></nav>',
            f'<p>受测提交 <code>{escape(summary["build"]["commit"])}</code>，'
            f'审计提交 <code>{escape(summary["auditCommit"])}</code></p>',
            f'<p>{stats["objects"]} 个对象，已观察 {stats["counts"]["observed"]}/{stats["states"]} 个适用状态。'
            '按框架、布局、页面、控件和状态去重。独立补测不补齐连续操作，状态反馈不代表绘制达标。</p>',
            table(["回放", "复核完整", "失败", "画面待核", "未执行", "排除原生和高对比后可用"],
                  ([SOURCES[k], v["audited"], v["error"], v.get("review", 0), v["not-run"], v["eligible"]]
                   for k, v in cases.items())),
            '<p>各来源单独核实到的状态数可重叠。'
            + "，".join(f'{label} {stats["bySource"][key]}' for key, label in SOURCES.items()) + '</p>',
            f'<p>补测 {len(summary["exercises"])} 份计划，覆盖前一轮 {stats["replaced"]} 项。'
            '按来源保留末轮补测。方向键与 Tab 各自核对，不互相覆盖。旧轮次的错误另存汇总。</p>',
            table(["末轮补测", *LABELS.values()],
                  [[stats["exercise"].total(), *(stats["exercise"][k] for k in LABELS)]]),
            table(["方向键与鼠标接手", *LABELS.values()],
                  [[stats["arrows"].total(), *(stats["arrows"][k] for k in LABELS)]]),
            '<h2>按框架和状态定位缺项</h2>']
    for label, field in (("框架和布局", "byGroup"), ("状态", "byFlag")):
        body.append(table([label, *LABELS.values()],
                          ([key, *(counts[k] for k in LABELS)] for key, counts in sorted(stats[field].items()))))
    if stats["diagnoses"]:
        body += ['<h2>仍缺证据的补测状态</h2><p>只列可定位到原始帧的缺项。逐控件表可查看原因和帧号。</p>',
                 table(["定位结果", *FRONTENDS],
                       ([escape(reason), *(counts[f] for f in FRONTENDS)]
                        for reason, counts in sorted(stats["diagnoses"].items())))]
    body += [f'<p>跨端共 {stats["comparisons"]} 组。七端均有证据 {stats["allObserved"]} 组，'
             f'仅部分框架有证据 {stats["mixed"]} 组。同一回放条件和步骤均见到 {stats["commonSteps"]} 组，'
             f'同一环境独立补测均见到 {stats["exerciseAll"]} 组。各组可能重叠。</p>',
             '<h2>原图和实测几何复核</h2><p>' + "，".join(f'{STATUS[k]} {v}' for k, v in measured["counts"].items())
             + '。下表按整项检查统计偏差或缺测，点开样例可查操作步骤，完整量值见几何和取色。</p>']
    if "windowManager" in summary:
        extra = summary["windowManager"]
        display = extra["plans"][0]["windowManager"]
        body.append(f'<h2>独立失活复测</h2><p>{escape(display["name"])}，'
                    f'{len(extra["plans"])} 份计划，已选 {extra["targets"]} 项。'
                    '单独复核焦点、客户窗口和控件标记，不并入上方统计。</p>')
        body.append(table(["状态", "所选目标数"],
                          ([LABELS[status], count] for status, count in extra["counts"].items())))
        body.append('<p><a href="summary.json">各项原图路径、批次和窗口管理器记录</a></p>')
    samples = []
    for key in sorted(problems, key=lambda k: -problems[k].total()):
        example = measured["examples"][key]
        samples.append([key, *(problems[key][f] for f in FRONTENDS),
                        link(example["path"]+"/result.json", STATUS[example["status"]])
                        + "<br><small>" + show(example["detail"]) + "</small>"])
    body.append(table(["检查", *FRONTENDS, "一项实测记录"], samples))
    body.append('<p>文件与编辑专项只补充状态证据。上表几何及取色来自常规和连续操作。分数缩放、性能、盲测与普通入口另验。</p>')
    page(output/"index.html", "七框架状态核验", "".join(body))
