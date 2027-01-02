# 确认接管并复查

在管理器中选择变体后点击**应用**。检查期间仍可浏览页面或取消。核对受影响的框架、冲突来源、要调整的设置和需要重新登录的提示，再选择是否继续。取消不会发布新的桌面设置。选择**恢复并移除桌面集成**可撤下受管配置，第三方文件和手动改选会保留。

## 命令行确认

`apply` 和 `migrate` 使用同一套[预检与提交规则](takeover-transaction.md)。日常使用可直接执行命令，遇到冲突时先查看方案。交互终端输入 `y` 继续，回车取消。非交互调用和 JSON 模式不会询问，必须明确确认冲突计划。

下例只检查柔和变体。取消时无需执行其他命令。

```sh
themebridge apply --style soft --preflight
themebridge apply --style soft --preflight --json
```

文本模式会列出可运行的确认命令。JSON 返回 `operation`、`style`、`target`、`login_changed`、`activation`、`needs_confirmation`、`issues` 和 `token`。每条问题包含 `framework`、`source`、`keys` 和 `action`，键名只用于解释影响。无需手动修改任何键。已有设置可能需要让所选样式优先、保留原路径并前置插件、调整受管文件顺序，或重新登录后再核实。

确认后保持相同的命令、变体、用户和会话，用 `--confirm TOKEN` 替换 `--preflight`，将 `TOKEN` 换成刚核对的摘要。迁移不指定变体。旧版自动安装的程序副本和菜单入口会随迁移移除。

| JSON 的 status | 结果 |
|---|---|
| configured | 已提交配置，退出码为 0。查看 `configured_frameworks`、`issues`、`login_changed`、`activation` 和 `next_step`，仍需复查应用窗口 |
| unchanged | 没有待迁移的记录，退出码为 0 |
| confirmation_required | 退出码为 1，查看 plan。changed 为真表示先前确认不再适用。重新展示计划并等待明确决定，不要自动重试 |
| error | 退出码为 1，查看 message 并处理原因 |

提交成功时，`configured_frameworks` 列出本次配置覆盖的框架标识，`issues` 保留这次预检时发现的问题。已经处置的冲突也会保留在列表中。缺少可选组件时，对应框架不在配置范围内，`action` 为 `absent`。例如 Qt Quick 可正常配置，Kirigami 仍需要安装对应组件后重新应用主题。普通命令的结果和 JSON 的 `next_step` 都会提示这项限制。

`activation` 说明[用户服务环境的刷新](takeover-transaction.md#快速重新登录)。预检时 `refresh` 表示需要刷新，提交成功时表示已刷新并读回受管设置。`unchanged` 表示无需刷新。`unavailable` 表示无法核实用户服务管理器。若本次更改了登录设置，请保存工作，完整注销后重新登录。从旧桌面、已打开的终端或驻留应用中启动的窗口，仍可能继承原来的设置。

## 从原入口复查

重新登录后，先从原入口打开应用。管理器的**桌面集成**页可展开**配置与启动入口**并点击刷新按钮。命令行每次执行 `status` 时都会重新检查。两者均使用当前部署，草稿和独立探针不作为日常入口的证据。

```sh
themebridge status --json
themebridge status --terminal --after-login --json
```

仅在普通终端中直接运行时使用 `--terminal`。只有确认已注销并重新登录才加 `--after-login`，此时缺失的登录设置会按冲突报告。不得用预览、临时指定的主题或专用启动结果代替终端实测。普通终端结果只适用于该终端。

受管配置已核对，但终端启动时又指定其他样式，仍会报告该入口冲突。报告列出受影响的键名，保留配置、终端和应用菜单各自的判定。请先保存工作，完全退出应用，再从新终端复查。重新登录后若终端再次覆盖主题，重复应用无法消除这种覆盖。ThemeBridge 不改写登录脚本。可在管理器中选择**恢复并移除桌面集成**，撤下受管设置。

`frameworks` 按框架分别返回受管配置 `config`、本次检查进程的环境 `environment`、入口 `entries`。无法核实配置时环境为 `null`。菜单 `menu`、普通终端 `terminal`、文件关联 `file`、总线激活 `dbus` 单独列出。日常检查没有取得对应入口证据时显示无法确认。配置、当前环境和每个入口都单独给出状态、原因和下一步。独立探针只在 `probe` 中列出。

个别框架未安装、外部改选或高对比度下，其他框架仍可能已配置。请按各框架列出的范围复查。主题桥不能替仍在运行的应用切换进程。若窗口仍显示旧变体，请保存工作，完全退出应用，从原入口重开后再次检查。[常驻应用检查](../README.md#检查运行中的应用)可用于区分原实例和新实例。日常检查不拍摄窗口，实际生效还需核对新实例、资源和控件表现，见[接管证据](takeover-diagnostics.md)。
