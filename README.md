# ThemeBridge 主题桥

在 GNOME 上统一 GTK 和 Qt 应用的外观。你可以先导入主题、预览控件，确认满意后再[应用到桌面](#应用和恢复)。

![ThemeBridge 主题库](docs/library.png)

| Adwaita 变体 | 命令行标识 | 外观 |
| --- | --- | --- |
| [标准](docs/standard.png)（默认） | `standard` | 沿用 GNOME 原生外观，其他框架向 libadwaita 对齐 |
| 柔和 | `soft` | 浏览区和卡片略带底色，独立按钮、输入框和普通列表更宽松，工具栏保持紧凑 |
| [染色](docs/library-multiple.png) | `enhanced` | 保持标准布局，突出浏览区、工具栏、侧栏和选中项 |

在窗口和浏览区，柔和混入 2% 的系统强调色，染色混入 6%。柔和用中性色表示悬停，染色用不同深浅的强调色区分悬停和选中。正文、图片和媒体保留原色。高对比度下停用额外染色。详见[变体对照](docs/architecture.md#adwaita-变体对照)。

升级后优先沿用原变体。原“标准增强”已改名为“染色”，命令行标识和 GTK 主题名不变。以粉色为例，`ThemeBridge-pink` 是染色，`ThemeBridge-standard-pink` 是标准。

## 安装和启动

**发行包** 通过包管理器安装或更新。默认组合包含核心、图形管理器、GTK 和 Qt 两个适配器。安装后在应用菜单搜索 ThemeBridge，或运行 `themebridge`。

使用[精简组合](tools/BUILD.md#分包与精简组合)时，可用 `themebridge frameworks` 查看已安装的框架。只装 Qt 适配器时，主题库用色板代替 GTK 缩略图，仍可打开 Qt 控件预览。只装核心时可列出、导入主题或恢复原有桌面设置。

**开发版** 先准备[构建依赖](tools/BUILD.md)，在项目根目录运行以下命令。已构建当前版本时只需最后一行。从版本 1 主题格式升级时请重新构建。

```sh
python3 tools/build.py
python3 tools/build.py --check
./bin/themebridge
```

两种版本共用桌面设置。只有发行包会创建应用菜单入口。下文以开发版为例，发行包用户请把 `./bin/themebridge` 换成 `themebridge`。

管理器需要 Python、PyGObject、PyCairo、GTK 4 及其类型库、libadwaita 和支持九种强调色的 GNOME 设置架构。预览还需 GTK 3 类型库和相应的 Qt 运行库。Qt Quick 和 Kirigami 预览与诊断需要 `qml6`。Kirigami 还需安装[可选扩展](tools/BUILD.md#分包与精简组合)及 KF6 Kirigami QML 模块。已验证 Arch Linux x86-64、Python 3.14、GTK 3.24/4.24、libadwaita 1.10 和 Qt 5.15/6.12。

## 先预览

**导入和预览不会改变桌面外观。**

1. 在**主题库**选择主题和变体。勾号表示当前预览，描边表示键盘焦点。点击撤销可放弃选择。
2. 点击**预览控件**，在[控件预览](docs/engines.png)中按 GTK 或 Qt 选择框架。可并排打开 GTK 3、GTK 4、Qt 5/6 Widgets、Qt 6 Quick Controls 和 Kirigami 的阅读清单。管理器本身使用 libadwaita。切换变体或系统配色后，请重新打开预览窗口。

[深色主题库](docs/library-dark.png)　[导入个人主题](#导入主题)

也可以先用 `styles` 查看变体标识，再预览“柔和”变体的深色模式和青色强调色。

```sh
./bin/themebridge styles
./bin/themebridge preview qt6 --style soft --accent teal --scheme prefer-dark
# 已安装 Kirigami 扩展时可打开同一变体作对照
./bin/themebridge preview kirigami --style soft --accent teal --scheme prefer-dark
```

`preview` 支持 `gtk3`、`gtk4`、`qt5`、`qt6`、`quick` 和 `kirigami`。未安装 Kirigami 扩展时，可用 `quick` 预览普通 Qt Quick 控件。`preview` 和 `apply` 默认沿用上次成功应用的变体。没有可用记录时使用“Adwaita 标准”。`--accent` 和 `--scheme` 只在预览窗口内生效。

## 导入主题

在“主题库”左上角点击**导入主题**（窄窗显示加号），选择本地 `.tbtheme` 文件。导入后自动预览第一个变体。重复导入同一文件会选中已有主题，重名或格式错误时会提示原因。

示例主题[海港](examples/harbor.tbtheme)自带配色，[纸墨](examples/paper.tbtheme)跟随 GNOME 强调色。管理器应用固定配色时会保留 GNOME 强调色。

```sh
./bin/themebridge import examples/harbor.tbtheme
./bin/themebridge preview gtk4 --style user-harbor-daybreak
```

**仅支持[版本 2](docs/theme-format.md)。** 主题库会跳过版本 1 文件，保留原件，不影响其他主题和桌面恢复。请在副本上按[升级步骤](docs/theme-format.md#从版本-1-升级)修改。[迁移桌面集成](#迁移旧版桌面集成)不会升级主题文件。

要[制作个人主题](docs/theme-format.md#从内置-adwaita-制作个人主题)，可复制[内置 Adwaita](builtins/adwaita.tbtheme)，修改 `id` 和 `name`，在 `defaults` 设置默认值，在 `variants` 只写差异。要单独修改普通按钮的浅色底色，见[湖畔示例](docs/theme-definition.md)。导入主题无需重新编译。

## 应用和恢复

选好变体后，点击**应用**。管理器先检查已有配置，此时可以点击**取消**。如果已设置强制主题、其他样式工具优先加载，或你后来改选了 GTK 主题，请先核对受影响的框架和处理方案。选择**取消**可保留原设置，选择**确认接管**会让所选主题优先。应用只影响当前用户，保留第三方配置文件和登录脚本。确认期间配置发生变化时会显示新计划，请再次核对。

也可用命令行应用。在交互终端遇到冲突时，输入 `y` 确认，直接回车取消。

```sh
./bin/themebridge apply --style standard
```

只看计划可运行 `./bin/themebridge apply --style standard --preflight`。不继续操作即取消。检查后决定继续时，运行输出中的确认命令。非交互调用遇到冲突会停止，不能自动确认。迁移也支持预检，见[命令行确认和复查](docs/takeover-feedback.md)。

**首次应用、更换程序路径、增减适配器、调整登录设置或恢复后，请重新登录**，让新启动的应用继承 GTK 3 和 GTK 4 的模块路径及 Qt 插件路径。旧版升级或增减适配器后，先退出原管理器，从新版重新应用一次。若应用仍显示旧外观，见[检查主题是否生效](#检查主题是否生效)。

Qt 5 应用默认随屏幕缩放，保留登录时已有的手动倍率。使用旧设置 `QT_DEVICE_PIXEL_RATIO=auto` 时请移除该项，改用默认自动缩放。自行关闭缩放或不继承登录环境的应用可能仍有差异。

启用 GTK 适配器并应用或同步后，`$XDG_DATA_HOME/themes/` 中只保留一个由 ThemeBridge 管理的 GTK 链接。第三方主题选择器只列出 ThemeBridge 的当前配色。切换变体请用管理器或 `apply --style`。已有主题和自建链接会保留，目标路径被占用时会停止切换。

### 跟随系统配色

在 GNOME 设置中调整明暗模式和强调色，主题库、GTK 和 Qt 应用都会跟随。固定配色主题只跟随明暗模式。

- 换用其他 GTK 主题后，GTK 暂停跟随，Qt 沿用上次应用的变体。重新应用即可切回。
- 高对比度下暂停应用和跟随，仍可恢复桌面设置。

### 恢复桌面设置

在[桌面集成](docs/integration.png)中点击**恢复并移除桌面集成**，或运行以下命令。

```sh
./bin/themebridge restore
```

恢复会将仍由 ThemeBridge 管理的 GTK 主题还原到**首次应用前**，移除受管主题链接、生成的个人主题资源和登录配置。系统配色、已导入的主题及手动更改都会保留。受管链接或文件有冲突时会提示并停止覆盖。

**卸载软件或删除开发目录前，请先恢复或从新位置重新应用主题。** 开发版依赖当前项目的 `bin/themebridge` 和 `build/bundle/`。换目录或改用发行包时，先关闭原管理器。从新位置应用会保留原恢复记录，原程序已移除时也能运行 `restore`。

### 迁移旧版桌面集成

如果 `status` 显示“待迁移”，请关闭原管理器，从装有 GTK 适配器的新版运行以下命令。

```sh
./bin/themebridge migrate
```

- **旧版有 54 或 72 个 GTK 入口**时，迁移会核对[恢复记录](docs/architecture.md#文件和接口版本)，只留下当前配色的一个受管入口。手动选择的外部 GTK 主题不变，同步继续暂停。新版应用或同步成功后也会合并旧入口。
- **旧版自动安装了程序副本**时，必须显式迁移。命令会按第 2 版安装清单移除该副本及菜单入口，保留开发版快捷方式。更早的安装记录请用原管理器恢复。

**改用仅 Qt 的精简包**时，旧版有多个 GTK 入口的用户可以直接运行 `./bin/themebridge apply`。省略 `--style` 会沿用旧变体并撤下全部受管 GTK 入口。若旧版自动安装了程序副本，请先用原管理器恢复，或装上 GTK 适配器完成迁移。

`migrate` 会保留当前选择和最初的恢复记录。重复执行不会再次迁移。若受管链接、配置或个人主题有冲突，迁移会停止并保留现场。完成迁移后请重新登录，再用 `status` 核对。

### 默认写入范围

路径遵循当前用户的 XDG 设置。应用和恢复都不会安装或卸载程序。

| 默认位置 | 内容 |
| --- | --- |
| `~/.local/share/themebridge/` | 桌面集成记录 `.themebridge-integration.json`、恢复信息和个人变体资源 |
| `~/.local/share/themes/ThemeBridge-*` | 当前 GTK 配色的链接 |
| `~/.config/themebridge/themes/` | 导入的个人主题，恢复后保留 |
| `~/.config/gtk-4.0/gtk.css` | libadwaita 样式导入，标准变体沿用原生绘制 |
| `~/.config/environment.d/99-themebridge-gtk3.conf` | GTK 3 按住和焦点反馈，以及 GTK 3、GTK 4 的设置页模块。两个版本共用一个登录文件，保留已有模块路径 |
| `~/.config/environment.d/99-themebridge.conf` | Qt 样式键 `ThemeBridgeQt`、插件搜索路径和高分屏缩放 |
| `~/.config/autostart/themebridge-sync.desktop` | 登录后让 GTK 主题跟随系统配色 |
| `~/.cache/themebridge/` | 锁文件和个人变体缓存 |
| `org.gnome.desktop.interface` | 仅设置 `gtk-theme`，明暗模式和强调色只读 |

若已有配置稍后加载并覆盖主题，经过检查后，受管文件名可能改用 `zz-themebridge-gtk3.conf` 或 `zz-themebridge.conf`。确认接管强制 GTK 主题时，新登录环境会清空强制选择，保留原文件。恢复时只撤下仍属 ThemeBridge 的设置。

GTK 适配器首次应用个人变体时，会为九种强调色生成明暗共 18 套资源。再次切回时优先复用缓存。若主题或引擎有变化，或缓存不完整，会重新生成资源。清理缓存不影响当前外观和恢复记录。

## 检查主题是否生效

[桌面集成](docs/integration.png)显示 GNOME 当前外观和上次成功应用的主题。GTK 暂停跟随时会显示提示。预览、取消或应用失败都不会改写这条记录。通过命令行切换主题后，切回已打开的管理器即可查看新状态。原窗口会保留未应用的更改。

| 想检查什么 | 使用哪个命令 |
| --- | --- |
| 各框架的配置、当前环境及独立探针结果 | `./bin/themebridge status` |
| 在普通终端中核对该终端继承的设置 | `./bin/themebridge status --terminal` |
| 重新登录后在普通终端中复查 | `./bin/themebridge status --terminal --after-login` |
| 本地引擎文件是否齐全，各框架支持哪些操作 | `./bin/themebridge frameworks` |
| 哪些控件效果受支持，不支持时如何绘制 | `./bin/themebridge capabilities` |
| 运行中的应用是否加载 GTK 控件模块或 Qt 插件 | `./bin/themebridge processes` |

管理器在启动、应用主题和进入“桌面集成”时自动检查。展开**配置与启动入口**查看各框架的结果，点击刷新按钮可**重新检查**。已配置只说明受管设置已核对。普通终端、应用菜单、文件关联和总线激活可能继承不同设置。管理器不会推断其他入口的结果，也不会自动采集窗口。出现“桌面主题加载异常”时，点击**查看详情**，修复后点击**重新检查**。检查不会改写主题文件或桌面设置。

- **应用仍显示旧外观**时，请先保存工作，再完全退出应用并重开。只关闭窗口可能会保留后台进程，部分 GTK 4 窗口只更新颜色，仍沿用旧尺寸。重开后若仍有异常，用 `status` 检查 GTK 4 用户样式导入。自绘控件、指定其他样式的应用、部分沙箱程序和 Qt 5 Quick 可能保留自身外观。
- **KDE Connect 或 qBittorrent 没有跟随变体**时，先看 `status` 中的“Qt 当前环境”。独立探针会自行指定插件，即使登录脚本覆盖了样式也能加载。请先重新应用并核对冲突处理方案，随后重新登录，从原入口复查。若仍被其他登录设置覆盖，该入口尚未接管。KDE Connect 还需要 [Kirigami 扩展](tools/BUILD.md#分包与精简组合)。未安装时普通 Qt 控件仍可使用。
- **Qt 回退到 Adwaita 标准**时，检查已应用记录是否缺少绘制参数或版本不受支持。确认主题源文件正确后重新应用。
- **GTK 4 窗口按钮出现双层背景**时，若曾单独安装 `adw-gtk3` 或 `themebridge-gtk`，请在启用集成后运行一次 `sync` 并重开应用。应用或同步会临时注释掉 `gtk.css` 中直接指向这两种用户主题的 `accent-widgets.css` 导入。恢复时会重新启用原导入，保留手动更改。
- **无法实测**时，查看 `status` 的原因。GTK 3/4 需要图形显示，Qt 使用离屏检查。缺少 `qml6` 只影响 Quick 检查。高对比度、检查超时或无法实测都不会触发加载异常提示。

以下命令只用于排障。请先完全退出原应用，再运行命令。成功加载也不能说明普通入口已经生效。窗口关闭后应用可能仍在托盘运行。`run` 只为本次启动指定 Qt 样式和插件路径，保留应用参数、平台和缩放设置。它不会写入登录脚本，也不会改变已运行的进程。

```sh
./bin/themebridge run kdeconnect-app
./bin/themebridge run qbittorrent
```

## 应用前检查引擎能力

在“桌面集成”中展开“本地引擎文件”，可按当前预览检查七个框架。未安装可选扩展时，对应预览入口不可用。已安装的组件缺少文件或需要更新时，列表会自动展开。`frameworks` 默认检查标准、蓝色、浅色，加 `--json` 可查看缺失路径。文件就绪只说明本地文件可用。

`capabilities` 无需构建主题包或读取桌面设置。下例查询普通按钮底色、Kirigami 卡片效果和未知绘制模板的回退方式。

```sh
./bin/themebridge capabilities --effect button.background --json
./bin/themebridge capabilities --framework kirigami --effect card.radius --effect card.spacing
./bin/themebridge capabilities --drawing-style future --json
```

省略 `--style` 时查询 Adwaita 标准（`native`）。主题未指定 `drawingStyle` 时使用 `standard` 模板，指定合法但未知的名称时保留参数并回退到 `enhanced` 模板。内置“染色”的命令行标识为 `enhanced`，绘制模板为 `tinted`。详见[引擎 API 版本 2](docs/theme-format.md#绘制风格和引擎能力)。

## 检查运行中的应用

**关窗后重开仍显示旧外观？** 在“桌面集成”中点击**检查常驻应用**，再点击应用行核对当前实例。窗口只列出打开时已注册的部分应用。管理器按需读取总线名称对应的 PID、进程状态和启动刻度，再次点击可区分原实例与新实例。**已断开**只说明会话连接断开，原进程仍可能在后台运行。连接和进程状态都不能证明窗口外观已更新。请先保存工作，完全退出仍显示旧外观的应用，确认原进程已退出再从原入口打开。

在 Linux 上运行 `./bin/themebridge processes`，列出当前用户能识别的图形应用进程。只查一个应用时，把下例中的 `1234` 换成它的 PID。

```sh
./bin/themebridge processes --pid 1234
./bin/themebridge processes --pid 1234 --wait
```

加 `--wait` 只等待指定进程退出，不会发送信号。若超过 30 秒或无法确认进程归属，命令会提示原因并返回非零状态。

“已构建”表示本地引擎入口文件存在且非空。GNOME 主题选择显示“已配置”表示当前主题能在主题库中找到，Qt 登录文件显示“已配置”表示内容与 ThemeBridge 写入的样式和搜索路径一致。

| 结果 | 含义 |
| --- | --- |
| 已加载 | 进程映射了已部署的 GTK 模块，或本地及已部署目录中的 Qt 插件。实际绘制仍可能回退或由应用接管 |
| 未加载 | 已找到 Qt 控件库，未见对应插件。请等窗口打开后再查，首次应用后需重新登录 |
| 未知 | 进程已退出、读取受限、无法确认插件身份或 Widgets 可能是间接依赖。GTK 读取 CSS 后可解除映射，无法据此判断外观 |

点击管理器中的应用行时，按需核对本用户的进程归属、PID、状态和启动刻度。`processes` 还会按需检查文件映射和匹配进程的短名称。两者均不读取目标进程的命令行、环境变量或内存内容，也不会关闭应用。详见[实例核实范围](docs/process-evidence.md)。

## 开发与验证

下一阶段的目标是让主题作者[一次编写，到处运行](docs/architecture.md#主题作者与引擎的分工)。作者只需描述设计和差异，ThemeBridge 负责跨框架的控件、布局与绘制适配。按[统一视觉路线图](docs/visual-roadmap.md)，重构前先建立双布局综合样例，后续结合真实应用验收。当前可用的字段见[版本 2 主题格式](docs/theme-format.md)。

[离线检查设置导航](docs/theme-definition.md#不启动桌面解释一个设置导航项)可查看间隔、基线、焦点和状态颜色的来源，按[原生参照图](docs/navigation-reference.md)复核。开发者可用[七端设置页回放](docs/settings-navigation.md)核对导航的实际图文间隔、焦点和命中。含 `controls.navigation` 的草稿暂不支持导入桌面。

先运行 `python3 tools/check_workflow.py` 核对[项目看板](AGENTS.md)。另见[架构](docs/architecture.md)、[发行包暂存](tools/BUILD.md#为发行包暂存文件)、[版本管理与回退](docs/versioning.md)和[变更记录](CHANGELOG.md)。

[管理器](themebridge/gui.py)和[命令行](themebridge/cli.py)共用[桌面偏好](themebridge/core.py)、[集成与恢复](themebridge/integration.py)和[同步逻辑](themebridge/sync.py)。[GTK](engines/themebridge-gtk/README.zh-CN.md) 和 [Qt](engines/themebridge-qt/README.md) 引擎负责原生绘制，无需单独安装。

修改[共享参数](tokens.json)或[内置主题](builtins/)后，运行 `python3 tools/tokens.py` 更新 [GTK 3 色板](engines/themebridge-gtk/src/sass/_accent.scss.in)、[GTK 4 变量](engines/themebridge-gtk/src/theme-light/gtk4/tokens.css)和 [Qt 头文件](engines/themebridge-qt/common/tokens.h)，然后重新构建。构建完整主题包后可运行以下检查。图形测试需要显示环境，也可用 `xvfb-run -a` 在虚拟显示中运行。

```sh
python3 tools/tokens.py --check
python3 -m unittest discover -s tests -v
tools/check-import-qt.sh
python3 tools/check-import-manager.py
python3 tools/check-navigation-deployment.py
python3 tools/check-thumbnails.py
python3 tools/check-manager.py
python3 tools/check-transitions.py
tools/check-runtime.sh
tools/check-visual.sh --reading --output build/reading
# 已安装 Nautilus 时，可在隔离环境中检查文件列表、多选和窄窗搜索
tools/check-visual.sh --files --output build/files
```

打开 `build/reading/index.html`，可[对照原生 libadwaita 和六个预览窗口](tools/visual/README.md#阅读清单整窗检查)。重复运行时请指定新目录。普通按钮改色及恢复见[按钮用例](tools/visual/button-cases.md)和[单字段影响检查](tools/visual/impact.md)。
