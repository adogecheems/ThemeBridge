# 在七个框架的真实设置页检查导航

迭代 10 在隔离进程中接入设置导航、配套表单和页脚。可以检查同一份主题声明在真实控件上的执行结果，日常预览与桌面导入仍保留原有边界。这里的“标准”和“宽间隔”指[测试主题](../tests/fixtures/settings.tbtheme)的两个导航变体。两个变体的控件最小高度都是 40，表单单行高度都是 60。测试窗口其余部分继续使用 Adwaita 柔和。

## 快速复现

先按[构建说明](../tools/BUILD.md)准备完整引擎和 Kirigami 扩展，再构建综合样例。实窗回放需要 Xvfb、xauth、xvfb-run、XTest、xrandr 和独立会话总线。每次使用一个新目录。

```sh
python3 tools/build.py --kirigami on
python3 tools/build.py --check --kirigami on
tools/visual/workspace/widgets/build
tools/visual/workspace/quick/build
python3 -m tools.visual.workspace.replay --framework qt6 --layout classic \
    --scenario settings --navigation-theme tests/fixtures/settings.tbtheme \
    --navigation-variant wide --output build/settings-one
python3 -m tools.visual.workspace.replay --audit build/settings-one
```

这段回放从首选项开始，按 Tab 到达横排、纵排导航，单击网络项，修改通知并应用，逐帧检查焦点、草稿、目标窗口和插件。单案回放成功只说明操作和记录完整。颜色与位置需另查。

## 复验固定的双布局样例

主线与正在联合验收的 TB-148 样例具有不同的表单结构。跨框架对照固定使用 `ea09abf` 的样例，保留当前引擎与回放工具。可在包含本轮引擎的提交上导出隔离副本。目录中不应已有同名输出。仅在该副本中构建，原工作树及原有证据保持不变。

```bash
set -euo pipefail
mkdir -p build
out=$(mktemp -d "$PWD/build/settings-XXXXXXXX")
git archive HEAD | tar -xf - -C "$out"
git archive ea09abf tools/visual/workspace/{gtk3,gtk4,quick,widgets,spec,benchmark,chooser.py,filemodel.py,scroll.py} | tar -xf - -C "$out"
cd "$out"
python3 tools/build.py --kirigami on
python3 tools/build.py --check --kirigami on
tools/visual/workspace/widgets/build
tools/visual/workspace/quick/build
```

## 七端对照

```sh
python3 -m tools.visual.navigation_check build/settings-light
python3 -m tools.visual.navigation_check build/settings-dark --dark --scale 2
python3 -m tools.visual.navigation_check build/settings-rtl --scale 2 --rtl --large-text
python3 -m tools.visual.navigation_check build/settings-contrast --high-contrast
python3 -m tools.visual.navigation_check build/settings-pixels --scale 2 --pixel-probe
python3 -m tools.visual.navigation_check build/settings-trace --scale 2 --trace
python3 -m tools.visual.navigation_check build/settings-light --audit
```

每组预先生成七端、两种布局和两种间隔共 28 案。每案单独启动，不改现有用户的设置。复核沿用原始计划和本轮全部画面。发现缺项、不同构建、真实偏差或缺少跨框架读数时命令返回非零，详见各组的 `measurements.json`。

- `failures` 记录无法采集或验证的案例，保留原始错误和操作日志。
- `cases` 保存焦点内外逐像素取色、鼠标点击、图标、文字、行距、基线、两行中心距和操作按钮。横排和纵排各用真实指针探测四边的最内点与相邻外点，每案检查 16 次悬停变化。选中并悬停时，四边应恢复为填充色。本样例的文字和符号图标均应出现声明的前景色。另量取各自区域中相对填充色达到一半通道色差的墨迹范围，用于复核字形位置，不能替代基线。单行区域按实际分配核查，大字号引起的最小请求变化单独复核。
- `--pixel-probe` 会在每次指针移入和移出后固定等待 120 毫秒，保留导航项原始像素、两侧内距的取色与同期快照。复核按坐标和哈希重读原图。控件上报与可见反馈单独记录，任一不符都计入差异。静态取色比目标时点迟一帧以上也计入差异。此模式用于静态设置页，不能测量动画或响应时间。
- `--trace` 在同一落点分别记录第 24、64、120 和 240 毫秒的原图、状态序号和实际采集时间。只用第 120 毫秒判断，末帧不能替换迟到或错误的反馈。导航检查使用隔离会话专用的运行目录在进程间交换快照，减少同步写盘对界面线程的干扰。退出后将最后一份快照保存在原始记录旁。
- `surfaces` 除卡片、页脚、输入框和按钮外，还分别检查选中复选框、单选环和滑轨。先核对选区与滑块初值，再在每个控件的纯色区读两个点。普通选中填充跟随主题或系统强调色，主按钮按文字对比度单独求值。高对比度时读取表单的黑白配色。滑块初值为 60% 时，在从起点量起的四分之一和四分之三处逐行检查滑轨。已选段使用选中填充色，未选段使用表单边框色，两段都应占 4 个逻辑像素，上下紧邻的像素应是卡片底色。右起布局按相同方向反转取样。
- `heading` 在现代布局顶栏中部量取标题墨迹与前景色。仅从截图判断时，墨迹中心与窗口中线的距离最多为一个逻辑像素。两侧的窗口按钮仍须在整窗中核对。传统布局在独立对话框中显示设置页，系统标题栏不属于客户区。
- `formText` 从实测控件框定位分组标题、非编辑下拉值及浏览、取消、应用三处文字，避开描边与箭头。除墨迹范围和前景像素数外，`coverage` 按每个像素与背景的最大通道色差估算覆盖面积，单位为平方逻辑像素。这样能发现边界相同但笔画重复加粗的情况。文字缺失或只改导航间距却影响这些读数时，检查失败。跨框架的读数还要结合实际字体、字重、缩放和原图复核。
- `form.margins` 单列两个底部按钮的上下外距。另在数值框内侧分隔带与相邻像素取色。分隔带算入步进区，右起布局按输入方向核对。
- 高对比度下检查滑块中心和边缘。按实测外框逐层读取路径框、下拉框、数值框、浏览与取消按钮的四边及紧邻的内外像素，单列到 `surfaces`。宿主边框残留或额外加粗一层都会使检查失败。
- `checkMark` 从通知行定位复选框，按中心线、线宽和圆头计算每个像素与勾号轮廓的距离。记录笔画覆盖面积和整像素缺笔、越界的位置。轮廓穿过的边缘像素保留给原图复核。右起布局只移动指示器，勾号方向保持不变。
- `pairs` 检查只把水平间隔从 8 改为 12 的影响。固定宽度内应只移动文字。按内容申请自然宽度时，父容器也可能重新分配空间，保留坐标以便核对。
- `crossFramework` 分别列出同布局内的整窗坐标、相对位置、尺寸和缺失基线。`baselines` 另列逻辑读数与取整后的物理像素。标题栏、应用结构、字体排版差异仍需逐项解释。某端没有基线读数时不能用行高代替。表单按下拉、数字、应用、取消四个定位点和包含复选、单选、滑块、路径、浏览、分组与页脚的全部 12 个区域分别统计。`crossDifferences` 的导航、定位点和完整表单三项都会列出有差异的组数。

## 运行边界

单行表单以主题的控件高度为下限。先把正文点数乘逻辑 DPI 再除以 72，得到逻辑像素字号。取字号的 1.5 倍，四舍五入到整数，再加两侧的垂直内距。结果超过主题下限时，整组单行控件和对应行高等量增长。更大的内容仍可请求额外空间。窗口缓冲区倍率不参与字号换算。缺少有效字号或旧版规则没有垂直内距时，沿用原布局。

在 96 DPI、上下内距各 4 的标准变体中，11 磅时控件高 34、行高 54，16 磅时分别为 40 和 60。柔和变体原有的 40 和 60 已能容纳这两种字号。实窗回放保留主题原值，验收时按计划字号独立复算，逐项核对控件、行和页脚。

[参数编译](../tools/visual/navigation_profile.py)复用版本 2 主题解析和 18 种状态的求值。行高使用共享基础值，加上本变体的控件高度相对基础高度的增量。回放器只向隔离子进程传递求值结果，复查时按原始请求重算两份摘要。选择官方原生参照时禁止加载导航规则。

GTK 3 通过事件模块、普通 GTK 4 与 libadwaita 通过 [GIO 引导模块](architecture.md)读取设置导航与表单的版本化资源。[PyGObject 入口](../engines/themebridge-gtk/navigation/README.md)保留作隔离对照。Qt Widgets 使用样式插件处理单选导航列表，Quick 和 Kirigami 复用成组图文委托。自定模板、其他用途的列表与普通按钮需要单独核对。未启用时保持原有引擎路径。隔离预览结果与桌面应用的[普通入口验收](takeover-acceptance.md)分开记录。

除上述检查外，还需要核对不同宿主默认值、不同版本与回退、实际应用、[性能](visual-roadmap.md#性能预算)和[两人两轮盲测](../AGENTS.md#主题与框架盲测)。若录制过的控件结构变动，应保留旧构建和证据，在新构建下重新采集。

## 宿主间距干预

```sh
python3 -m tools.visual.navigation_host build/settings-host
python3 -m tools.visual.navigation_host build/settings-host --audit
```

原始样例与一次性副本分别执行两种布局的六步真实回放。副本将承载横排和纵排导航的原生容器初始间距都设为 13，重编译受影响的 Widgets 宿主。其他前端源码、引擎、业务数据与操作保持不变。

内置主题本身带有导航声明，删除预览参数后仍可能接管布局。对照两侧分别在临时目录导入同一份测试主题的标准变体，使用相同的标识、色板和控件尺寸，仅在对照侧省略导航声明。每种布局和框架组合执行四案，共 56 案。按 `host.json` 逐组核对。只有未声明导航时两个方向的实测间距都被扰动、声明后定位和原始导航区域像素均不受影响，才算该组通过。该检查只干预导航容器间距，其他基础样式和版本须另验。
