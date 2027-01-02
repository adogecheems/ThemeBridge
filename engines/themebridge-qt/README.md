# ThemeBridge Qt

一套面向 GNOME 的 Qt 主题。Qt 5 和 Qt 6 的传统控件使用 Qt Widgets 样式插件，Qt 6 的 Qt Quick Controls 使用 QML 样式。两者共用 `common/theme.cpp` 的颜色、间距相关尺寸和动画设置。原有的 GTK 与 Kvantum 主题可以继续保留。

本页介绍引擎的独立构建与安装，命令均在 `engines/themebridge-qt/` 下执行。需要同时管理 GTK 和 Qt 时，使用[主题桥管理器](../../README.md)即可，无需再运行这里的安装脚本。

## 快速开始

在 Linux 上安装 Qt 5.15、Qt 6.10 以上版本的开发文件、Qt Quick Controls、Qt SVG、GLib/GIO、GNOME 的 GSettings 架构、C++17 编译器、pkg-config、make 和 Python 3。构建脚本使用 `qmake6` 与 `qmake-qt5`。本机验证版本为 Qt 5.15.19 和 Qt 6.12.1。若能通过 pkg-config 找到 Pango 开发文件，构建时还会启用 GNOME 界面字体适配。

```bash
./build.sh
./run.sh
```

不带参数的 `run.sh` 用 `qml6` 打开中文预览。可以切换文件夹、展开菜单、修改选项、模拟同步。预览只在内存中运行，不会读写列出的文件。给脚本传入程序名可以单独启动应用，例如 `./run.sh kdeconnect-app`。这些命令不修改桌面配置。

启动脚本设置 `QT_STYLE_OVERRIDE=ThemeBridgeQt` 和 `QT_QUICK_CONTROLS_STYLE=ThemeBridgeQt`，将 `build/qt6`、`build/qt5` 加入插件搜索路径，将 `build/qml` 加入 QML 搜索路径。

`run.sh` 和独立安装共用[高分屏设置](hidpi.conf)。Qt 5 默认按屏幕 DPI 缩放，保留已有的缩放开关、倍率和舍入策略。通过脚本启动时立即生效，安装或移除后请重新登录以更新缩放设置。

| 目标 | 构建产物 |
| --- | --- |
| Qt 5 Widgets | `build/qt5/styles/libthemebridgeqt5.so` |
| Qt 6 Widgets | `build/qt6/styles/libthemebridgeqt6.so` |
| Qt 6 Quick Controls | `build/qml/ThemeBridgeQt/` |
| 可选的 Kirigami 平台插件 | `build/qt6/kf6/kirigami/platform/ThemeBridgeQt.so` |
| QML 模块 `ThemeBridgeQt.Theme` | `build/qml/ThemeBridgeQt/Theme/libthemebridgeqttheme.so` |

默认检测 KF6 Kirigami Platform 开发文件。用 `./build.sh on` 要求构建平台插件，或用 `./build.sh off` 跳过。该插件使用现有 Qt 6 搜索路径，读取与 Widgets 和 Quick 相同的主题。Kirigami 的 View 对应卡片底色，Header 对应栏位底色，应用指定的颜色优先。Kirigami Addons 自行决定窄窗卡片是否保留圆角，以及行悬停、焦点与按下时的叠加比例。

## 全局应用到当前用户

```bash
./install.py
```

安装程序将插件和 QML 放在 `~/.local/share/ThemeBridgeQt`，在 `~/.config/environment.d/98-themebridgeqt.conf` 中配置搜索路径与样式名称，遵守 XDG 自定义目录。已有的插件目录会保留。安装时会更新用户 systemd 和 D-Bus 激活环境的四个 Qt 变量，不会重启应用。将来更新源码后重新构建、安装即可。

已运行的应用需完全退出再启动。已有的终端、桌面启动器及常驻后台进程可能继承旧环境，必要时注销后再登录。登录脚本若自行设置 `QT_STYLE_OVERRIDE=kvantum`，其中启动的传统 Qt 程序仍可能使用旧样式。可直接用 `./run.sh 程序名` 为单个进程指定主题。

```bash
./install.py --remove
```

以上命令移除本项目安装的文件，并尽量恢复安装前的用户会话变量。安装器会检查文件是否被手动修改。再次打开应用后即可看到原主题。只想操作文件时，可给安装或卸载命令加上 `--offline`，这不会更改当前用户会话。

## 设计与覆盖

- 引擎读取 `$XDG_DATA_HOME/themebridge/.themebridge-integration.json` 中的 `selection`，监听文件及其父目录以处理原子替换。内置和个人变体均使用已应用的绘制参数快照，固定强调色优先于系统强调色。高对比度开启时使用系统无障碍配色。Qt 变体选择与 GTK 主题名和目录无关。
- `controls.button.background` 可以按 `light` 或 `dark` 覆盖可用的普通文字按钮底色。Widgets 和 Quick 从该底色计算悬停和按下颜色。省略的模式沿用共享色板，主按钮、禁用按钮、切换按钮、工具按钮、纯图标按钮和输入框保留各自的绘制。Quick 中 `ThemeBridge.pushButton` 表示普通按钮底色，`ThemeBridge.button` 仍表示共享色板中的按钮色。
- [渐变、按钮外阴影和输入框内阴影](../../docs/theme-format.md#普通文字按钮渐变外阴影与输入框内阴影)沿用同一份选择快照。两代 Widgets、Quick 和 Kirigami 共用 `common/lighting.h`。Widgets 通过图形效果扩展投影范围，应用已有的图形效果优先。Quick 只在当前明暗模式有可见效果时载入绘制项。控件命中范围仍由原控件决定。
- 提供 GNOME 的蓝、青、绿、黄、橙、红、粉、紫、灰蓝九种强调色，响应 `accent-color`、`color-scheme`、`enable-animations`、`icon-theme` 与高对比度设置。默认跟随当前桌面，缺少对应设置时使用浅色与蓝色。
- 在 GNOME 使用 `QT_QPA_PLATFORMTHEME=generic` 时，如果应用仍使用 Qt 默认的 Sans Serif 或 DejaVu LGC Sans，启动时会读取用户在 GNOME 中明确设置的常规界面字体和字号。已有的应用字体、控件自己的字体以及其他桌面插件的选择都保留。修改桌面字体后需重启应用。
- 默认使用标准。常规按钮高度 34 像素、圆角 9 像素，卡片圆角 12 像素，开关 46 × 26 像素。工具栏的默认图标为 16 像素，按钮间隔为 6 像素，普通文本按钮左右各留 17 像素。无文字进度条的轨道为 8 像素。三个新模板在普通模式下直接使用系统强调色或主题明确指定的强调色绘制主按钮。悬停时混入 10% 白色，按下时混入 20% 近黑色。白字对比度随颜色变化，例如青色常态为 3.76∶1，黄色悬停为 2.67∶1。高对比度下三个状态均至少为 7∶1。旧模板仍按 4.5∶1 校正普通模式下的主按钮。滑块和开关使用直径 20 像素的圆钮和向下偏移 2 像素的投影。Widgets 和 Quick 共用同一条径向渐变曲线，Quick 按缩放比例缓存投影。高对比度下保留轮廓，禁用或开启高对比度时取消阴影。
- Widgets 将未特别绘制的部分交给 Fusion。按钮、输入框、组合框、数字框、进度条、列表、菜单、表头、工具栏、滑块、滚动条及标签页都使用统一规则。普通复选框保留原语义。开发者可在显示控件之前用 `box->setProperty("themeBridgeSwitch", true)` 将双态 QCheckBox 绘制为开关，用 `list->setProperty("themeBridgeSidebar", true)` 设置 QListView 的侧栏背景。示例见 `tests/Preview.cpp`。
- Qt Quick 覆盖 50 种公开控件，其余通过 Basic 补齐。使用 `import QtQuick.Controls` 即可按环境变量选取样式。自定义界面可通过 `import ThemeBridgeQt.Theme` 访问 `ThemeBridge.accent`、`ThemeBridge.ink`、`ThemeBridge.primary` 和 `ThemeBridge.duration` 等属性。
- 窗口装饰、应用自行绘制的区域、明确指定其他样式的应用、部分 Kirigami 组件及隔离运行的应用可能保留原有外观。Qt 5 的支持范围为 Widgets。

## 查询主题加载结果

Widgets 应用可读取 `QApplication::style()` 的动态属性。Qt Quick 应用通过 `import ThemeBridgeQt.Theme` 访问对应属性。

| Widgets 属性 | QML 属性 | 内容 |
| --- | --- | --- |
| `themeBridgeApiVersion` | `ThemeBridge.apiVersion` | 引擎 API 版本 |
| `themeBridgeRequestedDrawingStyle` | `ThemeBridge.requestedDrawingStyle` | 配置请求的绘制模板，缺省时为空 |
| `themeBridgeDrawingStyle` | `ThemeBridge.drawingStyle` | 实际选用的绘制模板 |
| `themeBridgeDrawingFallbackReason` | `ThemeBridge.drawingFallbackReason` | 未知模板返回 `unknown-drawing-style`，使用 `enhanced` 模板并保留原变体参数 |
| `themeBridgeRequestedTheme` | `ThemeBridge.requestedTheme` | 已应用记录中请求的变体标识 `selection.style` |
| `themeBridgeStyleId` | `ThemeBridge.styleId` | 引擎选用的变体标识 |
| `themeBridgeFallbackReason` | `ThemeBridge.fallbackReason` | 正常加载时为空，否则说明回退或覆盖的原因 |
| `themeBridgeValidationField` | `ThemeBridge.validationField` | 校验失败的选择或绘制参数字段路径，如 `metrics.radius` 或 `palette.dark.ink`。正常加载或无法定位具体字段时为空 |

`not-applied` 表示尚未应用主题，`missing` 表示选择或绘制参数缺失，`unreadable` 表示无法读取或文件为符号链接，`invalid` 表示内容无效，`mismatch` 表示标识不匹配，`unsupported-version` 表示不支持该版本。以上情况均回退到标准变体（`standard`）。集成记录版本为 1，其中的 `selection.profile` 必须带整数版本号 `"version": 2`。旧版配置和缺少版本号的配置均报告 `unsupported-version`，错误字段为 `version`。

`high-contrast` 表示系统高对比度优先，跳过导入配置。内置与导入主题统一使用标准尺寸，栏位去除额外染色，焦点和选区使用高对比度颜色。修复配置后，重新运行诊断或重新打开应用检查结果。

## 通用控件扩展

扩展随 ThemeBridge Qt 样式一起加载。对已使用该主题的程序，无需修改启动器或安装单独皮肤。控件识别逻辑在 `widgets/extensions.cpp`，只依据 Qt 控件类型、属性、布局和模型关系，应用程序名、控件名称和翻译文本不参与判断。

- 导航列表根据水平分隔面板、停靠面板或相邻的页面栈识别。展开按钮与无边框列表组成的多组导航可以共用外层滚动条。已有的列表多选、行数据和快捷键由应用处理。
- Widgets 的水平 QSplitter 支持单列导航和带工具栏的纵向导航面板。Quick 的水平 SplitView 可用 Pane 放导航，Page 放正文。主次侧栏分别从原始底色染色一次，内嵌工具栏、菜单栏、底栏和标签栏透出所属分区，分隔线沿侧栏边缘连续绘制。窗口独立工具栏仍保留栏位底色，正文视图保持中性。
- 同一分栏可以并列两个导航区，也可以把子分栏嵌在导航侧或正文侧。Quick 的 Pane 可用 `themeBridgeSecondary` 显式指定次侧栏，ToolBar、MenuBar 和 TabBar 可用 `themeBridgeFlat` 指定是否沿用容器底色。指定自己的 `background` 时仍由应用绘制。
- 列表、树、多行输入框和普通无网格表格使用圆角边框。整行选择时，从可见行的两头绘制圆角，列之间连续。带网格的表格保留原边距，避免影响紧凑编辑器。
- 使用旧式 `QItemDelegate` 的单选树和表格会沿用应用的委托绘制逻辑，尽量统一选中项配色。自行绘制的选区可能保留直角。文本编辑器与表格尊重控件显式设置的调色板。
- 多文档区域的画布和内部标题栏分别使用工作区与标题栏配色，保留应用自定义画布与原有按钮热区。标签页会检查标签栏是否可见、是否已有卡片边框。
- Qt Quick 表格和树形视图把鼠标选中与键盘焦点分开绘制。默认编辑框支持 Enter 提交和 Esc 取消，保留自定义的编辑代理。输入框焦点边使用 `ThemeBridge.fieldFocus`，其余键盘焦点使用 `ThemeBridge.focus`。
- 多个按钮与同级页面栈一一对应、编号从零连续时，按钮高亮跟随当前页面。扩展不改动按钮组和页面栈的操作逻辑。
- 工具栏、菜单、导航和标签页的小型单色图标按状态适配。普通文件列表只处理带 `-symbolic` 后缀的主题图标。多色图、缩略图和自定义图标内容保留。菜单在静止时简化常见的助记键后缀，快捷键仍然可用。
- 标准进度条由样式直接绘制。对于两侧有标签、替换隐藏占位标签的固定高度只读横条，扩展保留原始绘图和完整鼠标区域，只调整轨道与外缘。其他自绘控件可能保留应用自己的风格。
- 标准（绘制模板 `native`）采用中性栏位。柔和（`relaxed`）的内容区按钮与输入框最小高度 40 像素、圆角 12 像素，卡片圆角 14 像素。普通单行卡片列表从 26 像素增加到 32 像素。标题栏、专业工具栏、连体按钮和表格保持紧凑。大字号可以撑高控件。染色（`tinted`）保持标准尺寸。
- 柔和与染色的窗口和浏览区各自从原色混入 2% 和 6% 的强调色。独立栏位分别混入 4% 和 14%，侧栏混入 5% 和 18%，浅色卡片混入 1% 和 4%，深色卡片混入 1% 和 5%。内嵌栏位透出所属区域的底色。编辑器、文档和自绘画布不使用浏览区底色。
- 导航、列表、标签和切换按钮在柔和下悬停叠加 7% 中性前景，染色下悬停叠加 12% 强调色。未选中时按下分别叠加 12% 和 21% 强调色，选中为 17% 和 30%，选中后悬停为 24% 和 38%，选中后按下为 31% 和 46%。活动标签静止时在所在区域叠加浅色 8% 和 28% 或深色 7% 和 27%。高对比度下使用无障碍色板。
- Widgets 为普通列表、树和表格单独设置视口底色，保留控件自定义色板。启动时同步平台为按钮和表头提供的默认色，避免桌面和应用明暗不一致时出现深底黑字。Quick 的 ScrollView 包含列表、网格、树或表格时使用 `ThemeBridge.browse`。文档和卡片使用 `ThemeBridge.view` 和 `ThemeBridge.card`。个人主题单独修改的 `palette.window`、`palette.view` 和 `palette.base` 分别保留窗口、浏览和卡片指定的底色。单独指定的 `button` 和 `controls.button.background` 配色仍优先生效。
- Widgets 和 Qt Quick 按公开绘制模板选择规则。变体标识 `enhanced` 对应染色，仍使用原来的 GTK 目录名。个人主题使用旧绘制模板 `standard`、`soft` 和 `enhanced` 时继续沿用旧规则。
- Qt Quick 的表头、表格和树形委托通过标准 Qt Quick Controls 样式生效。应用提供的自定义委托、编辑器和绘制代码仍由应用负责。

在自行开发的 Widgets 程序里，如需指定控件角色，可在显示之前用 `setProperty` 设置下列布尔属性。普通应用无需填任何属性。

| 属性 | 作用 |
| --- | --- |
| `themeBridgeSidebar` | 为单列导航视图启用或禁用侧栏配色和行间距 |
| `themeBridgeFlat` | 为工具栏、菜单栏、状态栏和标签栏显式指定平坦或独立绘制。未指定时根据分栏和父控件判断 |
| `themeBridgeCard` | 为带标准边框的滚动视图启用或禁用卡片外框。显式启用时，普通单列列表还会采用卡片底色和行间距 |
| `themeBridgeSymbolic` | 在对应控件上启用或禁用小型单色图标的配色适配 |
| `themeBridgeProgressTrack` | 为无文字的被动横条启用或禁用轨道与外缘处理 |
| `themeBridgeSearch` | 将带边框的 QLineEdit 绘制为搜索框。Quick 的 SearchField 自动使用同一模板，普通输入框保持原样 |
| `themeBridgeSwitch` | 将双态复选框显示为开关 |

## 验证

```bash
./tests/test-live.sh
CHECK_EXTENSIONS=1 QT_SCALE_FACTOR=2 ./tests/test-widgets.sh
./tests/test-live.sh "$HOME/.local/share/ThemeBridgeQt"
/usr/lib/qt6/bin/qmllint -I build/qml quick/Preview.qml quick/qml/ThemeBridgeQt/*.qml
```

实时测试使用临时 HOME、临时 XDG 目录和 GSettings 的 keyfile 后端，无需修改桌面的真实偏好。测试在窗口保持打开时检查 3 个内置变体的 54 种配色组合、动画开关、高对比度、主按钮原色、栏位、列表、切换按钮和标签反馈、选区文字对比度与实际渲染的进度条像素。`test-widgets.sh` 需要 Qt Test 和 Adwaita 图标主题，使用普通 Qt 5/6 控件构建文件列表，检查图标对比度、菜单助记键、快捷键、排序、选中状态、导航、网格和标签切换。开启扩展检查后，还会测试长文本行内编辑、双向布局的勾选热区、多文档窗口的最大化与关闭。脚本默认将截图保存到 `build/screenshots`。静态检查命令中的工具路径适用于本机 Arch Linux。

ThemeBridge Qt 源于本仓库原有的 QtAdwaita 引擎。项目采用 GPL-3.0-or-later，详见 [LICENSE](LICENSE)。
