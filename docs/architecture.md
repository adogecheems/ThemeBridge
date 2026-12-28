# ThemeBridge 的主题与变体

主题库内置 Adwaita 的标准（默认，`standard`）、柔和（`soft`）和染色（`enhanced`）三种变体。“外观”页单独编辑强调色和明暗偏好。预览、命令行和应用操作通过相同的变体标识找到引擎参数。

## 四个独立选择

| 选择 | 示例 | 存储和用途 |
| --- | --- | --- |
| 主题 | Adwaita | [内置文件](../builtins/adwaita.tbtheme) 的顶层 `id` 为稳定标识，`name` 用于在主题库中分组 |
| 变体 | 柔和 | `variants.soft.name` 是显示名，配置键 `soft` 是稳定标识 |
| 强调色 | 粉色 | GNOME 的 `accent-color`，支持九个枚举值 |
| 明暗偏好 | 深色 | GNOME 的 `color-scheme`。构建时只有浅色与深色两种资源，“跟随系统”（`default`）和“浅色”（`prefer-light`）共用浅色资源 |

同一个变体只需要一份定义。示例中的组合使用 `ThemeBridge-soft-pink-dark` 作为 GTK 主题名。把粉色换为绿色后，名称变为 `ThemeBridge-soft-green-dark`，控件尺寸保持不变。目录名与默认选择分开处理。染色沿用早期的 `ThemeBridge-pink-dark`，标准对应 `ThemeBridge-standard-pink-dark`，升级后仍可识别已应用的组合。

## 草稿与已应用选择

每个管理器窗口持有自己的草稿。命令行预览有独立的设置目录。两者都从上次成功部署的选择和 GNOME 当前偏好开始编辑。外部进程切换主题后，重新激活管理器会刷新桌面集成状态。未应用的草稿仍留在原窗口，点击撤销可重新载入已应用选择。

桌面记录的 `selection` 包含主题 `theme`、变体 `variant`、命令行键 `style` 和本次解析的 `profile`。标识取自注册时的原始字段，主题和变体名都可以包含连字符。固定配色来自主题参数，系统强调色与明暗仍取自 GNOME。外部工具换成未受管的 GTK 主题时，保留这份选择并暂停 GTK 同步。主题库中已找不到该变体时，后台同步不会自行选用其他变体。旧桌面记录仍可按原有 `style` 读取。

应用、同步与恢复串行修改同一个用户数据目录。切换时先校验资源和受管路径，暂存新文件。设置和路径写入成功后才原子替换记录。写入失败时按相反顺序撤回已经完成的步骤。恢复成功后移除记录，下次应用重新记录桌面的初始偏好。清理缓存不会释放部署锁或删除当前选择。

## Adwaita 变体对照

标准直接使用 GNOME 当前的 libadwaita。下表记录在 libadwaita 1.10 下用于对齐其他框架的参考值，尺寸使用逻辑像素。标题栏高度不含分隔线。应用和大字号可以增加控件高度。

| 变体 | 绘制模板 | 控件圆角 | 卡片圆角 | 按钮高度 | 标题栏高度 | 窗口染色 | 栏位染色 | 选中行 | 选中行悬停 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 标准 | `native` | 9 | 12 | 34 | 46 | 0% | 0% | 原生 | 原生 |
| 柔和 | `relaxed` | 12 | 12 | 40 | 46 | 2% | 4% | 原生 | 原生 |
| 染色 | `tinted` | 9 | 12 | 34 | 46 | 6% | 15% | 30% | 38% |

窗口和栏位各自从原始底色混入同一种强调色，避免重复叠色。半透明的普通按钮和单行输入框自然透出窗口底色。深色卡片保留在原生窗口上的合成色，选中行继续以卡片为底。

柔和只放宽内容区的独立按钮、输入框和普通分组列表行。行的上下留白各增加 3 像素，标题栏、连体控件和紧凑表格保留原生尺寸。柔和与染色都给标题栏、工具栏和侧栏叠加系统强调色。染色还覆盖标签栏，以及导航项、列表、标签页和切换按钮。交互底色按悬停 12%、选中 30%、选中后悬停 38%、按下 46% 区分。正文、编辑区和语义色保持原样。

三个变体都沿用原生主按钮底色。青色 `#2190a4` 配白字的常态对比度约为 3.76∶1。旧模板对主按钮的亮度限制仍用于相应个人主题。高对比度下优先使用系统反馈，变体的额外染色和宽松布局停用。关闭动画时保留终态。

GTK 3 的开关和标签页在鼠标按住期间没有独立的按下样式状态。开关在释放时切换，点击另一标签会直接选中。主题保留这些控件原有的悬停和选中反馈。

滑块和开关的圆钮直径为 20。常态用 80% 白色与 20% 视图底色混合，开关打开或指针悬停时用白色。投影向下偏移 2，按原生 libadwaita 的 4 像素模糊效果校准。GTK 3 与 GTK 4 的模糊半径定义不同，Qt Widgets 和 Quick 共用[径向渐变](../engines/themebridge-qt/common/knobshadow.h)，按缩放比例在 1× 与 2× 的实测透明度之间插值。Quick 在同一缩放比例下复用缓存的投影。禁用时去掉投影。

## 引擎和主题

[框架注册表](../themebridge/engines.py)记录六个框架的引擎、受支持操作、控件效果、回退说明和文件。五个框架声明了独立预览，libadwaita 使用管理器窗口。按操作选取框架后，由同一适配器处理的一组框架只需调度一次。未声明的操作不会进入其他适配器。

`capabilities` 查询静态声明。`frameworks` 和管理器检查本地文件，文件为空也会报告缺失。仅缺少独立预览程序时仍可应用主题。构建检查和发行包暂存共用 `bundle_files()`，在运行时必需文件之外包含预览程序、主题索引、图片和 QML 源文件。

ThemeBridge GTK 为 GTK 3、GTK 4 和 libadwaita 提供样式。独立构建的模板名为 `themebridge-gtk` 和 `themebridge-gtk-dark`，管理器根据变体和配色生成 `ThemeBridge-*` 主题。ThemeBridge Qt 为 Qt 5/6 Widgets 和 Qt 6 Quick 提供 `ThemeBridgeQt` 样式，Quick 通过 `ThemeBridgeQt.Theme` 读取配色和尺寸。引擎名称与主题库中的 Adwaita 或导入主题名称相互独立。

[GTK 适配器](../themebridge/gtk_adapter.py)负责主题命名、模板选择、预览程序和样式表诊断。GTK 3 和普通 GTK 4 在隔离进程中按主题名加载，再与注册的样式入口比对。libadwaita 使用管理器窗口，缩略图只生成所需的叠加样式。标准变体保留原生绘制。

GTK 适配器为当前配色规划一个公开名称。内置配色留在程序目录，个人变体的 18 套配色留在 `$XDG_DATA_HOME/themebridge/themes/`。应用或同步后，恢复记录的 `themes` 数组只包含当前名称。恢复后移除该入口。

部署核心在锁内按记录核对旧链接和目标路径。变体名不同时，先准备新资源和新链接，旧资源仍可读。同名链接换来源时原子替换链接，同名个人资源更新时用 Linux 的 `renameat2(RENAME_EXCHANGE)` 交换目录。沿公开链接核对 GTK 3 和 GTK 4 入口，写入设置，再次验证后撤下旧链接及其资源，最后发布新记录。中断时按相反顺序撤回改动。未登记的路径即使名称与内置配色相同也不接管。

[Qt 适配器](../themebridge/qt_adapter.py)按注册表选择 Widgets 和 Quick 的插件目录、预览程序与检查目标。登录文件将 Qt 6 和 Qt 5 插件目录排在原有 `QT_PLUGIN_PATH` 之前，Quick 模块目录排在原有 `QML_IMPORT_PATH` 之前。部署核心按上次使用的程序路径核对文件归属，切换程序来源或恢复时保留用户自行修改的配置。独立预览和诊断只为子进程设置当前构建的插件路径。

## 软件安装与桌面集成

[发行包暂存工具](../tools/stage_package.py)把运行程序、引擎与内置资源放入 `/usr/lib/themebridge/`，另提供命令行链接、图标和一个系统菜单入口。安装、升级和卸载由包管理器负责。开发版以源码目录为程序根目录，使用 `build/bundle/` 中的引擎和主题。两种来源都直接运行各自的 `bin/themebridge`，包括自动同步进程。

[桌面集成](../themebridge/integration.py)在用户数据目录中记录应用前的偏好、最后写入的设置、程序和主题包路径、受管链接及生成文件清单。切换来源时先按原路径核对文件，再更新链接和配置。恢复不依赖原程序仍存在。只有用户单独执行 [迁移](../themebridge/legacy.py) 时，才会核对并移除旧版自动安装的副本及对应菜单入口。

## 文件和接口版本

主题格式、已应用的绘制参数快照和引擎能力接口共用 [`rules.VERSION`](../themebridge/rules.py)，当前为 `2`。桌面集成记录独立编号。升级主题时只编辑 `.tbtheme` 的副本，其他文件由程序或构建工具维护。

| 文件或接口 | 当前版本 | 使用者和用途 |
| --- | --- | --- |
| `.tbtheme` 的 `version` | 2 | 内置主题和个人主题的源文件，包含 `defaults` 和 `variants`。导入拒绝版本 1，加载个人目录时跳过并保留旧文件 |
| `selection.profile.version` | 2 | 为内置和个人变体生成的绘制参数。Qt 要求显式版本号，缺失或版本不支持时报告 `unsupported-version` |
| `capabilities --json` 的 `apiVersion` | 2 | 声明引擎支持的模板、效果和回退方式。构建产物用 `.themebridge-import-v2` 标记导入支持 |
| `.themebridge-integration.json` 的 `version` | 1 | [桌面恢复记录](../themebridge/integration.py)，保存受管路径、文件清单和修改前后的偏好。恢复时无需重新解析原主题 |
| `.themebridge-install.json` 的 `version` | 2 | [旧版自动安装记录](../themebridge/legacy.py)，由 `migrate` 核对。此命令不会转换个人主题 |

## 数据如何流动

1. **定义**　[Catalog](../themebridge/catalog.py) 载入[基础参数](../tokens.json)和 [builtins/](../builtins/) 中的每份 `.tbtheme` 文件。内置和个人主题共用[读取与注册逻辑](../themebridge/packages.py)。[解析器](../themebridge/definition.py)先独立校验 `defaults`，再按变体合并尺寸、混色、明暗色板、绘制模板和控件覆盖。全部变体通过后才加入目录。
2. **构建**　[生成器](../tools/tokens.py) 输出 GTK 所需的 Sass 和 CSS 参数，同时把内置变体的明暗色板、显式按钮底色、尺寸、混色比例、绘制模板、主题和变体标识写入 C++ 风格表。[构建器](../tools/build.py) 生成每种配色的 GTK 3/4 原生主题目录、共享的 Qt 插件及预览程序。构建期无需 GNOME 会话。
3. **选择**　[主题库](../themebridge/library.py) 从目录读取主题和变体。两组卡片分别按最多两列和三列排列，随窗口变窄换行。单张卡片和末行卡片保持相同列宽。窗口记住每个主题最后选择的变体。“外观”页和主题库共用草稿及预览图。只有确认应用的组合才成为桌面设置。
4. **应用**　管理器在确认时读取草稿，后台线程与命令行共用部署逻辑。在部署锁内完整检查一次主题包和文件归属，再更新 GTK 链接、libadwaita 导入规则、Qt 搜索路径、同步启动项和 GNOME 设置。遇到冲突时保留原文件，写入失败时回滚已完成的步骤。
5. **运行**　GTK 3 和普通 GTK 4 加载对应的 CSS。libadwaita 加载 `accent-widgets.css` 统一入口。标准只声明内部参数和加载标记，柔和、染色按需引入栏位、尺寸及状态样式。Qt Widgets 和 Quick 共用 [ThemeBridge Qt 主题核心](../engines/themebridge-qt/common/theme.cpp)，监听桌面集成记录中的 `selection`，直接读取 GNOME 的色彩、明暗与无障碍偏好。预览在隔离目录单独写入草稿快照。
6. **联动**　[同步服务](../themebridge/sync.py) 按需监听 GNOME 偏好，切换 GTK 的配色和明暗版本。同步沿用记录中的程序来源和最初的恢复点。切换前后重新读取偏好，如果选择已变化就撤销本次入口并按最新偏好重试一次，后续变化由监听器合并处理。个人配色在公开前按清单核对，手动修改会阻止切换。手动选择未受管理的 GTK 主题、高对比度开启或移除集成时，暂停同步。

应用、迁移和同步共用 [GTK 4 导入处理](../themebridge/gtk_imports.py)。在用户主题目录中，`adw-gtk3`、`themebridge-gtk` 及其深色版本可能带有单独的 `gtk-4.0/accent-widgets.css`。为避免和当前变体同时生效，程序将 `gtk.css` 顶层直接指向这些文件的导入原地注释，保留导入原文和校验值。恢复时只重新启用原文、校验值和路径仍匹配的导入。其他导入、条件规则及后续个人改动保持原样。

[管理器](../themebridge/gui.py)在应用或恢复成功后重新加载当前进程的 `gtk.css`，从原路径解析个人导入。启动时若已有样式，管理器仅在 `GtkSettings` 初始化期间监听 GTK 的私有信号 `gtk-private-changed`，按解析后的规则唯一匹配用户样式。无法确认时保留原样并提示重开，以免叠加新旧变体。启动时没有样式则自建用户级 `Gtk.CssProvider`，绑定系统明暗、对比度和减少动画偏好。预览草稿单独绘制。

## 主题诊断

[管理器和命令行共用的诊断](../themebridge/diagnostics.py)将 GNOME 的主题名、明暗、强调色和高对比度写入临时设置，保留真实的 XDG 数据目录供引擎读取。各检查进程有独立的超时限制。诊断跳过预览的资源生成步骤，以便发现已部署配置的缺失或损坏。

管理器在后台检查已应用的主题，同时最多运行一组检查。设置变化或用户要求复查时，只采用最新请求的结果。未应用、手动切换到其他桌面主题或启用高对比度时，管理器清除提示并跳过检查。窗口只展示已确认的加载问题。`status` 保留所有结果，包括超时、无法实测和系统高对比度覆盖。

- Qt 5/6 Widgets 预览程序使用本地插件离屏启动，传入 `--diagnose` 后读取样式属性并退出。加载结果一致时合并两项 Widgets 报告。
- Qt Quick 6 使用 `qml6` 离屏运行[独立检查](../themebridge/samples/Diagnose.qml)。从 `QtQuick.Controls` 创建按钮，核对它是否采用 `ThemeBridgeQt` 实现和对应尺寸，再读取 `ThemeBridgeQt.Theme` 的 [QML 诊断属性](../engines/themebridge-qt/README.md#查询主题加载结果)。仅能导入配色插件时不会判定控件样式加载成功。
- [GTK 检查进程](../themebridge/samples/gtk_diagnose.py)按名称加载主题，将 GTK 解析后的规则与部署目录下的样式表对照。缺失时再与系统 Adwaita 对照。解析失败或无法确认时报告原因。高对比度下跳过普通 GTK 样式检查。
- 检查范围不包含正在运行的其他进程、应用自绘内容或 libadwaita 的用户 CSS 叠加效果。主题包文件检查与本次引擎加载结果分开显示。

## 预览如何渲染

[缩略图管理器](../themebridge/thumbnails.py) 为当前配色启动独立的 [GTK 4 与 libadwaita 渲染进程](../themebridge/samples/thumbnail.py)。进程通过 `ADW_DEBUG_ACCENT_COLOR` 指定草稿强调色，用 `Adw.StyleManager` 选择明暗模式，在系统 libadwaita 的基础上逐个加载变体的 `accent-widgets.css` 和 `tokens.css`。每个变体渲染后立即移除其样式，避免不同变体互相影响。

主题库和外观页共用 `Adw.ToolbarView` 与 `Adw.HeaderBar` 组成的播放器快照。主题库使用中性背景，外观页的大预览保留壁纸。变体卡片用 `Gtk.Entry`、按钮和选中的 `Gtk.ListBoxRow` 展示圆角、间距和选区。渲染器只映射子控件，顶层窗口始终隐藏。GTK 将控件写入 `Gtk.Snapshot`，再由 GSK 按两倍分辨率输出。整个过程不截取桌面，也不改动 GNOME 设置。

每次更换强调色或明暗模式，管理器优先渲染当前变体，随后补齐其余变体。快速切换会取消旧请求，已生成的小图缓存在窗口专用的临时目录中，关闭窗口时清理。缺少增强样式或渲染失败时显示缺图图标，仍可选择主题。要比较其他框架的实际效果，可在“控件预览”中分别启动[独立示例](../themebridge/preview.py)。

五个阅读清单以 libadwaita 布局为基准。左右和下方留 24 个逻辑像素，上方留 22，分区间距 14，操作按钮间距 10。窗口增高时，多出的空间留在列表和阅读进度之间。清单用圆角底色标识选中行，只在示例中隐藏行分隔线。

每行内容至少高 40 个逻辑像素，另计上下内边距，前两行各保留 1 像素的透明分隔。Adwaita Sans 11 下，标准和染色的三行合计 134，柔和合计 152。Qt 在示例中设置这项内容约束，通用列表继续按自身内容和主题决定行高。五个窗口都沿用桌面字体、动画与高对比度偏好。

[整窗检查](../tools/visual/README.md#阅读清单整窗检查)使用与管理器相同的启动函数，并以没有加载主题的 libadwaita 作为标准参考。标准与染色应有相同的最小内容高度，柔和按控件的实际增量布局。复核时用相同的变体与强调色打开五个窗口，拖到最小高度，再拉高，比较开关、列表、滑块和按钮位置。高度由各框架按内容计算，大字号或不同字体可使窗口自然增高。

## 导入独立主题

[导入器](../themebridge/packages.py)校验[版本 2 主题文件](theme-format.md)后，将原始字段保存在用户配置目录。主题库、命令行和监听服务共用 `Catalog`。只有从内置目录读取的配置能注册内置标识。用户文件不能修改内置主题或注入样式代码。

[共享规则](../themebridge/rules.py)定义标识、色值、必需字段、整数范围和尺寸关系。`metrics` 和 `mix` 从项目基础参数继承，`defaults` 和变体依次按字段覆盖。`palette` 以 `defaults.palette` 为基础，按模式和角色合并。默认色板和合并后的色板各自满足固定强调色成对出现的约束。

### 控件继承和显式覆盖

[只读检查工具](theme-definition.md)调用 `resolve_theme(data, tokens)`，按浅色和深色分别展示普通按钮底色。变体的显式控件值优先，其次是主题默认控件值，最后取合并后的 `palette.<模式>.button`。

注册时传入 `explicit_controls=True`，只把前两层声明的模式交给引擎。若两个模式均未指定，部署配置中省略 `controls`。这一差别让原生模板能保留系统反馈。即使控件值恰好等于共享色板的值，显式输入也会保留。删除覆盖后，引擎重新使用继承结果。

### 模板与资源生成

[GTK 共享资源](../themebridge/gtk_resources.py)按样式表内容命名。内置主题通过包内的相对链接 `shared` 引用 `gtk-shared/`，因此可以整体移动程序目录。图片路径相对于共享样式表。暂存时只复制已登记的入口、它们引用的共享样式和引擎声明的图片，重新建立固定的相对链接。

个人主题保留独立的变体参数，引用当前程序目录中共享样式的绝对文件地址。缓存键包含安装路径、共享资源和生成器版本。更换程序来源或更新引擎后重新应用即可生成新的引用。旧版自包含模板仍可读取。

[能力清单](../themebridge/capabilities.py)定义可用模板和回退。[绘制模板](theme-format.md#绘制风格和引擎能力)先取变体的 `drawingStyle`，再取主题默认值，两者均省略时使用 `standard`。引擎不会按名称或参数组合推断模板。合法但未知的标识回退到 `enhanced`，报告 `unknown-drawing-style`，保留主题参数。内置标准明确使用 `native`。

- **GTK**　内置和个人主题共用[样式生成器](../themebridge/custom_gtk.py)。GTK 3 先移除模板附带的色板，再写入当前变体的规则。GTK 4 生成包含明暗模式的 `tokens.css`，供普通 GTK 4 与 libadwaita 共用。原生模板只对偏离参考值的色板角色添加覆盖。显式按钮底色另行生成样式。普通文字按钮须直接放在不带 `.linked` 的 `box` 或 `grid` 中才会匹配。
- **Qt**　[生成器](../tools/tokens.py)将共享规则写入 [Qt 校验表](../engines/themebridge-qt/common/profile_rules.h)。[Qt 读取器](../engines/themebridge-qt/common/profile.cpp)从 `$XDG_DATA_HOME/themebridge/.themebridge-integration.json` 读取 `selection.profile`，校验版本、标识和全部字段，额外检查重复键和整数的原始写法。整份配置通过后才替换默认参数，加载失败回退到 Adwaita 标准。Widgets 和 Quick 将普通按钮底色与共用的输入框底色分开计算。

缩略图只生成 GTK 4 叠加样式。独立预览在临时目录生成所选组合。应用时仅为所选个人变体生成 18 套资源，内置主题直接链接到当前版本的主题包。固定强调色优先使用主题色板，其他主题跟随 GNOME。高对比度优先于按钮覆盖。

[个人变体缓存](../themebridge/theme_cache.py)按主题配置、配色、生成器及引擎文件识别可复用资源。当前变体仍在集成目录中，换色时先核对文件清单。切走后，最近使用的最多四套变体可移入缓存，切回时在暂存目录逐文件核对。缓存损坏或无法移动时重新生成。集成目录内的手动修改仍会中止更新。原始配置独立保存，恢复桌面集成后仍可预览。

## 增加一项内置变体

在 [Adwaita 主题文件](../builtins/adwaita.tbtheme) 的 `variants` 中加入一个新条目。以下示例将控件高度调整到 38 像素。

```json
{
  "roomy": {
    "name": "宽松",
    "drawingStyle": "relaxed",
    "description": "加大按钮高度，保留原来的圆角。",
    "metrics": {"controlHeight": 38, "barHeight": 50},
    "mix": {"surface": 8, "hover": 7, "selected": 25, "selectedHover": 32, "selectedText": 0}
  }
}
```

新增内置主题时，将符合[版本 2 格式](theme-format.md#编写版本-2-配置)的文件放入 `builtins/<id>.tbtheme`，文件名应与主题标识一致。Adwaita 直接使用变体键，保留默认的 `standard`。其他内置主题使用 `主题标识-变体标识`，个人主题使用 `user-主题标识-变体标识`。标识须全局唯一，内置变体不得占用 `user` 和 `user-` 前缀。

运行 `python3 tools/tokens.py`、`python3 tools/build.py` 和 `python3 tools/build.py --check` 后使用 `./bin/themebridge styles` 查看，或用 `./bin/themebridge preview gtk4 --style roomy` 验证。更新发行版请重新打包并通过包管理器升级。开发版重新构建后即可使用新引擎。已应用的个人主题需要重新应用以生成新资源。

修改内置变体的混色比例不会改变个人主题继承的基础值。改变控件结构、行为或动画需要进一步调整对应引擎。项目暂不导入第三方 GTK、Kvantum 或其他主题包。
