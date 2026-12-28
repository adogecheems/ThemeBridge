# ThemeBridge　主题桥

在 GNOME 上预览并统一 GTK 3、GTK 4、libadwaita、Qt 5/6 Widgets 和 Qt 6 Quick Controls 的外观。主题库内置三种 **Adwaita** 变体，还可以[导入自己的主题](docs/theme-format.md)。

![ThemeBridge 主题库](docs/library.png)

| Adwaita 变体 | 命令行标识 | 外观特点 |
| --- | --- | --- |
| 标准（默认） | `standard` | libadwaita 使用 GNOME 原生外观，其他框架以它为基准 |
| 柔和 | `soft` | 浏览区和卡片轻染。独立按钮、输入框和普通分组列表更宽松，工具栏保持紧凑 |
| 染色 | `enhanced` | 沿用标准布局。浏览区、工具栏和侧栏分层着色，选区、活动标签与键盘焦点更醒目 |

柔和与染色会在窗口底色和文件浏览区分别混入 2% 和 6% 的系统强调色。收起侧栏后，列表、网格和搜索结果仍保留变体底色。柔和使用中性悬停和强调色选中，染色的悬停与多选都使用强调色。主次侧栏保留原有的明暗差。文档正文、图片和媒体内容保持原色。高对比度下停用额外染色。

首次使用时默认选中“标准”。升级后仍沿用当前可用的变体。原“标准增强”改名为“染色”，命令行标识和 GTK 主题名保持不变。例如，`ThemeBridge-pink` 仍对应染色，`ThemeBridge-standard-pink` 对应标准。

[外观页](docs/manager.png)　[标准变体](docs/standard.png)　[染色变体](docs/library-multiple.png)　[架构和扩展方法](docs/architecture.md)　[深色主题库](docs/library-dark.png)　[深色预览](docs/manager-dark.png)　[项目看板和开发流程](AGENTS.md)　[构建依赖与运行时测试](tools/BUILD.md)

## 安装和启动

- **发行包**　由包管理器安装、更新和卸载程序、引擎、内置主题及一个应用菜单入口。安装后可搜索 ThemeBridge 或运行 `themebridge`。打包者请看[暂存发行包](tools/BUILD.md#为发行包暂存文件)。
- **开发版**　从项目目录运行 `./bin/themebridge`。构建和应用主题都不会创建菜单入口。已有的开发版快捷方式可以继续使用。

两种方式共用桌面集成。安装或启动程序不会切换主题，应用主题也不会安装程序。下文的命令以开发版为例，使用发行包时将 `./bin/themebridge` 换成 `themebridge`。

## 先预览

使用开发版时，在项目根目录执行以下命令。已构建当前版本时，直接运行最后一行即可。从版本 1 主题格式升级时，请重新构建，让管理器、内置主题和引擎一同更新。

```sh
python3 tools/build.py
python3 tools/build.py --check
./bin/themebridge
```

管理器基于 Python、PyGObject、PyCairo、GTK 4 和 libadwaita。需要支持九种强调色的 GNOME 设置架构、GTK 3/4 类型库及对应的 Qt 运行库。Qt Quick 预览和加载诊断还需要 `qml6`。已验证环境为 Arch Linux x86-64、Python 3.14、GTK 3.24/4.24、libadwaita 1.10、Qt 5.15/6.12。其他版本尚未全面验证。

1. 在“主题库”先选主题，再选变体。只有 Adwaita 时也使用同样的卡片布局。[导入更多主题](docs/library-multiple.png)后，可以并排比较播放器。下方的搜索框和选中行展示各变体的差别。名称旁的勾表示当前预览，使用键盘时描边指示焦点。
2. 在[外观](docs/manager.png)调整明暗模式和强调色。风景和播放器随草稿更新，色块上的勾标出当前选择。“跟随系统”对应 GNOME 的默认明暗偏好（`default`）。点击撤销按钮可重新读取桌面设置。
3. 在[控件预览](docs/engines.png)核对草稿，点击列表中的框架，在独立窗口打开阅读清单。每个窗口有自己的设置目录，可以并排比较 GTK 和 Qt。改变草稿后重新打开预览即可。
4. 在[桌面集成](docs/integration.png)查看当前 GNOME 外观、主题应用和同步状态。展开“本地引擎文件”可查看五个框架各自的文件状态。缺少文件或导入主题需要更新引擎时，列表会自动展开。文件就绪不代表运行中的应用已加载对应插件。

## 应用前检查引擎能力

用 `./bin/themebridge frameworks` 查看六个框架的本地文件和可用操作，或加 `--json` 查看缺失路径。命令行默认检查标准蓝色浅色，管理器“桌面集成”页按当前预览选择检查。文件就绪后可用 `status` 和 `processes` 进一步核对实际加载情况。libadwaita 在管理器中展示，不提供独立的阅读清单预览。

运行 `./bin/themebridge capabilities` 可查看六个框架支持的控件效果和回退方式。下面两条命令分别查询普通按钮底色，以及引擎遇到未知绘制模板时的处理。

```sh
./bin/themebridge capabilities --effect button.background --json
./bin/themebridge capabilities --drawing-style future --json
```

查询使用[引擎 API 版本 2](docs/theme-format.md#绘制风格和引擎能力)，不读取桌面设置，也不要求先构建或安装主题包。省略 `--style` 时查询 Adwaita 标准，使用 `native` 模板。检查已部署的主题请使用 `status`。

## 检查主题是否生效

打开管理器、应用主题或进入“桌面集成”时，管理器会在后台检查当前已应用的 ThemeBridge 主题。“桌面集成”和 `status` 会单独列出上次成功应用的主题与变体。浏览主题、打开预览、取消确认或应用失败时，这项记录都保持不变。只有确认主题加载异常时，窗口顶部才显示提示。点击“查看详情”可了解哪些引擎受到影响及原因。修复后点击“重新检查”，问题解决后提示会消失。

例如，已应用“海港 晨潮”时，如果已应用记录缺少绘制参数或参数版本不受支持，Qt 会回退到“Adwaita 标准”。请检查主题源文件并重新应用。检查不会改写主题文件或桌面设置。

主题配置有效时，未指定 `drawingStyle` 的主题使用 `standard` 模板。指定了格式合法但未知的模板时，引擎保留主题参数，改用 `enhanced` 模板。内置“染色”变体的命令行标识是 `enhanced`，绘制模板是 `tinted`。

随时运行 `./bin/themebridge status` 可查看完整诊断。它会列出桌面请求的主题、各引擎的加载结果和回退原因。系统高对比度优先、检查超时或无法实测时，命令行会说明情况，管理器不会因此提示主题加载失败。

GTK 3 和 GTK 4 需要图形显示。Qt 5/6 Widgets 和 Qt Quick 6 分别离屏检查，Quick 会用 `qml6` 创建按钮并确认实际加载的控件样式。缺少 `qml6` 时会提示 Quick 无法实测，其他检查照常运行。已打开的应用可能沿用之前的主题，也可能自行指定样式。

## 导入主题

**当前只接受版本 2 的 `.tbtheme`。** 导入版本 1 文件会提示版本不受支持，原文件保留。主题库会跳过个人目录里的旧文件，其他有效主题和桌面恢复仍可用。请按[升级步骤](docs/theme-format.md#从版本-1-升级)在副本上修改。`migrate` 只处理旧版自动安装的程序和桌面集成。

在“主题库”标题栏左侧点击 **导入主题**，选择一个本地 `.tbtheme` 文件。窗口较窄时，按钮只显示加号。可以直接打开[海港](examples/harbor.tbtheme)体验独立的青绿色板，或打开[纸墨](examples/paper.tbtheme)让强调色跟随 GNOME。导入后立即显示第一个变体，选择“调整外观”可预览深浅色。无需编辑源码或重新编译。

```sh
./bin/themebridge import examples/harbor.tbtheme
./bin/themebridge preview gtk4 --style user-harbor-daybreak
```

内置 [Adwaita](builtins/adwaita.tbtheme) 与个人主题使用同一种文件格式。可以复制它，修改顶层 `id` 和 `name`，在 `defaults` 设置主题默认值，在 `variants` 只填写各变体的差异，再[导入副本](docs/theme-format.md#从内置-adwaita-制作个人主题)。

导入只保存配置。重复导入同一文件会选中已有主题，重名或格式错误会提示原因。要单独调整普通文字按钮的浅色底色，可参考[湖畔示例](docs/theme-definition.md)设置 `controls.button.background.light`，保留输入框和主按钮的配色。删除该字段即可恢复继承。

## 应用和恢复

在管理器中点击“应用”并确认，或运行 `apply`，可启用当前用户的桌面集成。GTK 从当前配色的链接加载内置主题，Qt 加载当前程序提供的插件。个人主题仅生成所选变体的资源。应用和恢复都不会写入程序文件、图标或应用菜单。

确认后，管理器在后台校验并应用或恢复主题。等待期间可以浏览其他页面。成功后主窗口留在当前页面并更新外观。通过命令行切换后，再次打开已在运行的管理器也会读取最新设置，保留尚未应用的草稿。

每次应用或同步完成后，`$XDG_DATA_HOME/themes/`（默认 `~/.local/share/themes/`）中只有一个由 ThemeBridge 管理的 GTK 链接。链接名随变体、强调色和明暗变化。第三方主题选择器只会列出当前配色。切换变体请用管理器或 `apply --style`。其他主题及用户自建的链接会保留，目标路径已被占用时会停止切换。

个人变体首次使用时会在私有目录生成九种强调色的明暗资源，共 18 套。再次切回时会先检查缓存。主题内容或引擎变化、缓存不完整时自动重新生成。清理缓存不影响当前外观或恢复记录。

在已打开的 GTK 4 窗口中，强调色可能已经更新，控件尺寸仍沿用启动时的变体。如果其他程序仍显示旧外观，请先完全退出该程序再打开。只关闭窗口可能会保留后台进程。若管理器提示无法重载样式，也请完全退出后重开。仍有异常时，可在“桌面集成”中重新检查主题，或运行 `./bin/themebridge status` 核对 GTK 4 的用户样式导入。

**首次应用、更换程序路径或恢复后请重新登录**，使新启动的 Qt 应用继承正确的插件路径。开发版使用当前项目的 `bin/themebridge` 和 `build/bundle/`，请保留这两个路径。要换到另一个目录或发行包，先关闭原管理器，再从新位置启动并应用一次。原来的恢复记录会保留。

默认开启自动同步。GNOME 的强调色或明暗偏好改变后，监听进程会合并同一轮收到的通知，按最新选择在当前变体的 18 套 GTK 配色之间切换。Qt 插件从已应用记录读取变体，直接读取 GNOME 的配色和无障碍偏好。手动改用外部 GTK 主题后，Qt 仍使用上次应用的变体。同步进程不会改写手动选择的其他 GTK 主题，高对比度开启时暂停切换。关闭自动同步只影响 GTK 联动，Qt 和原生 libadwaita 仍能响应系统设置。

如果曾单独安装 `adw-gtk3` 或 `themebridge-gtk`，GTK 4 的窗口按钮可能在悬停或按下时多出一层背景。应用或同步时，ThemeBridge 会在 `gtk-4.0/gtk.css` 中临时注释掉直接指向这些用户主题的 `accent-widgets.css` 导入，保留其他个人样式。已启用桌面集成的用户可运行一次 `./bin/themebridge sync`，再重新打开受影响的应用。

要退出集成，在“桌面集成”中选择“恢复并移除桌面集成”。恢复会撤销仍由 ThemeBridge 管理的设置，移除主题链接、生成的个人主题资源和登录配置。之前暂停的导入会在原处重新启用，手动修改或删除的注释保持现状。管理器仍可使用，已导入的主题和手动更改会保留。若主题链接或受管文件已被修改，工具会指出冲突并停止覆盖。

**卸载软件或删除开发目录前，请先恢复桌面集成**，或从另一个保留的版本重新应用主题。若原程序已移除，也可从新位置运行 `restore`。

以下命令可以单独使用。前三行只查看状态或预览。后三行分别执行应用、手动同步、恢复。

```sh
./bin/themebridge styles
./bin/themebridge status
./bin/themebridge preview qt6 --style soft --accent teal --scheme prefer-dark
./bin/themebridge apply --style standard --accent pink --scheme default
./bin/themebridge sync
./bin/themebridge restore
```

用 `styles` 列出变体标识。`preview` 和 `apply` 省略 `--style` 时沿用上次成功应用且仍在主题库中的变体。没有可用记录时使用“Adwaita 标准”。如果在其他工具中换成了外部 GTK 主题，ThemeBridge 会保留上次选择和恢复记录，暂停 GTK 同步。再次执行 `apply` 会重新启用所选主题。省略颜色或模式时沿用 GNOME 当前值。预览目标包括 `gtk3`、`gtk4`、`qt5`、`qt6` 和 `quick`。给 `apply` 传入 `--no-sync` 可关闭 GTK 自动同步。使用 `./bin/themebridge --help` 查看命令。

### 迁移旧版桌面集成

如果新版的 `status` 显示“待迁移”，请关闭原管理器，从要保留的新版运行一次以下命令。

```sh
./bin/themebridge migrate
```

**有 54 或 72 个旧版 GTK 入口时**，命令会按[桌面恢复记录](docs/architecture.md#文件和接口版本)逐个核对链接和目标，只保留当前配色的一个受管入口。个人变体的 18 套配色保存在私有目录。若桌面已手动切到其他 GTK 主题，迁移保留该设置，GTK 同步继续暂停。新版本的应用和同步也会在成功切换时收拢旧入口。要保留原来的自动同步开关并切换到新版程序路径，请直接运行 `migrate`。

**有旧版自动安装的程序副本时**，命令还会核对第 2 版安装清单和菜单入口，移除该副本及其用户菜单入口，保留开发版快捷方式。这类安装需要显式迁移。更早的安装记录请先用原管理器恢复。

迁移保留最初的恢复记录、当前选择和自动同步开关。再次执行不会重复迁移。若程序路径改变，请重新登录，让 Qt 使用新路径。可运行 `./bin/themebridge status` 核对选择和同步状态。若受管链接、配置或个人主题已更改，迁移会停止并保留现场。要退出集成，运行 `./bin/themebridge restore`，仍由主题桥管理的设置会恢复到首次应用前。

### 默认写入范围

所有路径均位于当前用户目录中，遵循 XDG 目录设置。已有的独立主题和插件安装保持原样。

| 位置 | 用途 |
| --- | --- |
| `~/.local/share/themebridge/` | 桌面集成记录 `.themebridge-integration.json`，包括已应用选择、绘制参数、恢复信息，以及独立存放的个人变体资源 |
| `~/.local/share/themes/ThemeBridge-*` | 指向当前程序的内置主题或已生成个人主题的链接 |
| `~/.config/themebridge/themes/` | 导入的个人主题配置，恢复桌面设置后仍保留 |
| `~/.config/gtk-4.0/gtk.css` | 为 libadwaita 应用导入所选变体的样式，标准沿用原生绘制 |
| `~/.config/environment.d/99-themebridge.conf` | Qt Widgets 与 Qt Quick 共用的样式键 `ThemeBridgeQt` 和插件搜索路径 |
| `~/.config/autostart/themebridge-sync.desktop` | 启用同步时在 GNOME 登录后监听设置 |
| `~/.cache/themebridge/` | 与旧版互斥的锁文件，`variants/` 缓存最近切走的个人变体 |
| `org.gnome.desktop.interface` | 按需设置 gtk-theme、accent-color、color-scheme |

显式指定其他样式的应用、自绘控件、部分沙箱程序和 Qt 5 Quick 可能保留各自的外观。当前版本未接管系统登录脚本或覆盖应用自定义启动参数。

## 检查运行中的应用

**关窗后重开仍显示旧外观？** 在“桌面集成”中点击“检查常驻应用”。先保存工作，退出相关应用，等状态变为“已断开”再打开。管理器仅在此窗口打开时跟踪桌面会话中已注册的部分应用，不会关闭程序。连接状态无法证明窗口的外观是否已更新。

在 Linux 上运行 `./bin/themebridge processes`，列出当前用户能识别的图形应用进程。只查一个应用时，把下例中的 `1234` 换成它的 PID。

```sh
./bin/themebridge processes --pid 1234
./bin/themebridge processes --pid 1234 --wait
```

加 `--wait` 只等待指定进程退出，不会发送信号。若超过 30 秒或无法确认进程归属，命令会提示原因并返回非零状态。

“已构建”表示本地引擎入口文件存在且非空。GNOME 主题选择显示“已配置”表示当前主题能在主题库中找到，Qt 登录文件显示“已配置”表示内容与 ThemeBridge 写入的样式和搜索路径一致。

进程快照单独检查应用实际加载的插件。即使 Qt 登录文件显示“已配置”，已打开的 Qt 6 Widgets 应用仍可能显示“未加载”。首次应用后请重新登录，重新打开应用，再查询新进程。

- **已加载**　Qt 插件的可执行映射与本地构建或当前部署的插件文件相符。插件可能回退到另一种主题，应用也可能自行绘制控件。用 [`status`](#检查主题是否生效) 在独立进程中检查当前部署和回退原因。
- **未加载**　本次读到了对应的 Qt Widgets 或 Qt Quick Controls 库，未见相应插件的可执行映射。应用还在启动时，等窗口打开后再查一次。
- **未知**　进程已退出、权限受限、无法识别控件库、插件文件身份不明确或 Widgets 可能是 Quick 的间接依赖。例如，更新后应用仍映射改名为 `.so.old` 的旧插件时，需重开应用再查。GTK 3、GTK 4 和 libadwaita 的 CSS 读完后可以解除映射，无法据此确认样式。

仅此命令按需读取 `/proc`。查询使用进程目录归属、文件映射和匹配进程的短名称，不读取进程命令行、环境变量或内存内容。列表跳过其他用户及无法识别框架的进程，汇总读取失败的数量。管理器、自动同步和 `status` 不会扫描进程。

## 开发与验证

开始协作前运行 `python3 tools/check_workflow.py`，核对[项目看板](AGENTS.md)及在制数量。查阅[版本管理与回退](docs/versioning.md)和[变更记录](CHANGELOG.md)了解如何复现某次提交、验证发布条件和处理升级。

[共享参数](tokens.json) 定义九组系统强调色和默认尺寸、混色比例。[内置主题文件](builtins/) 定义明暗色板及各变体的差异。生成器输出 [GTK 3 色板](engines/themebridge-gtk/src/sass/_accent.scss.in)、[GTK 4 变量](engines/themebridge-gtk/src/theme-light/gtk4/tokens.css) 和 [Qt 头文件](engines/themebridge-qt/common/tokens.h)。调整参数后运行 `python3 tools/tokens.py` 并重新构建。libadwaita 的常规控件跟随变体，连体按钮、窗口控制按钮等保留原生形状。

[图形管理器](themebridge/gui.py) 和 [命令行](themebridge/cli.py) 共用 [桌面偏好](themebridge/core.py)、[桌面集成与恢复](themebridge/integration.py) 和 [同步逻辑](themebridge/sync.py)。原生控件绘制分别由 [ThemeBridge GTK](engines/themebridge-gtk/README.zh-CN.md) 和 [ThemeBridge Qt](engines/themebridge-qt/README.md) 实现。两个引擎各自的独立安装脚本不属于 ThemeBridge 安装流程。

```sh
python3 tools/tokens.py --check
python3 -m unittest discover -s tests -v
tools/check-import-qt.sh
python3 tools/check-import-manager.py
python3 tools/check-thumbnails.py
python3 tools/check-manager.py
python3 tools/check-transitions.py
tools/check-runtime.sh
tools/check-visual.sh --reading --output build/reading
# 已安装 Nautilus 时可在隔离环境中检查真实文件列表、多选和窄窗搜索
tools/check-visual.sh --files --output build/files
```

先构建完整主题包再运行测试。管理器、缩略图和运行时测试需要图形显示，可用 `xvfb-run -a` 在虚拟显示中运行。缩略图测试只提供 GTK 4 增强样式，检查内置变体和[海港样例](examples/harbor.tbtheme)在九种强调色和两种明暗模式下的大图与小图，并比对 Adwaita 和导入副本的渲染结果。管理器测试使用临时用户目录及内存设置，命令行测试通过临时设置文件验证跨进程同步。

[阅读清单整窗检查](tools/visual/README.md#阅读清单整窗检查)会生成 `build/reading/index.html`，可对照原生 libadwaita 和五个实际预览的布局、颜色、键盘焦点与交互。重复运行时请指定新的输出目录。

用 [`tools/check-visual.sh --buttons`](tools/visual/button-cases.md) 对照六个框架中普通按钮改色前、改色后和删除覆盖后的实际控件。各阶段报告的复核方法见[单字段影响检查](tools/visual/impact.md)。
