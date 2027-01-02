# SPDX-License-Identifier: GPL-3.0-or-later
"""把入口和实际窗口并排展示，排障启动单独标出。"""
from html import escape

from .contract import PERSONAL, identify

PROFILES = {"clean": "干净配置", "existing": "已有主题工具", "override": "QtAdwaita 覆盖", "combined": "组合冲突"}
PHASES = {"before": "接管前", "after": "恢复后", "standard": "标准", "soft": "柔和", "enhanced": "染色",
          PERSONAL: "海港 清晨"}
ENTRIES = {"menu": "桌面文件", "terminal": "普通终端", "run": "排障命令",
           "file": "文件关联", "dbus": "D-Bus 激活"}
APPS = {"nautilus": "Nautilus", "qbittorrent": "qBittorrent", "kdeconnect-app": "KDE Connect"}
STATES = {"baseline": "原有外观", "effective": "实窗生效", "conflict": "入口冲突", "unknown": "不能证明普通入口生效",
          "pending": "旧实例待重开", "loaded": "仅确认加载"}


def label(item):
    app = APPS.get(item.get("app"), "")
    reuse = "　关窗后复用" if item.get("mode") == "resident" else ""
    return f'{app} {ENTRIES[item["entry"]]}{reuse}'.strip()


def summary(item):
    return f'{PHASES[item["phase"]]}　{label(item)}　{STATES[item["status"]]}'


def render(folder, result):
    request = result["request"]
    title = "、".join(APPS[key] for key in request.get("apps", ["kdeconnect-app"]))
    title += " 入口复核　" + PROFILES[request["profile"]]
    conflict = any(row["status"] == "conflict" for row in result["entries"])
    description = ("已复现普通入口冲突。独立检查或排障启动成功，不能代替普通入口生效。" if conflict
                   else "新实例已核对所选变体，恢复后的普通入口与接管前一致。旧实例单列。")
    page = ["""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{color-scheme:light dark;font:16px/1.65 system-ui,sans-serif}
body{max-width:1310px;margin:3rem auto;padding:0 4vw}h1{font-size:1.8rem}h2{margin-top:2em}
section{display:grid;gap:1.4rem;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr))}
figure{margin:0}h3{display:flex;justify-content:space-between;align-items:baseline;gap:1em}
strong{color:light-dark(#085934,#89e2aa);font-size:.9rem}
.conflict{color:light-dark(#932818,#ffa199)}.unknown,.baseline,.pending,.loaded,small{color:light-dark(#526070,#b6c4d7)}
img{display:block;width:100%;height:auto;margin:0 0 .7rem}a{color:light-dark(#175aa3,#95c3ff)}
code{overflow-wrap:anywhere}i{display:inline-block;width:1em;height:1em;vertical-align:middle;border:1px solid #888}
</style>""", f"<title>{title}</title><h1>{title}</h1><p>{description}</p>",
            "<p>独立 Xvfb，粉色浅色，1 倍。桌面文件由 gtk-launch 打开，终端用 bash 直接运行。"
            "文件关联通过 gio open，D-Bus 调用应用的 Open 接口。打开原图复查分区与控件反馈。</p>",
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
        name = label(item)
        extended = "app" in item
        first = "-".join([phase, item["app"], entry, item["mode"]]) if extended else f"{phase}-{entry}"
        main, active = ("main", "active") if extended else ("devices", "hover")
        color = item[main]["sidebar"]
        plugins = item["plugins"]["managed"] + item["plugins"]["old"]
        observed = item["observed"] if extended else identify(item["devices"])
        style = PHASES.get(observed, "其他外观")
        if "file" in item["hashes"]:
            extra = f'<a href="{first}/file.png">文件对话框</a>　'
        else:
            extra = ""
        if item.get("css"):
            plugins.extend(item["css"])
        if item.get("component"):
            control = item["component"]
            plugins.append(f'{control["name"]}（{control["effect"]}）{control["label"]}，{control["reason"]}')
        text = escape("、".join(plugins)) or "未观测到受管插件或样式访问"
        page.append(f"""<figure><h3>{name}<strong class="{status}">{STATES[status]}</strong></h3>
<a href="{first}/{main}.png"><img src="{first}/{main}.png" loading="lazy" alt="{name}主窗口"></a>
<figcaption><i style="background:#{color:06x}"></i> 侧栏 <code>#{color:06x}</code>　取色匹配 {style}<br>
<small>PID {item["instance"][0]}，窗口 {item["xid"]}<br>{text}</small><br>
<a href="{first}/{active}.png">交互原图</a>　{extra}<a href="{first}/application.log">应用日志</a></figcaption></figure>""")
    page.append("</section></html>")
    (folder / "index.html").write_text("\n".join(page), encoding="utf-8")
