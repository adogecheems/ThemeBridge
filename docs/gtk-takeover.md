# GTK 普通入口的接管与恢复

[GTK 适配器](../themebridge/gtk_adapter.py)提供登录预检和配置证据。[核心](../themebridge/gtk_login.py)保留旧版登录文件模板、入口和导入的归属规则。预检不修改桌面。部署事务负责确认、写入和回滚，按[接管证据约定](takeover-diagnostics.md)逐入口复查。

## 部署事务接线

1. 在锁内核对旧记录、程序来源和本次构建。仅安装 GTK 适配器时也能单独执行。旧部署含 GTK 时传完整记录给 `previous`，首次接管或从仅 Qt 改为含 GTK 时传 `None`。调用 `gtk_adapter.preflight(bundle, config, env, previous=previous, current=desktop.current(), manager=manager_env)`。前两项是主题包和 XDG 配置目录的绝对路径，`env` 是调用方当前环境，`manager_env` 是核实过的用户服务环境，无法核实时传 `None`。
2. `plan.issues` 列出框架、来源、键和动作。来源为当前环境 `session`、用户服务管理器 `manager`、原登录配置 `existing`、候选登录顺序 `login` 或外部改选 `desktop`。动作包括确认 `confirm`、前置模块 `prepend`、延后加载 `late` 和复查 `verify`。当 `plan.needs_confirmation` 为真时，向用户说明影响，用户确认后重新预检，超出确认范围则保留原配置。自动同步不得代为确认。
3. 新建记录时用 `data.update(plan.record)` 写入 `gtk3_module=True`、受限文件名 `gtk_login` 和按需出现的 `gtk_clear_theme=True`。由统一文件计划对旧、新 GTK 记录分别调用 `gtk_login.managed_login(config, state)`，核对和更新返回的 `(path, text)`。也可以将 `plan.changes` 里的 `(path, before, after)` 逐项交给 `change_file`。两种方式只执行一种。
4. 沿用 `gtk_adapter.deployment`、`plan_entry`、`gtk_state.links` 和 `gtk_state.stylesheet`。准备新资源后复核入口，再改 GTK 主题名和撤下旧链接。切换后只留一个登记过的公开链接。迁移 54 或 72 个旧入口仍须逐个核对原来源。首次接管时保留原先的显式 GTK 选择、用户样式是否存在和文件权限。切换或重新应用沿用原恢复点。
5. 恢复或移除 GTK 适配器时从旧记录重建受管文件，无需导入 GTK 适配器或要求原程序仍在。旧记录有 `gtk3_module` 而无 `gtk_login` 时使用原模板。两者都没有时 `managed_login` 返回 `None`，不动同名文件。没有模块归属却带新版登录字段的记录应拒绝。仅 Qt 的新记录不保留 GTK 字段。只删除内容逐字节匹配的文件和登记过的链接。写入失败由统一事务撤回，遇到用户后续改动保留现场。

## 登录冲突

预检把用户的 `environment.d` 配置复制到临时目录，运行系统自带的环境生成器，不执行用户脚本。GTK 3 事件模块必须存在且为非空普通文件。生成器必须保留第三方模块，且只加载一个来源正确的 ThemeBridge 事件模块。优先使用 `99-themebridge-gtk3.conf`，需要时改用 `zz-themebridge-gtk3.conf` 再核对。已有的同名文件、同一事件模块的旧来源、重复加载和候选顺序都无法解决的覆盖会停止计划，保留原配置。

非空的 `GTK_THEME` 会绕过桌面主题选择，连报告的 GTK 主题名也可能与实际绘制不一致。遇到这类设置，计划要求用户确认。仅在受管文件用 `GTK_THEME="${GTK_THEME:+}"` 使生成器的展开结果为空。简单的空赋值在实测版本会被忽略。第三方配置保留，撤销受管文件后恢复其现有设置。同一用户服务管理器中先前确认过的临时强制主题，随[会话恢复记录](takeover-transaction.md#快速重新登录)保留。没有强制主题时不会添加该键。后续登录脚本仍可能重新强制主题，必须从原入口复查。预检不会修改脚本、已运行的桌面会话或后台应用。

## 外部改选和 GTK 4 导入

[入口规则](../themebridge/gtk_state.py)按旧记录中真实的名称清单判断 `external(state, current)`。外部改选和系统高对比度期间跳过自动同步，包括 GTK 4 导入修复。撤下 GTK 时调用 `restore_preferences(state, current)`，仅在仍选择受管主题时恢复原 `gtk-theme`。写入前再次核对选择，保留后来改选的主题、系统强调色与明暗偏好。

[导入处理](../themebridge/gtk_imports.py)核对唯一的顶层受管片段，从旧部署路径和变体重建原文。已知独立引擎的顶层导入、程序或私有主题目录中的重复变体导入、指向已登记公开入口的直接导入均原位暂停。恢复会核对暂停标记、校验值、原文和路径结构。保留用户追加、删除或编辑的内容。未登记的暂停标记、重复受管片段、片段被移入条件规则和目录符号链接都会停止写入。不会递归改写个人样式表或推断任意 CSS 层叠结果。

## 接管证据

在同一次检查中先调用 `gtk_adapter.config_evidence(target, data, config, current, high_contrast=desktop.high_contrast)`。遇到外部改选、高对比度或未部署 GTK 时返回限制证据，停止普通配置复查。未安装 GTK 适配器时由核心直接记录 `limit/absent`。缺少记录、无法读取或未核实旧版入口时保留未知结论。

| 目标 | 已配置所需的核对 | 仍需从实际实例核实 |
|---|---|---|
| GTK 3 | 当前单一入口、GTK 3 样式、受管登录文件和事件模块 | 本次 CSS 和事件模块，含开关或标签的按住反馈 |
| 普通 GTK 4 | 当前单一入口、GTK 4 明暗入口和框架登记的样式文件 | 实际加载的 GTK 4 样式及控件表现 |
| libadwaita | 受管用户导入、变体入口、参数全文和该变体所需的叠加文件 | 标准的原生路径及加载标记，其他变体还需核对对应的叠加规则 |

`gtk_login.entry_evidence(target, env, after_login=True)` 仅检查此入口实际继承的环境。未能取得环境时传 `None`。只有已确认尚未重登时才用 `after_login=False` 判断缺少模块是否待生效。入口相符、主题名相同或独立探针通过都不能单独证明控件已加载目标变体。把本次证据交给 `diagnostics.assess_takeover`，无实例、窗口和控件对照时不得报告实际生效。

## 复验范围

在临时用户目录和隔离 GSettings 下运行 `python3 -m unittest discover -s tests -p 'test_gtk_takeover.py' -v`。有完整 GTK 构建、Xvfb 和独立总线时，测试让 GTK 3、普通 GTK 4 和 libadwaita 实例继承登录生成器输出。Xvfb 环境用 GTK 设置文件提供主题名。检查强制主题覆盖、真实控件样式标记、事件模块映射及恢复。该测试不覆盖完整 GNOME 登录、应用菜单、文件关联、驻留实例和真实应用视觉对照。这些入口需由联合验收单列实测。
