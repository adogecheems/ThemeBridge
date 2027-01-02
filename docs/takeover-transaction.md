# 桌面接管的预检、确认与撤回

[部署事务](../themebridge/integration.py)把 [GTK 预检](gtk-takeover.md)、[Qt 预检](qt-takeover.md)、受管文件、GTK 入口、桌面选择和[用户服务环境](../themebridge/session.py)放在同一把部署锁内处理。预检和提交分别取锁。界面等待用户决定时不会占着锁。

## 管理器和命令行

对 `DesktopIntegration` 实例调用 `store.preflight(style=style)`。无参数应用沿用原有变体选择逻辑。迁移使用 `store.preflight(migrate=True)`，没有可迁移记录时返回 `None`。损坏的主题包、无法确认归属或仍被覆盖的配置会直接报错，保留原文件。

返回的 `TakeoverPlan` 可在工作线程与界面间传递。预检会读文件、运行环境生成器和核对资源，图形界面应在工作线程执行。

| 字段 | 界面用途 |
|---|---|
| `operation`、`style`、`target` | 明确此次应用或迁移的变体和目标。仅安装 Qt 时目标为显示名称 |
| `issues` | 逐项列出框架 `framework`、发现位置 `source`、配置键 `keys` 和处置 `action`。各端的含义见预检文档 |
| `needs_confirmation` | 为真时必须解释原选择将受到的影响，让用户保留原配置或明确同意接管。包括原有强制主题、后加载的样式覆盖和外部改选 |
| `login_changed` | 受管登录文件或用户服务环境需要更新。应用后提示重新登录，复查原入口 |
| `activation` | `refresh` 将刷新用户服务环境，`unchanged` 无需刷新，`unavailable` 无法核实用户服务管理器。此字段也出现在应用与迁移的 JSON 结果中 |
| `token` | 本次计划的摘要，只用于对照用户看过的范围。不要作为永久授权或写入部署记录 |

取消时直接丢弃计划，不调用提交方法。预检只使用临时副本和已有部署锁，不创建主题入口、不写入用户配置或 GSettings。提交时再次取锁并重新预检。若已向用户展示计划，即使无需特别确认，也可传入对应的摘要防止在确认期间换用新计划。

```python
from themebridge.integration import ConfirmationRequired

review = store.preflight(style=style)
if not review.needs_confirmation or ask_user(review):
    try:
        target = store.apply(style=style, confirmation=review.token)
    except ConfirmationRequired as error:
        show_updated_plan(error.plan)
```

上例的询问和展示由界面提供。迁移调用 `store.migrate(confirmation=review.token)`。无需确认时仍可直接调用 `store.apply(style=style)` 或 `store.migrate()`。原返回值保持不变，应用返回目标名称，迁移返回是否已执行。

未确认的冲突和过期摘要都会引发 `ConfirmationRequired`，其 `plan` 为本次复查结果。`changed` 为真表示之前的摘要已不适用。应重新展示计划，不能自动拿新摘要重试。摘要绑定操作、原记录、目标变体、部署路径、受影响文件与链接、用户登录配置、当前桌面设置和相关会话环境。跨进程复查需保持相同的用户、配置与会话。摘要不包含可直接读取的第三方设置值。

## 应用和恢复

1. 核对原记录、私有资源、登录模板、同步启动项、用户导入和受管链接。保留早期无 GTK 3 模块、无高分屏设置或无旧 QML 路径保护的模板。新版记录分别保存选定的 GTK 与 Qt 登录文件名。明确迁移保留已改选的外部 GTK 主题。
2. 只为本次安装的适配器生成候选。两端完成独立预检后，在临时目录组合最终登录配置，再次运行系统生成器。检查第三方变量引用产生的跨框架覆盖。预检不运行用户脚本，不写用户服务环境。
3. 确认范围匹配后准备资源。写入前、桌面选择切换前和发布记录前后重新核对相关配置。先建立新入口，再撤下旧入口。发现设置或受管文件改变时停止提交，只回滚仍与本次写入相符的内容。保留并发的外部选择和用户改动。
4. `store.restore()` 从旧记录逐字重建归属，不要求原程序或适配器仍在。原有第三方配置一直保留。部分步骤失败后撤回本次操作，修复失败原因后可再次恢复。移除 GTK 或恢复时，仅在还选中受管 GTK 入口时恢复最初的显式选择。用户后来选的外部主题保持不变。
5. [自动同步](../themebridge/sync.py)只处理既有 GTK 选择。自动启动项、模块配置、程序来源和适配器组合须与记录相符。外部改选或系统高对比度时暂停，自动同步不接收确认摘要，也不会改写登录文件。

提交只说明受管配置已核对。新会话是否实际继承、应用是否复用了旧实例和窗口是否采用所选变体，仍须按[接管证据](takeover-diagnostics.md)逐入口判断。登录脚本再次强制覆盖、驻留进程和沙箱限制需要分别说明。

## 快速重新登录

GNOME 注销后，当前账号的 systemd 用户服务管理器可能仍在运行。仅更新 `environment.d` 文件时，即使桌面进程已换新，应用菜单、普通终端和经用户服务管理器激活的程序也可能继续使用上次启动时的设置。

1. 显式应用、迁移和恢复仅接受本机当前账号的标准用户总线。核对家目录、运行目录、XDG 配置及数据目录、服务的唯一所有者和用户编号。确认摘要绑定[用户总线标识](https://dbus.freedesktop.org/doc/dbus-specification.html#bus-messages-get-id)、服务所有者、会话和相关环境。强制主题与样式改选需要确认。临时家目录、独立测试总线和隔离设置后端不会接入宿主服务。
2. 受管登录文件、同步启动项或有关环境发生变化时，在写入文件后、发布记录前调用 [systemd 用户管理器的 Reload](https://www.freedesktop.org/software/systemd/man/latest/org.freedesktop.systemd1.html)。这会重新读取该账号的单元和生成器，包括其他用户单元的待生效改动。不会要求停止会话或重启应用。仅切换变体且登录设置一致时跳过刷新。自动配色同步不接触用户服务环境。
3. 用户管理器合并[生成器环境与客户端覆盖](https://github.com/systemd/systemd/blob/main/src/core/manager.c)。重读后若仍有旧覆盖，仅对受管的 `GTK3_MODULES` 和 `GIO_EXTRA_MODULES`、已确认的 `GTK_THEME`、两个 Qt 样式键和三个插件或导入路径调用 `UnsetAndSetEnvironment`。可由生成器提供的值撤下覆盖即可。原先没有的键要核实已移除，空串与缺失分开处理。不会把整个进程的环境导入用户管理器。
4. 部署记录的可选 `activation` 字段保存总线和管理器标识、受管键的目标值，以及本实例需要恢复的临时覆盖。原始路径和值不出现在预检输出中。复用管理器时保留后来的手动改选和新增路径。管理器已换新时，上次的目标值仍可用来判断归属。恢复值按当前第三方登录文件重算，不回写旧实例的私有设置。提交前后读回验证。发生错误时，先撤回受管文件和桌面选择，再重读原文件并撤回仍属本次的覆盖。
5. 无法绑定本用户管理器时，仅更新持久配置。重新应用时保留仍在接管范围内的原实例恢复值，重连后核对实例和实际取值再使用。如果本次改动登录设置或执行恢复，提示保存工作、完整注销后重新登录。原有确定的接管结论不能沿用。已运行的桌面、终端和驻留应用不会继承新的启动环境。独立维护激活环境的传统总线无法保证可逆，程序不写其激活表。需从各自入口启动新实例，分别核对环境、加载及实际外观。

## 隔离复测

使用临时家目录、隔离的 XDG 目录和 GSettings，先准备与当前代码匹配的完整构建。分别执行 `python3 -m unittest discover -s tests -p 'test_integration.py' -v`、`test_session.py`、`test_split_package.py` 和 `test_cli.py` 对应的测试。覆盖两端同时换顺序、确认失效、取消、生成器交叉引用、中断回滚、恢复重试、外部改选和仅保留核心后的恢复。新会话和真实应用的菜单、普通终端与文件关联另行联测。
