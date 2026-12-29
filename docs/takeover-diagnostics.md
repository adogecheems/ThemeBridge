# 按入口判断主题接管结果

[诊断模块](../themebridge/diagnostics.py)的 `assess_takeover(target, evidence)` 只处理调用方提供的检查结果。它不会启动应用、读取进程、采集窗口或修改配置。原有 `check_theme()` 继续检查部署和独立探针。两者的使用范围见[接管责任](architecture.md#怎样确认主题已经生效)。

## 一次检查

按框架、入口和目标实例分别创建 `TakeoverTarget`。主题与变体使用部署记录 `selection` 的 `theme`、`variant`，保留含连字符的原始标识。部署来源 `bundle` 使用主题包绝对路径字符串。会话标识应能区分重新登录，实例使用同一进程的 PID 和启动时钟刻度。身份不明时填 `None`，不要用进程名或 PID 代替。

下例用模拟证据重现菜单启动被旧样式覆盖的情况。即使独立探针通过，菜单仍有冲突。终端需要单独核对。

```python
from themebridge.diagnostics import TakeoverTarget, assess_takeover

target = TakeoverTarget("kirigami", "menu", "adwaita", "enhanced",
                        "/test/bundle", "login-1", (412, 1500))
report = assess_takeover(target, [
    target.evidence("config", "match", "受管配置和本次部署记录一致"),
    target.evidence("probe", "match", "独立检查加载了目标样式"),
    target.evidence("entry", "conflict", "菜单启动时样式被 QtAdwaita 覆盖"),
])
assert report.status == "conflict"
```

调用方在一次检查中共享同一个目标对象。每次复查或发现主题、部署、会话、入口、实例变化时，新建目标并丢弃旧请求。新对象自动生成独立的 `request`，切回同一主题也须重新采集。后台任务完成后用当前目标判定，其他请求的证据自动排除。不要把旧证据重新标注到新目标。

## 证据约定

`target.evidence(stage, outcome, detail)` 生成带 UTC 时间的 `TakeoverEvidence`。说明使用可显示的单行文字，给出具体原因。只记录本次检查需要的信息，不附带命令行、完整环境或窗口内容。未检查的项目省略，检查失败用 `unknown` 写明原因。日常入口为 `menu`、`terminal`、`file`、`dbus`。无法确定时使用 `unknown`。

| stage | outcome 与依据 |
|---|---|
| `config` | 受管文件、链接、已应用记录和安装来源一致时为 `match`。明确冲突为 `conflict` |
| `entry` | 此入口实际继承正确设置为 `match`。已确认需要重登为 `relogin`。已确认覆盖为 `conflict` |
| `instance` | 新启动为 `new`，复用为 `resident`。明确旧实例需重开为 `restart`。进程已退出或权限不足为 `unknown` |
| 下表中的资源 | 核实目标实例加载本次部署的对应资源为 `match`，确认错误来源或回退为 `conflict`。未见 GTK 样式表映射只能记 `unknown` |
| `window` | 实窗核实变体时填 `observed`，并传入 `observed=(theme, variant)`。与目标不一致会自动报冲突。已知回退但无法取得标识时填 `conflict` |
| `control` | 对照切换前后同一操作，控件表现可辨认出所选变体时为 `match`，确认局部接管失败为 `conflict`。已接管后仍有间距、焦点等偏差另记视觉问题 |
| `limit` | 按原因填外部改选 `external`、系统高对比度 `high-contrast`、组件未安装 `absent`、沙箱限制 `sandbox` 或应用自定样式 `custom` |
| `probe`、`preview`、`run` | 用 `match`、`conflict` 或 `unknown` 记录排障线索。三者作为入口时只能得到“无法确认” |

| 框架 | 需要核实的资源 |
|---|---|
| `gtk3` | `gtk3-css` 和 `gtk3-module` |
| `gtk4` | `gtk4-css` |
| `libadwaita` | `libadwaita-profile`，核实当前变体的入口和应加载的规则 |
| `qt5`、`qt6` | 各自的 `qt5` 或 `qt6` 样式插件 |
| `quick` | `quick`，核实 Quick 样式，仅能导入配色模块不够 |
| `kirigami` | `quick` 和 `kirigami` 平台插件 |

Adwaita 标准在 libadwaita 使用官方原生绘制，无需叠加额外的视觉规则。核实标准入口的 `tb_profile_loaded` 标记、原生路径和资源归属后，可记录 `target.evidence("libadwaita-profile", "match", "标准入口已加载，保留原生绘制")`。只有原生外观或未见文件映射仍不足以确认。柔和、染色和个人变体还须按其定义核实应加载的叠加样式。

## 结果与复测

`TakeoverReport` 保留 `target`、本请求的 `evidence`、UTC 时间 `checked_at`、`status`、原因 `reason` 和建议 `next_step`，可用 `dataclasses.asdict` 导出。中文标签取 `TAKEOVER_LABELS[report.status]`。

- `configured` 表示受管配置已核对，尚未核实目标实例。
- `pending` 表示配置已核对，需重登或完全退出已确认的旧实例。仅见进程常驻不足以要求重启。
- `loaded` 表示已核实本次部署的目标资源，仍缺少日常入口、新实例、配置或窗口表现的完整对照。
- `effective` 要求日常入口、配置、新实例、资源、窗口变体和控件表现全部通过。此结论只对应本次检查的目标。
- `conflict` 表示已确认配置或入口冲突，或核实实例后发现资源、窗口或控件回退。已确认需重启的旧实例仍显示旧变体时记待生效。新实例明确回退时，即使同时提示重登或重启也记冲突。
- `unknown` 表示存在限制、检查失败或证据不足。用户主动改选与系统无障碍优先，保留当前选择。实窗采集仅限隔离验收环境。

在隔离用户目录运行 `python3 -m unittest discover -s tests -p 'test_takeover_diagnostics.py' -v` 可复核判定。实际入口采集、应用流程和界面反馈另由[接管专项](../AGENTS.md#主题接管可靠性专项)验证。
