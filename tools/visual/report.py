# SPDX-License-Identifier: GPL-3.0-or-later
"""生成可直接打开的离线报告，浏览时只载入当前页的控件图。"""
import json
from pathlib import Path


def write_report(root: Path, data: dict):
    # 错误信息可能包含任意文本，避免结束 JSON 脚本元素。
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    (root / "index.html").write_text(PAGE.replace("__DATA__", payload), encoding="utf-8")


PAGE = """<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ThemeBridge 控件视觉对照</title>
<style>
:root {color-scheme:light dark; font:15px/1.5 system-ui,sans-serif; --line:#8885}
body {margin:auto; max-width:1120px; padding:1rem; overflow-wrap:anywhere}
h1 {font-size:1.6rem; margin:0}
p {margin:.4rem 0}
form, nav {display:flex; align-items:center; flex-wrap:wrap; gap:.6rem; margin:1rem 0}
select, button {font:inherit; max-width:100%; padding:.25rem .5rem; border:1px solid var(--line); border-radius:6px}
output {margin-right:auto}
article {padding:1rem 0; border-top:1px solid var(--line)}
section {display:grid; grid-template-columns:repeat(3,1fr); gap:1rem; text-align:center}
img {display:block; width:100%; max-width:100%; margin:.25rem auto; height:auto}
a {color:LinkText}
.bad {background:#bb252518; padding:.25rem .5rem; border-left:4px solid #c9333d}
@media(max-width:700px) {section {grid-template-columns:1fr; gap:.25rem}}
</style>
<h1>控件视觉对照</h1>
<p id="summary"></p>
<div id="errors" class="bad" hidden></div>
<form id="filters">
<label><input type="checkbox" id="failed">只看失败</label>
<label><input type="checkbox" id="limited">只看框架限制</label>
<button type="reset">重置</button>
</form>
<nav><output id="count"></output><button id="prev">上一页</button><button id="next">下一页</button></nav>
<main></main>
<noscript>请启用 JavaScript 以筛选对照图。</noscript>
<script type="application/json" id="results">__DATA__</script>
<script>
const $ = selector => document.querySelector(selector);
const data = JSON.parse($("#results").textContent);
const rows = data.comparisons.sort((a,b) => b.failed - a.failed);
const names = {
    adw:"原生 libadwaita", gtk3:"GTK 3", gtk4:"GTK 4", qt5:"Qt 5 Widgets", qt6:"Qt 6 Widgets", quick:"Qt 6 Quick",
    kirigami:"Qt 6 Kirigami", layers:"三栏分区", changed:"切换导航和标签", reverse:"侧栏内嵌分栏", isolated:"独立分栏",
    rtl:"从右到左", contrast:"同框架高对比度标准",
    reading:"阅读清单", narrow:"窄窗", first:"首行", last:"末行", reset:"重置",
    button:"普通按钮", suggested:"主按钮", slider:"滑块", switch:"开关", search:"搜索框",
    entry:"输入框", selected:"选中行", toggle:"选中的切换按钮", header:"标题栏", toolbar:"工具栏",
    sidebar:"导航侧栏", tabs:"标签页", menu:"菜单栏", columns:"表头", scrollbar:"滚动条", linked:"连体按钮",
    titlebuttons:"窗口按钮", minimize:"最小化", maximize:"最大化", close:"关闭窗口",
    libadwaita:"libadwaita 叠加样式", distinct:"应有差异", official:"官方原图（零容差）", variant:"同变体 libadwaita",
    canvas:"同底色原生控件（零容差）",
    normal:"常态", hover:"悬停", pressed:"按下", focus:"键盘焦点", disabled:"禁用", off:"关闭",
    preview:"隔离预览", native:"原生 libadwaita", baseline:"历史基线", equivalent:"同样式参考"
};
function add(parent, tag, text="") {
    const node = document.createElement(tag);
    node.textContent = text;
    parent.append(node);
    return node;
}
const failures = rows.filter(row => row.failed).length;
const limited = rows.filter(row => row.limitation).length;
$("#summary").textContent = "提交 " + data.commit.slice(0,12) + (data.dirty ? "，含未提交改动" : "") +
    (data.normalOnly ? "，仅常态" : "") + "，默认通道容差 " + data.tolerance + "，共 " + rows.length + " 组，失败 " + failures + " 组，错误 " + data.errors.length + " 条，框架限制 " + limited + " 组";
if (data.uninstalledFrameworks?.length)
    $("#summary").textContent += "，未安装 " + data.uninstalledFrameworks.map(key => names[key]).join("、");
$("#errors").hidden = !data.errors.length;
for (const error of data.errors) add($("#errors"), "p", error);

const form = $("#filters"), size = 12;
const fields = {case:"场景", framework:"框架", control:"控件", state:"状态", kind:"参考"};
for (const [key,title] of Object.entries(fields)) {
    const select = document.createElement("select");
    select.name = key;
    select.setAttribute("aria-label", title);
    select.add(new Option("全部" + title, ""));
    for (const value of new Set(rows.map(row => row[key]))) select.add(new Option(names[value] || value, value));
    form.insertBefore(select, form.querySelector("label"));
}

function show(row) {
    const item = add($("main"), "article");
    const heading = add(item, "strong", [row.case, names[row.framework], names[row.control], names[row.state]].join(" / "));
    if (row.failed) heading.className = "bad";
    const rate = (100 * row.changed / row.pixels).toFixed(2);
    add(item, "p", (row.failed ? "失败，" : "") + "差异 " + row.changed + " / " + row.pixels +
        " 像素（" + rate + "%），最大通道差 " + row.maxDelta + "，通道容差 " + row.tolerance);
    const platform = data.probes?.[row.case + "/" + row.framework]?.kirigami;
    if (platform) add(item, "p", "平台主题　窗口 " + platform.window + "，标题栏 " + platform.header +
        "，卡片 " + platform.card + "，圆角 " + platform.radius + "，单侧内边距 " + platform.padding);
    if (row.limitation) add(item, "p", row.limitation);
    for (const problem of row.problems || []) add(item, "p", problem);
    const images = add(item, "section");
    for (const [key,title] of [["reference",names[row.kind]], ["actual","实测"], ["diff","差异图"]]) {
        const parts = row[key].split("/");
        if (parts.includes("..") || parts.includes("") || !row[key].endsWith(".png")) {
            add(images, "span", "图片路径无效");
            continue;
        }
        const link = add(images, "a", title);
        link.title = row[key];
        link.href = parts.map(encodeURIComponent).join("/");
        const img = add(link, "img");
        if (!["reading", "layers"].includes(row.control)) img.style.maxWidth = "256px";
        img.alt = title + "原图";
        img.src = link.href;
    }
}
function render(start=0) {
    const onlyFailed = $("#failed").checked;
    const filters = [...new FormData(form)].filter(([key,value]) => value);
    const matches = rows.filter(row => (!onlyFailed || row.failed) && (!$("#limited").checked || row.limitation) &&
        filters.every(([key,value]) => value === row[key]));
    $("#count").textContent = matches.length ? (start+1) + " 至 " + Math.min(start+size,matches.length) +
        "，共 " + matches.length + " 组" : "没有符合条件的对照图";
    $("#prev").disabled = start === 0;
    $("#next").disabled = start + size >= matches.length;
    $("#prev").onclick = () => render(start-size);
    $("#next").onclick = () => render(start+size);
    $("main").replaceChildren();
    matches.slice(start, start+size).forEach(show);
}
form.onchange = () => render();
form.onreset = () => queueMicrotask(() => render());
render();
</script>
</html>
"""
