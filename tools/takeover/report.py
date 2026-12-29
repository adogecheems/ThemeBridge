# SPDX-License-Identifier: GPL-3.0-or-later
"""把入口和实际窗口并排展示，排障启动单独标出。"""
from html import escape

from .contract import identify

PROFILES = {"clean": "干净配置", "existing": "已有主题工具", "override": "QtAdwaita 覆盖", "combined": "组合冲突"}
PHASES = {"before": "接管前", "after": "恢复后", "standard": "标准", "soft": "柔和", "enhanced": "染色"}
ENTRIES = {"menu": "桌面文件", "terminal": "普通终端", "run": "排障命令"}
STATES = {"baseline": "原有外观", "effective": "实窗生效", "conflict": "入口冲突", "unknown": "不能证明普通入口生效"}


def summary(item):
    return f'{PHASES[item["phase"]]}　{ENTRIES[item["entry"]]}　{STATES[item["status"]]}'


def render(folder, result):
    request = result["request"]
    title = f'KDE Connect 入口复核　{PROFILES[request["profile"]]}'
    conflict = any(row["status"] == "conflict" for row in result["entries"])
    description = ("已复现普通入口冲突。独立检查或排障启动成功，不能代替普通入口生效。" if conflict
                   else "实际窗口采用了所选变体，普通入口在恢复后与接管前一致。")
    page = ["""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{color-scheme:light dark;font:16px/1.65 system-ui,sans-serif}
body{max-width:1310px;margin:3rem auto;padding:0 4vw}h1{font-size:1.8rem}h2{margin-top:2em}
section{display:grid;gap:1.4rem;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr))}
figure{margin:0}h3{display:flex;justify-content:space-between;align-items:baseline;gap:1em}
strong{color:light-dark(#085934,#89e2aa);font-size:.9rem}
.conflict{color:light-dark(#932818,#ffa199)}.unknown,.baseline,small{color:light-dark(#526070,#b6c4d7)}
img{display:block;width:100%;height:auto;margin:0 0 .7rem}a{color:light-dark(#175aa3,#95c3ff)}
code{overflow-wrap:anywhere}i{display:inline-block;width:1em;height:1em;vertical-align:middle;border:1px solid #888}
</style>""", f"<title>{title}</title><h1>{title}</h1><p>{description}</p>",
            "<p>独立 Xvfb，粉色浅色，1 倍。桌面文件由 gtk-launch 打开，终端用 bash 直接运行。"
            "打开原图复查侧栏、窗口背景、卡片与悬停反馈。</p>",
            f'<p><a href="request.json">运行计划</a>　<a href="result.json">完整证据</a>　'
            f'<a href="session.log">会话日志</a>　<small>构建 {escape(request["build"][:16])}</small></p>']
    latest = None
    for item in result["entries"]:
        phase, entry = item["phase"], item["entry"]
        if phase != latest:
            if latest:
                page.append("</section>")
            page.append(f"<h2>{PHASES[phase]}</h2><section>")
            latest = phase
        status = item["status"]
        label = ENTRIES[entry]
        first = f"{phase}-{entry}"
        color = item["devices"]["sidebar"]
        plugins = item["plugins"]["managed"] + item["plugins"]["old"]
        style = PHASES.get(identify(item["devices"]), "其他外观")
        text = escape("、".join(plugins)) or "没有受管插件"
        page.append(f"""<figure><h3>{label}<strong class="{status}">{STATES[status]}</strong></h3>
<a href="{first}/devices.png"><img src="{first}/devices.png" loading="lazy" alt="{label}设备页"></a>
<figcaption><i style="background:#{color:06x}"></i> 侧栏 <code>#{color:06x}</code>　取色匹配 {style}<br>
<small>PID {item["instance"][0]}，窗口 {item["xid"]}<br>{text}</small><br>
<a href="{first}/hover.png">悬停原图</a>　<a href="{first}/application.log">应用日志</a></figcaption></figure>""")
    page.append("</section></html>")
    (folder / "index.html").write_text("\n".join(page), encoding="utf-8")
