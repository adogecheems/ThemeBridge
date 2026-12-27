# SPDX-License-Identifier: GPL-3.0-or-later
"""三栏阅读清单离线对照，图片按当前筛选条件加载。"""
import json
from pathlib import Path


def write_report(root: Path, data: dict) -> None:
    # 错误日志可能包含 HTML 或结束脚本的标签。
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    (root / "index.html").write_text(PAGE.replace("__DATA__", payload), encoding="utf-8")


PAGE = r"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ThemeBridge 三栏阅读清单对照</title>
<style>
:root {color-scheme:light dark; font:15px/1.55 system-ui,sans-serif; --muted:light-dark(#556273,#bac5d4);
  --line:light-dark(#d9e0e7,#414953); --good:light-dark(#116548,#87dfbc); --bad:light-dark(#b02b34,#ff9da3);
  background:light-dark(#f4f6f8,#171a1f); color:light-dark(#192636,#f1f4f9)}
body {max-width:1740px; margin:auto; padding:clamp(14px,2.4vw,42px); overflow-wrap:anywhere}
header, nav, h2, #filters, .links {display:flex; flex-wrap:wrap; align-items:center; gap:10px 16px}
header, nav, h2 {justify-content:space-between}
header > div {max-width:100%}
[hidden] {display:none}
h1 {font-size:1.65rem; margin:0}
h2 {font-size:1.14rem; margin:0 0 12px}
p {margin:5px 0}
small, label, summary, .meta {color:var(--muted); font-size:.89rem}
.panel, article {background:light-dark(white,#22272e); border:1px solid var(--line); border-radius:14px; padding:16px}
.panel {margin:20px 0}
select, button {font:inherit; color:inherit; background:transparent; padding:6px 10px;
  border:1px solid var(--line); border-radius:8px; cursor:pointer; max-width:100%}
label {display:grid; gap:4px; max-width:100%}
select {font-size:1rem; color:CanvasText; background:light-dark(#fff,#22272e)}
select:disabled {opacity:.72; cursor:default}
nav {margin-top:16px; border-top:1px solid var(--line); padding-top:12px}
nav p {flex:1 1 360px}
button[aria-pressed=true] {background:light-dark(#1f476e,#a0caff); color:light-dark(white,#192636); border-color:transparent}
main {display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:16px}
@media(max-width:950px) {main {grid-template-columns:1fr}}
img {width:100%; display:block; outline:1px solid var(--line)}
a {color:light-dark(#125894,#9eccff); text-underline-offset:3px}
.links {margin:12px 0; font-size:.9rem}
.good {color:var(--good)}
.bad {color:var(--bad)}
article.failed {border-color:var(--bad)}
details {margin-top:10px}
summary {cursor:pointer}
dl {display:grid; grid-template-columns:1fr auto; gap:3px 10px; font-size:.9rem; margin:8px 0 0}
dd {margin:0; font-family:monospace}
i {display:inline-block; width:12px; height:12px; border:1px solid #8887; border-radius:4px; margin-right:6px; vertical-align:-2px}
</style>
<header>
  <div><h1>三栏阅读清单对照</h1><small id="version"></small></div>
  <div><p id="totals"></p><label hidden id="jump">定位失败项<select></select></label></div>
</header>
<div id="logs"></div>
<div class="panel">
  <div id="filters"></div>
  <nav><p id="guide"></p><div id="views" role="group" aria-label="查看图片"></div></nav>
</div>
<main aria-live="polite"></main>
<p class="meta">点击截图查看原图。差异像素包含文字和抗锯齿变化，也包含变体预期的染色。请按每项的参考对象和检查结果判断。</p>
<noscript>请启用 JavaScript 查看离线对照。</noscript>
<script type="application/json" id="results">__DATA__</script>
<script>
const $ = selector => document.querySelector(selector);
const data = JSON.parse($("#results").textContent), rows = data.comparisons;
const labels = {
  style:"按变体并排", framework:"按框架并排", standard:"标准", soft:"柔和", enhanced:"染色",
  libadwaita:"libadwaita", gtk3:"GTK 3", gtk4:"GTK 4", qt5:"Qt 5 Widgets", qt6:"Qt 6 Widgets", quick:"Qt 6 Quick",
  light:"浅色", dark:"深色", blue:"蓝色", teal:"青色", green:"绿色", yellow:"黄色",
  orange:"橙色", red:"红色", pink:"粉色", purple:"紫色", slate:"灰蓝色",
  layers:"三栏初始", changed:"切换选中项", reverse:"侧栏内嵌分栏", isolated:"独立分栏", rtl:"从右到左",
  official:"原生 libadwaita（逐像素）", native:"原生 libadwaita", variant:"同变体 libadwaita",
  preview:"同框架预览（逐像素）", contrast:"同框架高对比度标准（逐像素）"
};
const guides = {
  layers:"两组导航与标签栏选中首项。沿纵向核对顶栏、正文和底栏的底色，检查分隔线是否连续。",
  changed:"两组导航与标签栏切至第二项。检查选中反馈是否只出现在新位置。",
  reverse:"libadwaita 专项。侧栏内再次分栏，检查主次侧栏的层次和重复染色。",
  isolated:"libadwaita 专项。检查独立分栏是否保留自己的背景与分隔线。",
  rtl:"libadwaita 专项。从右向左检查主次侧栏、内容区和边线。"
};
function add(parent, tag, text="", cls="") {
  const e = document.createElement(tag);
  e.textContent = text;
  e.className = cls;
  parent.append(e);
  return e;
}
const failures = rows.filter(r => r.failed);
$("#version").textContent = "ThemeBridge / 提交 " + data.commit.slice(0,12) + (data.dirty ? "，含未提交改动" : "");
$("#totals").textContent = `共 ${rows.length} 组，失败 ${failures.length} 组，错误 ${data.errors.length} 条`;
if (failures.length || data.errors.length) $("#totals").className = "bad";
for (const [title, items] of [["错误记录",data.errors], ["部署记录",data.deployments]]) {
  if (!items.length) continue;
  const log = add($("#logs"), "details");
  log.open = items === data.errors;
  add(log,"summary",title + "（" + items.length + "）");
  for (const item of items) add(log,"p",item);
}

const fields = {axis:"对照方式",state:"场景",framework:"框架",style:"变体",contrast:"对比度",
                applied:"来源",accent:"强调色",mode:"外观",scale:"缩放",width:"窗口宽度"};
const axes = {style:["standard","soft","enhanced"],framework:["libadwaita","gtk3","gtk4","qt5","qt6","quick"]};
const controls = {};
let image = "actual";
function name(key, value) {
  if (key === "contrast") return value ? "高对比度" : "普通";
  if (key === "applied") return value ? "隔离应用" : "预览";
  if (key === "scale") return value + "×";
  if (key === "width") return value + " px";
  return labels[value] || value;
}
for (const [key,title] of Object.entries(fields)) {
  const control = controls[key] = add(add($("#filters"),"label",title),"select");
  control.onchange = () => render();
}
for (const [key,title] of Object.entries({actual:"实测",reference:"参考",diff:"差异"})) {
  const button = add($("#views"),"button",title);
  button.value = key;
  button.onclick = () => { image = key; render(); };
}

function path(value) {
  if (!value || !value.endsWith(".png") || value.includes("\\")) return "";
  const parts = value.split("/");
  if (parts.some(s => !s || s === "." || s === "..")) return "";
  return parts.map(encodeURIComponent).join("/");
}
function card(row, title) {
  const item = add($("main"),"article");
  const heading = add(item,"h2",title);
  if (!row) return add(item,"p","此组合未采集","meta");
  item.classList.toggle("failed",row.failed);
  add(heading,"small",row.failed ? "失败" : "通过",row.failed ? "bad" : "good");
  const src = path(row[image]);
  if (src) {
    const link = add(item,"a");
    link.href = src;
    const img = add(link,"img");
    img.alt = title + " " + $("#views button[aria-pressed=true]").textContent;
    img.onerror = () => { link.textContent = "图片加载失败"; };
    img.src = src;
  } else add(item,"p","图片路径无效","bad");
  const links = add(item,"div","","links");
  for (const [key,text] of Object.entries({actual:"原图",reference:"参考图",diff:"差异图"})) {
    if (path(row[key])) add(links,"a",text).href = path(row[key]);
  }
  for (const issue of row.problems) add(item,"p",issue,"bad");
  add(item,"p","对照 " + labels[row.kind]);
  add(item,"p",`差异 ${row.changed.toLocaleString()} / ${row.pixels.toLocaleString()} 像素，最大通道差 ${row.maxDelta}`,"meta");
  const swatches = add(item,"dl");
  for (const [key,color] of Object.entries(row.colors)) {
    add(swatches,"dt",key);
    const value = add(swatches,"dd",color);
    if (/^#[0-9a-f]{6}$/i.test(color)) {
      const sample = document.createElement("i");
      sample.style.backgroundColor = color;
      value.prepend(sample);
    }
  }
}

// 逐项缩小可选范围，保留仍然可用的选择。专项不会误配其他框架的截图。
function render(target={}) {
  let matches = rows;
  const axis = controls.axis.value || "style";
  for (const [key,control] of Object.entries(controls)) {
    control.parentElement.style.display = key === axis ? "none" : "";
    if (key === axis) continue;
    const options = key === "axis" ? Object.keys(axes) : [...new Set(matches.map(r => r[key]))];
    const wanted = String(target[key] ?? control.value);
    control.replaceChildren(...options.map(v => new Option(name(key,v),String(v))));
    if (options.some(v => String(v) === wanted)) control.value = wanted;
    control.disabled = options.length === 1;
    if (key !== "axis") matches = matches.filter(r => String(r[key]) === control.value);
  }
  for (const b of $("#views").children) b.setAttribute("aria-pressed",b.value === image);
  $("#guide").textContent = guides[controls.state.value];
  $("main").replaceChildren();
  for (const value of axes[axis]) {
    const row = matches.find(r => r[axis] === value);
    if (row || (axis === "style" || ["layers","changed"].includes(controls.state.value))) card(row,labels[value]);
  }
}
if (failures.length) {
  $("#jump").hidden = false;
  const select = $("#jump select");
  select.add(new Option("选择失败项",""));
  failures.forEach((r,i) => select.add(new Option([i+1,...Object.keys(fields).slice(1).map(k=>name(k,r[k]))].join(" / "),i)));
  select.onchange = () => {
    if (select.value) render(failures[select.value]);
    select.value = "";
  };
}
if (rows.length) render({state:"layers",framework:"libadwaita",mode:"light",scale:1,width:760,contrast:false,applied:false});
else {
  $(".panel").hidden = true;
  add($("main"),"p","没有已采集的对照图。");
}
</script>
</html>
"""
