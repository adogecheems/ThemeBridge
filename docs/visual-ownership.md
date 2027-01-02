# 旧引擎的控件归属与缺口

TB-151 以 `664dda3` 的引擎和 `ea09abf` 的综合样例为源码索引，两提交的 `engines/` 相同。旧版实窗结论按各自受测提交保留。下表记录代码能决定什么。七端仍不能证明从尺寸请求到命中完全由一份主题定义控制。

## 按框架和组件查询

每行从样例的应用约束追到引擎，再列出仍由宿主决定的部分。导航项包括横排和上图下文，整项分配框、选区、图标框、文字框、键盘焦点和命中区分别量取。选中后切回鼠标时保留选区，单独检查焦点线是否消失。

- 样例路径相对 `tools/visual/workspace/`。GTK 各看 `gtk3/`、`gtk4/` 的 `preferences.py`、`ui.py`、`controls.py`、`files.py`。libadwaita 使用 GTK 4 的 `app.adw` 分支。
- Widgets 看 `widgets/settings.h`、`controls.h`、`files.h`。Quick 和 Kirigami 共用 `quick/SettingsForm.qml`、`Gallery.qml`、`Files.qml`，外层分别见 `QuickShell.qml` 和 `KShell.qml`。
- GTK 引擎位于 [src](../engines/themebridge-gtk/src/)，下表 SCSS 相对 `sass/widgets/`，CSS 以 `theme-light/gtk4/` 为例。按 [overlay_sheets](../themebridge/custom_gtk.py) 确定实际叠加层。原生绘制按变体和参数选择，非原生绘制使用 `surfaces.css` 和 `profile.css`，不能假定每张表同时生效。
- Qt 引擎分 [Widgets](../engines/themebridge-qt/widgets/)、[Quick](../engines/themebridge-qt/quick/qml/ThemeBridgeQt/) 和 [Kirigami](../engines/themebridge-qt/kirigami/)。Widgets 未覆盖的样式调用沿 `ComplexStyle` 回到 `base.cpp` 的 Fusion。Quick 的 Basic 基类仍提供内容或行为。Kirigami 平台插件只影响实际使用其颜色、单位或扩展模板的组件。

| 框架 | 组件 | 尺寸与布局、应用约束 | 绘制与状态 | 命中与未接管范围 |
|---|---|---|---|---|
| GTK 3 | 导航 | `button` 创建 ToggleButton，Box 定方向，Image 取 BUTTON 尺寸，Label 按字体申请，`_buttons.scss` 约束整项 | checked 表示选区，按钮处理悬停和按下，`pressed.c:focus_event` 协助键鼠切换 | GTK 按钮接收点击。图文间隔、字形基线与焦点四边缺统一计算 |
| GTK 4 | 导航 | ToggleButton 内嵌 Image 和 Label，Box 定排列，GTK 分配自然尺寸 | 按钮 checked 与 focus-visible。侧栏的 row 规则无法直接覆盖该按钮 | 按钮处理手势。容器带 navigation-sidebar 类也不能保证图文间隔或整项焦点 |
| libadwaita | 导航 | 沿用 GTK 4 按钮组合，原生样式参与最小尺寸与内距 | Adwaita 按钮层处理选中、悬停和键盘焦点，叠加规则须逐节点确认 | GTK 按钮命中。没有使用 ActionRow 的整行事件或布局 |
| Qt 5 Widgets | 导航 | `Navigation::viewportSizeHint` 申请列宽，ListMode 和 IconMode 定方向。`style.h:CT_ItemViewItem` 量图文，原生路径用 SE_ItemViewItemDecoration 和 SE_ItemViewItemText 分框 | `paintNavigation` 画选区和整项键盘焦点，图标适配后由 Fusion 画内容 | QListWidget 视口按索引命中。带勾选框或自定背景刷时绕开专用绘制 |
| Qt 6 Widgets | 导航 | 同一 `style.h` 路径，样例检查用 initViewItemOption，Qt 5 用 viewOptions。分组时 `navigationRow` 可按外层视口裁窄 | selected、hover、down 决定行底，焦点单独描边，图标与文字仍交委托样式 | 视图掌管点击和键移。visualRect、焦点线和内容实际墨迹可能不同 |
| Qt 6 Quick | 导航 | `Nav` 指定 display 和填充，`ItemDelegate.qml` 指定图标、间隔、内距，Basic 排文字与图标 | `OptionRow.qml` 按侧栏色识别导航，checked 或 highlighted 选中，hovered、down 混色，visualFocus 画边 | 委托处理点击，样例 choose 转焦。背景 inset 不改变整项命中，识别失败用普通行 |
| Kirigami | 导航 | 共用 Nav，KShell 提供窗口和平台单位，图文仍经 ItemDelegate 和 Basic | `Layers.qml:sidebarBackground` 追踪抽屉背景，OptionRow 画选区和焦点 | 委托命中，抽屉手势归宿主。背景层级或颜色改变可能误识别 |
| GTK 3 | 菜单 | Gtk.Menu 与 MenuItem 排子菜单，`_menus.scss` 调留白 | GTK 绘制文字和箭头，样式提供悬停、禁用反馈 | MenuShell 处理指针与退出，弹出定位和回焦由宿主协调 |
| GTK 4 | 菜单 | MenuButton 打开 Popover，子弹层向右，按钮申请尺寸 | `profile.css` 的 popover.menu modelbutton 只作用于匹配节点，普通按钮走各自规则 | GTK 分派弹层内点击。子菜单定位、关闭和焦点链未统一 |
| libadwaita | 菜单 | 同一 Popover 组合，原生节点内距影响内容宽度 | 原生弹层和按钮状态叠加选定 CSS，不能由 modelbutton 推断全菜单 | GTK 按钮和弹层抓取，需单查嵌套退出后的触发器焦点 |
| Qt 5 Widgets | 菜单 | QMenu，`style.h:CT_MenuItem` 在基础尺寸上增加留白 | CE_MenuItem 处理分隔线、选中和助记符，Fusion 排快捷键与子菜单 | QMenu 决定动作区域。协议下拉另走 QComboBox，退出错误独立查 |
| Qt 6 Widgets | 菜单 | 共用 CT_MenuItem，菜单栏另用 CT_MenuBarItem | CE_MenuItem 按 enabled 和 selected 调色，基础样式仍代画 | QMenu 决定子菜单热区与弹出方位，须复查文字和箭头 |
| Qt 6 Quick | 菜单 | `Menu.qml` 内距 5，`MenuItem.qml` 背景隐式宽 180，Basic 排内容 | highlighted、hovered、down 与高对比度决定背景及边线 | Basic 菜单处理指针和键盘，背景宽度不能证明动作范围 |
| Kirigami | 菜单 | Gallery 使用 Quick 菜单，尺寸同 Menu 与 MenuItem 模板 | 平台色和 Quick 背景参与，非 FormRow | Basic 命中和回焦，外层窗口仍约束弹出位置 |
| GTK 3 | 表单 | Frame 内 Box 分配标题、Entry、ComboBoxText，路径框横向扩展 | `_entries.scss`、`_checks.scss` 处理输入框及勾选状态，错误标签由应用控制 | GTK 处理光标、下拉和按钮。标签列宽、滚动和只读选择未统一 |
| GTK 4 | 表单 | boxed-list 内 Box 排标题和控件，DropDown、Entry、ActionBar 各自测量 | `relaxed.css` 等按变体调整，错误标签与敏感性由应用设置 | GTK 控件分别收输入，列表不选中。路径可用宽度和页脚受容器约束 |
| libadwaita | 表单 | ActionRow 用 add_suffix 放入字段，标题和尾部沿原生模板分配 | 行、输入框和焦点由各自节点绘制，错误标签独立 | 尾部控件单独命中，不能据此认定整行可激活。内部留白未独立控制 |
| Qt 5 Widgets | 表单 | QVBoxLayout 内每行用 QHBoxLayout，路径与浏览按钮共享宽度。`style.h:SE_LineEditContents` 对带框且内容宽大于 36 的输入框左右各缩 6 | QLineEdit 排字、滚动及选区仍在宿主，窄窗 RTL 有裁字反例 | `complex.cpp:hitTestComplexControl` 区分下拉箭头、数值按钮，光标命中由编辑框处理 |
| Qt 6 Widgets | 表单 | 共用 SE_LineEditContents 和布局约束，按钮盒由 `base.cpp:SH_DialogButtonLayout` 指定顺序 | 样式画外框，宿主排文本与选区。同组 RTL 未复现 Qt 5 裁字 | 共用复杂控件命中，按钮盒外距及文本滚动仍受布局和编辑框约束 |
| Qt 6 Quick | 表单 | `TextField.qml` 左右内距 10，`ComboBox.qml` 指示器按 mirrored 定位，样例指定 Tab 顺序 | FieldSurface 用 activeFocus 或 PointHandler.active 显示焦点，Basic 管文本 | PointHandler 只跟踪，编辑及弹出由控件处理。父布局可缩窄内容 |
| Kirigami | 表单 | SettingsForm 仍用 Quick 字段。真实 Addons 表单另经 `FormRow.qml:adjustPrefix` 调默认图标和内距 | FormRow 处理悬停、按住和 visualFocus，FormSurface 处理边线与阴影 | 行和尾部控件各管命中，跳过自定 leading、trailing。AbstractCard 不能证明 Addons 路径 |
| GTK 3 | 文件选择器 | FileChooserDialog，`pressed.c:file_padding` 调名称单元格，file_sidebar 仅收窄默认分栏 | `_file-chooser.scss` 处理侧栏选中等状态，首行仍由渲染器绘制 | GTK 树和按钮命中。用户拖动宽度、自定内距保留，高对比度下有差异 |
| GTK 4 | 文件选择器 | FileChooserDialog，`tinted.css` 约束 placessidebar 行、revealer 内距及图标左右间隔 | 侧栏选区和 `surfaces.css` 操作栏背景取决于变体与节点 | GTK 管理首行和取消按钮命中，底距与分栏分配依赖模板 |
| libadwaita | 文件选择器 | 仍创建 GTK FileChooserDialog，原生模板约束列表和页脚 | GTK 节点叠加 Adwaita 样式，需单测失活与选区 | GTK 命中。未覆盖外部门户窗口 |
| Qt 5 Widgets | 文件选择器 | QFileDialog 禁用原生对话框，`chooserParts` 读取真实视图和按钮盒 | 视图经 CE_ItemViewItem，普通委托有 Fusion 代画 | 视图与按钮分开命中，首行裁切、侧栏宽度和取消外距需复验 |
| Qt 6 Widgets | 文件选择器 | 同用 QFileDialog 和 DontUseNativeDialog，子布局由该版 Qt 创建 | 样式调色和按钮尺寸，名称仍由委托排字 | 视图按索引命中。按钮顺序不保证四边距离，外部门户未测 |
| Qt 6 Quick | 文件选择器 | `Files.qml` 选择 Dialogs.FileDialog 和 DontUseNativeDialog，内部布局由 Qt Dialogs 提供 | 匹配样式的子控件才走 Quick 模板，无法从 Dialog.qml 推断整窗 | Dialogs 负责选文件与取消，内部侧栏、首行和页脚需分别核实 |
| Kirigami | 文件选择器 | 同一 Dialogs.FileDialog，KShell 提供父窗口 | 平台色不保证对话框内部委托采用 OptionRow | Qt Dialogs 命中，尚无 Kirigami 原生门户及关闭后全路径回焦证据 |

### 导航项的易错边界

- GTK 两种排列在样例中分属侧栏和 linked 容器，`preferences.py` 还会调用 grab_focus。GTK 3 的 `focus_event` 从最近一次按键起计 3000 毫秒，鼠标点按钮后只补剩余时间。不能把焦点线延迟消失判作选区改变。
- Widgets 在原生路径上查询 SE_ItemViewItemFocusRect 得到 item.rect，实际焦点却沿 navigationRow 描边。图标在上时间隔受剩余高度与 mediumSpacing 限制。横排裁窄时内距与间隔都可能改用 smallSpacing，文字框还要补偿标准委托额外内缩。须分别记录委托请求、返回的子区域和实际图像。
- Quick 与 Kirigami 的 Nav 通过 display 切换排列。样例点击传 MouseFocusReason，方向键传 TabFocusReason，均会更新当前分区。看到键盘焦点线无法证明真实 Tab 顺序，须另用 Tab 输入核对。

## 兼容性与停用边界

本机开发文件和可加载库逐项核过版本。GTK 3 为 3.24.52，GTK 4 为 4.24.2，libadwaita 为 1.10.0，Qt 5 Widgets 为 5.15.19，Qt 6 Widgets 和 Quick 为 6.12.1。开发版本取 pkg-config，运行库分别读 gtk、adw 的版本函数和 Qt Core 的 qVersion。Kirigami Platform 头文件和动态库版本均为 6.33.0，Addons 为安装包 1.16.2-1 的 QML 模板。这里记录当前可复核的一组版本。旧图未逐窗保存完整编译和运行版本组合，最低版本、其他分支与更换模板后的行为待验。

| 适用版本与组件 | 公开接口缺口或结构依赖 | 现有检查、停用范围与风险 |
|---|---|---|
| GTK 3 文件名 | FileChooser 未公开内部名称列。`file_padding` 取模板子项 list_name_renderer、list_name_column | 先查类型和双向内距，仅在主题标记存在且默认值为 2 时改 0，撤回时检查受管值。子项不符跳过此列 |
| GTK 3 侧栏 | `file_sidebar` 取 browse_widgets_hpaned 的第一个子项，依赖 sidebar-width 默认值及 unmap 保存时序 | 核对 Paned、PlacesSidebar、架构键、位置及自然宽。失配跳过收窄。`file_unmap` 在类处理器入口仅恢复仍等于接管值的位置，调用原处理链。时序变化须单独停用宽度修改 |
| GTK 4 与 libadwaita 侧栏、菜单、页脚 | CSS 依赖 row、revealer、modelbutton 和 filechooser 下 actionbar 的节点层级，无法用颜色规则决定容器测量 | 选择器失配时该条不生效，宿主布局继续工作。缺逐节点失配告警。要查实际节点、有效内距和焦点，不以 CSS 成功载入代替 |
| Qt 5 和 Qt 6 Widgets 导航与菜单 | `extensions.cpp:navigation`、`base.cpp:polishSurface` 依赖视图类型、分栏和属性。公开样式不能强制自绘委托调用 CE_ItemViewItem | 分类失败沿普通视图绘制。自绘可能完全跳过样式，菜单仍借用 Fusion。此处依赖公开接口和结构判断，未发现需要调用私有二进制符号 |
| Qt 6 Quick 侧栏和分栏 | `Layers.qml:secondary` 假设 SplitView 插入一级 contentItem，sidebarBackground 依赖首个有效背景色。主题无法从任意 Item 获知用途 | 类型和颜色未匹配时失去对应侧栏识别。改层级、插入同色容器分别检查漏判和误判。Basic 内部排版升级也要复核 |
| Kirigami 抽屉与表单页 | `platform.cpp` 在对象与父级查 QQuickDrawer、edgeChanged，按 FormCardPage.qml 路径识别页。6.19 起编译 setConstructing 分支 | 不匹配则缺少专用调色，平台通用色保留。信号签名变化、路径变化均需单测，6.19 前后未交叉构建 |
| Kirigami Addons 行与卡片 | `attach` 核对 shadow、corners、formcard 路径和 Delegate.qml 的 _colorOpacity、_topRadius、_bottomRadius，或 FormCard.qml 的 _shadowSize、rounded | 未匹配跳过对应挂接。FormRow 还依赖 original.control 与前缀布局，FormSurface 依赖祖父对象的 _background、_borderWidth。未完整预检这些次级属性，创建失败仅打印 QML 错误。保留原始模板并逐项复验 |

上述路径尚无统一的未知版本拦截与诊断。首次接入、接口或版本变化时，对受影响路径按[内部接口兼容性](visual-roadmap.md#框架内部接口兼容性)逐项模拟未知版本、符号缺失、模板变形，确认受影响路径在调用前停用，报告版本、组件及原因。复核其他控件可操作、恢复后原值不丢失、换回匹配版本能重新接管。另测开销。安全回退仍记为视觉缺口。

## 实窗反例与重测入口

1. 主工作树 `build/TB-145/verification.md` 中 32 组实窗保留 GTK 3 高对比度下侧栏与底距相对 GTK 4 的差异。先核对主题标记、系统高对比度、侧栏自然宽与拖动值，再量首行和按钮组。qBittorrent 首项左上 30、按钮右侧及底部 24 逻辑像素仅代表该场景。KDE Connect 未验证其他 Addons 版本或配对硬件。
2. TB-148 工作树 `build/TB-148/verification-v3.md` 的 `7309a18` 覆盖 14 组、84 页、1022 案、11364 帧。常规量测有 1038 项差异、14 项动画时焦点四边无法静态测量。独立状态复核有一次 Qt 5 协议菜单退出错误。Quick 传统布局设备点击首轮同图，重采命中后才看见选中叠加悬停。两轮分列。此后 Widgets 分组导航裁窄逻辑有变，旧图不能证明已修正。
3. 同工作树 `build/TB-148/candidate/rtl.md` 的 `ea09abf` 双倍大字号 RTL 28 案中，Qt 5 传统布局路径框从 124 扩至 704 逻辑像素后 Downloads 首字母恢复。阈值 135 时墨迹相差 8 个物理像素，Qt 6 对照未见该差异。先并列保存控件框、SE_LineEditContents、文本边距、光标位置、水平滚动与可见墨迹，再分别变更宽度和方向。现有记录无法把裁字归因于某一次内缩。另有 12 案导航图文框相接，须区分布局框与字面留白。
4. TB-199 工作树 `build/TB-199/joint-check/formal/review.md` 对旧版文件选择器复算 176 组、1408 帧，24 组同条件对照都有几何差异。Qt 5 和 Qt 6 各 24 组的 firstRow、text 框部分裁剪，尚不能据此断言字形缺失。

按[测试选择与停止条件](../AGENTS.md#测试选择与停止条件)复用原始记录，只补受影响的场景。完整验收沿用[双布局样例的状态清单](../AGENTS.md#双布局样例设计)。固定加载版本、变体、字体、倍率、方向和应用约束。逐状态记录目标对象、真实命中点、变更前后值和同一时刻画面。分别点击图标、文字、行内空白、边缘内外和子操作。未执行、不可见、无反馈、判据不足和视觉差异分列。按[导航间隔对照](visual-roadmap.md#首个可验收的界面)仅改主题间隔后再单改宿主间距，独立复核焦点四边和命中。

## 离线核验

在仓库根目录执行。第一条查询可替换框架或组件。后续检查覆盖全部 28 个组合和关键源码入口，需本地留有样例提交，不启动桌面。

```sh
grep '^| Qt 5 Widgets | 表单 |' docs/visual-ownership.md
git diff --exit-code 664dda3 ea09abf -- engines
python3 -B - <<'PY'
from collections import Counter
from itertools import product
from pathlib import Path
from subprocess import check_output

frameworks = ('GTK 3', 'GTK 4', 'libadwaita', 'Qt 5 Widgets', 'Qt 6 Widgets', 'Qt 6 Quick', 'Kirigami')
components = ('导航', '菜单', '表单', '文件选择器')
rows = [[cell.strip() for cell in line.split('|')[1:-1]]
        for line in Path('docs/visual-ownership.md').read_text().splitlines()
        if line.startswith('| ') and line.split('|')[1].strip() in frameworks]
assert all(len(row) == 5 and all(row) for row in rows)
assert Counter(tuple(row[:2]) for row in rows) == Counter(product(frameworks, components))
for path, marker in (
    ('gtk/src/pressed.c', 'browse_widgets_hpaned'),
    ('gtk/src/theme-light/gtk4/tinted.css', 'placessidebar'),
    ('qt/widgets/style.h', 'paintNavigation'),
    ('qt/widgets/complex.cpp', 'hitTestComplexControl'),
    ('qt/quick/qml/ThemeBridgeQt/OptionRow.qml', 'visualFocus'),
    ('qt/kirigami/platform.cpp', '_colorOpacity'),
):
    assert marker in Path('engines/themebridge-' + path).read_text(), path
for path, marker in (('gtk3/ui.py', 'Gtk.ToggleButton'), ('gtk4/preferences.py', 'ActionRow'),
                     ('widgets/settings.h', 'QListWidget'), ('quick/SettingsForm.qml', 'TextUnderIcon'),
                     ('quick/KShell.qml', 'themeBridgeUnits')):
    source = check_output(['git', 'show', 'ea09abf:tools/visual/workspace/' + path], text=True)
    assert marker in source, path
print('已核对', len(rows), '个组合及 11 个源码入口')
PY
```
