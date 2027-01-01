# 七个框架的视觉回归

## 真实应用对照

Adwaita 变体先看实际应用的整窗和连续操作，再用同内容样例和单控件定位。实窗版在独立的网络命名空间、空家目录、私有 D-Bus 和 Xvfb 内运行。每组实际应用主题、读取 systemd 登录设置、检查目标进程的模块映射，结束后恢复。需要 bubblewrap、systemd 环境生成器和下述应用。用本地停止任务和静音文件测试，不接触真实下载、设备配对和用户配置。

```sh
tools/check-visual.sh --apps --output build/apps
tools/check-visual.sh --apps --app qbittorrent --scale 1 --scheme dark --output build/qbit
tools/check-visual.sh --apps --high-contrast --output build/apps-hc
tools/check-visual.sh --apps --high-contrast --audit build/apps-hc --output build/apps-hc-review
```

用 `--audit` 可对照同一份原始证据检查量法修订。应用、配色、缩放、明暗与高对比度范围须与原采集一致。原组有启动或操作错误时须重新采集。离线复核会重读原图与插件记录，把原报告和原错误保留在新报告的链接和 `originalErrors` 中。Xournal++ 在纸张内部取三个点，避开当前页的红框。采集结束时由隔离显示确认文件选择器已关闭，恢复主窗输入焦点再正常退出。这一步不作为应用自动回焦的证据。

默认粉色、明暗和两档缩放。Nautilus 提供原生和应用后的浏览区、选区及搜索参照。Xournal++ 与 Loupe 打开同一目录，对比图文间隔、行高和底部按钮留白，另查工具栏和纸张。qBittorrent 操作九条任务、详情、分类、窄窗和设置页，实测键盘焦点四边和鼠标接管后的消退。KDE Connect 对照设备页和设置页，检查侧栏、卡片高度、悬停、按住和 Tab。VLC 验证播放列表，qmleasing-qt5 验证表单、代码和绘图区域。

检查按中文界面和固定窗口定位。应用升级或位置变化时，先对照操作前后截图排除误点。缺图、错误插件和超限均需复核。打开输出中的 index.html 对照原图，results.json 记录每项实测和异常。真实登录与已配对设备需另行验证。

## 控件检查

先在项目根目录完成[构建](../BUILD.md)。检查工具在 Linux 上自行启动 Xvfb，另需 `xvfb-run`、`xauth`、libX11、libXtst、可读取本用户进程的 `/proc`、GTK 3/4 的 GdkX11 类型库、PyCairo、Qt 5/6 Test 及 Qt 6 Quick Controls 2 开发文件。GTK 4 需支持 `gtk-interface-contrast`。对照机器应安装相同的 Adwaita Sans 和中文字体。

已构建 Kirigami 插件时，另需 KF6 Kirigami QML 模块。控件、阅读清单、焦点和改色检查默认覆盖可用的 Kirigami。未安装插件时默认检查原六个框架，控件与阅读清单报告会在 `uninstalledFrameworks` 中记录缺项。显式选择 `--framework kirigami` 时必须安装。空文件、损坏的链接、意外回退到 Kirigami 默认平台都会报错。

### 按钮和开关过渡

执行 `tools/check-visual.sh --transitions --output build/TB-61/transitions`，可加 `--framework gtk3 qt5` 指定范围。隔离用户与 Xvfb 内分别加载省略时长、两项 800 毫秒、仅按钮为 0、仅开关为 0，以及系统关闭动画的个人主题。每次保留相同的红色按钮外阴影。GTK 用 XTest，Qt 用 QTest 将指针移入普通按钮，再通过开关的公共属性切换到关闭状态。

每次输入保存操作前、首帧和约 160、390、1050 毫秒的原尺寸画布。文件名记录实际取样时间，`results.json` 保存每帧相对起终帧的 RGB 通道绝对差总和。800 毫秒组在两次中途取样时都应区别于起终帧，缺省组在 390 毫秒时已稳定。关闭后首帧应达到终态，最终图与缺省组逐像素相同，外阴影仍可检出。GTK 的轨道着色和原生滑块位移可以有不同节奏。本项覆盖单次触发和启动时读取的系统偏好。

### 按钮和输入框光影

```sh
tools/check-visual.sh --lighting --output build/TB-45/lighting
```

[光影专项](lighting.py)从湖畔主题生成五份输入，分别缺省光影、只加渐变、只加外阴影、只加内阴影、组合全部效果，另在高对比度下对照首尾两份。默认遍历浅色、深色与 1×、2×，可用 `--scheme light --scale 2 --framework gtk3` 选一个框架的一组。隔离预览沿用同一组实际控件和输入脚本。

浅色用从上向下的绿蓝渐变，深色从右向左。沿渐变轴避开文字采两点，检查悬停、焦点和按下反向。红色外阴影在按钮下沿外侧取样，红色内阴影在输入框上沿内侧取样。禁用、主按钮、切换按钮、其他控件和高对比度对照要求同一框架同一状态逐像素相同。各组目录保留源文件、原图和探针日志，`lighting.json` 按框架记录加载结果与变化帧。阴影边缘、圆角抗锯齿和焦点描边需另核原图。

## 传输与设备管理中心

[综合样例协议](workspace/spec/README.md)统一七个框架、现代和传统两种布局、六个页面及七条操作链。根目录下运行以下命令。完整矩阵需要带 Kirigami 的构建，另需 xrandr 和 dbus-run-session。入口核实既有引擎，并按需构建所选样例。实际桌面入口由[真实应用专项](../../AGENTS.md#主题接管可靠性验收)单独验证。

```sh
# 查看计划，不启动窗口
tools/check-visual.sh --workspace --matrix --plan
# 只打开一个临时预览，可直接键鼠操作。需要当前会话的 X11 或 XWayland
tools/check-visual.sh --workspace --interactive --framework qt6 --layout classic --page preferences
# 只取指定页首帧
tools/check-visual.sh --workspace --framework gtk4 --layout modern --page devices --output build/device-view
# 独立窗口，筛选多选、键鼠交接、取消和回焦、收窄与还原
tools/check-visual.sh --workspace --framework kirigami --layout modern --scenario handoff \
    --scheme prefer-dark --style enhanced --scale 2 --output build/paired-run
# 另测连续业务操作，可加 --scenario menus 等单独筛选
tools/check-visual.sh --workspace --matrix journeys --jobs 2 --output build/workspace-journeys
# 常规计划，续跑和复核
tools/check-visual.sh --workspace --matrix --jobs 2 --output build/workspace-run
tools/check-visual.sh --workspace --resume build/workspace-run --jobs 1
tools/check-visual.sh --workspace --audit build/workspace-run
```

未指定矩阵或页面时默认回放 `handoff`，未筛选框架与布局时列出全部 14 组。其余六条常规场景可用 `--sizes` 在业务操作前增加收窄与复原。每步按[回放规则](workspace/replay/README.md)核对真实插件、页面、对象和输入。手动预览仅继承显示连接，使用临时设置和总线，没有自动输入，也不计为验收。

| 范围 | 计划内容 |
|---|---|
| `--matrix core` | 柔和，七端两布局七场景各测明暗和 1×、2×，共 392 组。六页都核对宽窄 |
| `--matrix variants` | 标准和染色额外复测导航焦点、文件选择和设备侧栏，共 336 组 |
| `--matrix native` | 官方 libadwaita 在两布局独立复测七场景，共 56 组 |
| `--matrix accessibility` | 交接场景逐项开启高对比度、大字号、从右向左、动画，共 56 组。常规场景关闭动画 |
| `--matrix` | 上述 840 组。可再按框架、布局、场景、变体、明暗、倍率和辅助功能筛选 |
| `--matrix journeys` | 独立补测 126 组连续操作，七端双布局、柔和、浅色、1×。宽窄切换在操作中完成，不能另加 `--sizes` |

连续操作按 `zh_CN.UTF-8` 运行。`columns` 核对表头拖动、可见记录的中文名升降序和空筛选。`panels` 在现代窄窗操作抽屉、详情和返回，在传统布局拖动分隔条、折叠和展开面板、打开溢出菜单。`device-actions` 分开核对展开、共享开关和发送。`form-draft`、`form-fields`、`form-protocol` 覆盖两向导航、校验、数值、路径、协议、应用与取消后的重开。`dialogs`、`menus`、`calendar` 核对连体按钮、颜色及字体选择器、子菜单、气泡、工具提示、只读选区与日期变化。独立复核用上一步窗口原点和控件裁剪区回算点击、拖动和移出位置，并比对实际按键与业务值。

每次运行先写 `plan.json` 与 `build.json`。同一目录仅允许相同提交、清单、源码和产物续跑。原始记录保留在 `cases/`，每次重试有独立子目录，汇总按最新一次记录重新核对。离线检查可在没有显示时执行。缺端、错操作、证据不全或跨构建都会返回非零。视觉参照沿用[首轮规则](../../docs/visual-roadmap.md#首个可验收的界面)，只用于定位差异，不能从旧引擎的实测结果倒推合格值。

- `index.html` 和 `results.json` 按原计划列出通过或失败的采集，链接到原图、原始值和每步目标。筛选结果只覆盖相应范围。
- `coverage.html` 与 `coverage.json` 按框架、布局、页和控件类型列出已观察的状态、缺项与逐项检查说明。重复数据保留原始标识，按清单中的对象模式汇总。对象已出现不代表命中点、全部交互或视觉已通过。
- 每轮 `measure.json` 分开记录[布局、纯色取样与焦点四边](workspace/measure/README.md)。预期与实测有差异、条件不满足和未观察到分别标明。侧栏取样与文件选择器边距需回看原图，排除文字、圆角和应用自定约束。原生、高对比度和大字结果保留原图与对象，单独复核。
- 计时数据仅供定位回放问题。性能独立运行。分数缩放、真实触摸、输入法、人工状态和盲测应另行记录，不能从 Xvfb 整数倍率或键鼠回放推断。

### 七端联合复核

在同一个工作树内先构建引擎，再固定联合计划。下列五项可分开启动。重复执行一项时只重跑未完成或复核失败的组，保留此前所有尝试。没有足够内存时先串行执行。常规矩阵和连续操作可用 `--jobs 2`。性能采集应另择空闲时段。

```sh
joint=tools.visual.workspace.joint
root=build/workspace-verification
python3 -m "$joint" "$root" --init
python3 -m "$joint" "$root" --part matrix --jobs 2
python3 -m "$joint" "$root" --part journeys --jobs 2
python3 -m "$joint" "$root" --part files
python3 -m "$joint" "$root" --part editor
python3 -m "$joint" "$root" --part wayland
python3 -m "$joint" "$root" --audit
```

计划含常规矩阵 840 组、连续操作 126 组、[文件树与拖放](workspace/filecheck/README.md) 14 组、[编辑与输入法](workspace/editorcheck/README.md) 14 组、[Wayland 分数缩放及触摸](workspace/fractional/README.md) 28 组，共 1,022 组。后两项需要独立的 IBus 拼音环境和支持测试输入的隔离合成器。每一组都重新验证原图、加载、输入和业务结果。复核不启动应用。打开联合目录的 `index.html` 查看 84 个起始页的覆盖数、失败与未执行项，再进入分组查看各次记录。提交、样例来源和引擎产物发生变化时应重新建目录。

两种图文排列分别使用取得焦点前后的同窗、同项和同一选区。位置变动、窗口裁剪和未稳定的动画不作为焦点测量。文件选择器按实际侧栏、首行和按钮分组记录逻辑坐标，按钮实测并集和容器边缘分开。顶部或侧边操作不套用底部按钮的距离。仅实测的数值不计入视觉合格数。

联合工具只核对五项采集。另见[逐控件状态](workspace/exercise/README.md)、[独立性能基线](workspace/benchmark/README.md)和[匿名材料](workspace/blind/README.md)。真实应用、普通桌面入口、视觉偏差与正式盲测各有自己的验收记录。

## 复现

在同一台机器上，先保留一次审核过的结果，再改动源码并重新构建。每次使用新的输出目录。下例只检查标准的浅色 1×。

```sh
tools/check-visual.sh --output build/before --case standard --scheme light --scale 1
tools/check-visual.sh --output build/after --case standard --scheme light --scale 1 --baseline build/before
```

打开输出目录中的 `index.html`，按场景、框架、控件、状态和参考类型筛选。左图为参考，中图为实测，右图为差异。点图可看原始物理像素。黑色表示在容差内，红色至黄色表示差异由小到大。失败项排在最前。命令行退出码非零时还应查看 `results.json` 中的 `errors` 和对应的 `probe.log`。整份结果可离线复制，包含主题文件和本次使用的历史参考图。

每张图单独统计 RGB 三通道最大绝对差。某个像素任一通道的差值大于 `--tolerance` 才计入差异像素数，默认容差为 1。对照按以下规则判定。

- **官方原图**　未加载主题的 libadwaita 窗口为独立参考，普通模式位于 `native/adw/`，高对比度位于 `contrast/adw/`。同一套控件在独立进程加载实际叠加样式，分别保存在各场景的 `libadwaita/`。检查叠加参数是否符合变体、CSS 解析是否成功，并查询 GTK 的 `tb_profile_loaded` 标记，只有加载主题的窗口才应能查到。标准、标准副本及高对比度的每一帧要求逐像素相同，`--tolerance` 和 `--native-limit` 不能放宽。
- **同底色原生对照**　柔和与染色分别用 `canvas-2/adw/` 和 `canvas-6/adw/`。独立进程只给原生窗口底色混入 2% 和 6% 的强调色，保留原生半透明控件，不加载主题。独立标题栏、工具栏、表格、选中行、切换按钮、导航选区和标签页应有变化。柔和另检查独立按钮和输入框。导航列表透出所属分区的底色。其余控件与同底色对照逐像素一致，染色布局还需与原生实测尺寸一致。另用 `tools/check-thumbnails.py` 核对窗口和工具栏的实际取色。
- **隔离预览**　加 `--apply` 后，在临时用户目录中设置系统配色并用命令行应用主题，检查主题名、链接、GTK 导入、同步启动项和 Qt 环境文件。先应用再开启高对比度。应用后的 libadwaita 由 GTK 自动加载用户样式，探针不再注册提供者。采集结果位于 `applied-场景名/`，逐像素对比预览并执行恢复。成功恢复的场景记录在 `results.json` 的 `deployments`。不应用故障注入和 `drawings` 场景。
- **原生参考**　各框架与同一强调色、明暗、缩放和对比度下的原生 libadwaita 对照。默认只量化差异，允许字体光栅化、变体尺寸和主题配色有设计差别。设置 `--native-limit 0` 可要求每张图均与原生一致，也可指定容许的物理像素数。形状、文字光栅和阴影结合原图复核。
- **同变体对照**　对三个内置变体，逐框架与相同变体的 libadwaita 实测图比较。常态宽高和键盘焦点左右边界允许相差 1 个逻辑像素。窗口、控件纯色取样和禁用主按钮文字最亮处的 RGB 单通道偏差不得超过 1。放宽整图的 `--tolerance` 不会放宽这些检查。具体偏差随对照图显示在报告中。
- **按下反馈**　GTK 3 用真实鼠标左键事件检查开关和标签页的按住与松开。检查模块的样式类、开关轨道和选中标签底色。若同变体的 libadwaita 参考帧有变化，GTK 3 按下却与悬停同图，验收失败。标准变体的标签按住与悬停沿用原生配色。
- **历史基线**　指定 `--baseline` 后，逐张比较同一框架和场景，包括原生参考。任何超出通道容差的像素都会使检查失败。工具拒绝有采集错误或超限记录的基线。基线可覆盖更多场景，缺少本次场景、画布尺寸错误、透明或空白图均报错。
- **同样式参考**　内置主题与改名副本、正常海港与修复后的海港、Qt 配置异常与标准须一致。回退结果还必须与插件或 CSS 探测一致。基线或同样式检查通过并不代表各框架已经与原生完全一致。

## 文件管理器实测

需要 Nautilus、`dbus-run-session` 和简体中文环境。固定布局取样在 Nautilus 51.2 下验证。此项单独运行，避免依赖真实桌面会话。

```sh
tools/check-visual.sh --files --output build/files --accent pink teal --scale 1 2
```

脚本在专用 Xvfb 和无服务激活的独立 D-Bus 会话中创建测试目录。每组先采集未启用主题的原生窗口，再依次应用三个变体，检查部署和恢复。每次都开启新进程。核对 1090 × 738 的列表、键盘多选后悬停第三行、搜索 plan 后缩至 540 × 512 的画面。取图前等待侧栏消失、三条结果就绪。每组保留原图和应用日志，颜色与超限项写入 `results.json`。取样点避开文字和图标，布局或字体改变时需对照原图确认坐标。

分栏检查中的正文保持中性。这里的文件浏览区和窄窗结果应相对原生底色分别混入 2% 和 6% 的强调色。另验选中行和悬停色，防止侧栏变化掩盖内容区的灰色选区。图像编辑、文档、工具栏及其他框架仍需实测。

## 阅读清单整窗检查

运行以下命令，逐个启动管理器的 GTK 3、GTK 4、Qt 5/6 Widgets、Qt 6 Quick 和 Kirigami 预览。需要 Qt 的 XCB 平台插件与 `qml6`。只读取本次启动的进程在独立 Xvfb 上的窗口内容，窗口管理器绘制的装饰不在对照范围内。命令不应用主题。

```sh
tools/check-visual.sh --reading --output build/reading
tools/check-visual.sh --reading --framework quick kirigami --output build/reading-kirigami
tools/check-visual.sh --reading --case standard --scale 1 --scheme light --normal-only --output build/reading-light
```

默认使用 Adwaita Sans 11 和青色，依次对照标准、柔和、染色的明暗与 1×、2×。Qt 预览通过 `QT_FONT_DPI` 模拟 96 和 192 DPI，让程序自行缩放。2× 时初始窗口应为 960 × 768 物理像素，文字、控件和窗口同步放大。

用 `--framework` 选择预览窗口，始终保留 libadwaita 参考。Kirigami 单独核对进程是否同时映射本次构建的 Quick 和 Kirigami 平台插件。可用 `--accent` 选择其他系统强调色。`--normal-only` 只检查初始窗口。完整检查还把窗口从 480 × 384 调到 340 × 416，核对选中行的悬停、按下、切换到首行和末行、标为已读、隐藏序号，单独捕获重置后的画面并按 Tab 检查主按钮四边外的焦点线。每次采集等待画面稳定。

运行 `tools/check-visual.sh --focus --output build/reading-focus` 单独复测键盘和鼠标切换。默认使用标准、粉色浅色、1×、11 与 14 点。可加 `--scheme dark --scale 2`、`--case soft`、`--font 14` 或 `--high-contrast`，也可用 `--framework quick kirigami` 指定框架。默认与整窗检查一样，未安装 Kirigami 时跳过它，每次都会采集 libadwaita 参考窗口。

先点重置，按 Tab 到主按钮，再用鼠标点重置并移开。检查主按钮和重置按钮四边的焦点线，约 1.4 秒时重复点击，确认提示不会延长。以 Tab 为零点，约 2 秒时应仍可见，约 4 秒时应已消失，再按 Tab 应重新出现。最后按 Shift+Tab 选回重置，静置 4 秒再点击同一按钮，焦点线不应残留。各帧实际采样时间保存在 `results.json`。高对比度下 GTK 3 回退系统主题，检查模块未加载和键盘反馈，单列系统控制的消退时间。

标准参考为没有加载 ThemeBridge 样式的 libadwaita。柔和与染色在同一控件树上仅加载相应叠加样式。比较最小窗口尺寸、卡片和选区边界、各行文字、开关、进度和按钮。几何偏差限 1 个逻辑像素，纯色取样的 RGB 各通道偏差限 1。标题、正文、开关标签、进度百分数和按钮文字等九处字形墨迹边界可相差 2 个逻辑像素，以便单独复核字形栅格。相同渲染环境下 GTK 4 整张图必须与对应参考逐像素一致。其他框架仍以各自的原生控件绘制，阴影、字体、抗锯齿和焦点线需结合差异图复核。

打开 `index.html` 可并排查看参考、实测和差异图。`results.json` 包含各窗口的最小尺寸、坐标、颜色及失败原因。超限、预览退出、插件缺失、空白图和采集超时都会使命令失败。检查本身的测试用旧版三行总高从 134 缩至 78 的样例，确保这个差距会被检出。

## 场景

默认在青色、明暗两种模式及 1×、2× 下运行 `standard soft enhanced contrast fallback`。可用 `--accent blue teal` 等组合从九种系统强调色中选择。`--framework` 可筛选框架，始终保留 libadwaita 对照。加 `--normal-only` 时所有框架仅采集常态，适合快速检查九色，完整交互另测。以下命令加入副本与更多回退检查。

```sh
tools/check-visual.sh --output build/visual-colors --case standard soft enhanced --normal-only \
  --accent blue teal green yellow orange red pink purple slate
tools/check-visual.sh --output build/visual-adw --case standard soft enhanced --framework libadwaita --apply
tools/check-visual.sh --output build/visual-kirigami --framework kirigami --case standard soft enhanced contrast --apply
tools/check-visual.sh --output build/visual-all --case copies contrast fallback profiles
tools/check-visual.sh --output build/visual-layers --case layers layers-contrast --accent pink --apply
tools/check-visual.sh --output build/visual-drawings --case drawings --require-fields
```

| 场景组 | 实测内容 |
|---|---|
| `standard`、`enhanced`、`soft` | 分别检查标准、染色、柔和 |
| `layers` | 三变体分别在 760 和 620 像素宽的窗口中放置主次侧栏、平坦顶底栏和内嵌标签。程序切换两组选中行、标签和正文，核对切换前后两帧 |
| `layers-contrast` | 相同分栏启用系统高对比度。libadwaita 与官方原图逐像素比较，其余框架的柔和、染色与各自的高对比度标准逐像素比较 |
| `copies` | 按 TB-33 改名导入三种变体，并采集同一套内置变体作参考 |
| `contrast` | 三个变体均开启高对比度。Qt 回退到标准，并报告 `high-contrast`。GTK 3 使用 HighContrast 或 HighContrastInverse，GTK 4 使用 Default 和更高对比度，原生 libadwaita 读隔离的无障碍设置 |
| `examples` | 导入海港和纸墨，采集晨潮、涌浪和阅读 |
| `examples-contrast` | 以高对比度采集海港和纸墨的全部变体，与 `copies` 一同使用时还包括三个改名副本 |
| `fallback` | 按 TB-39 先采集海港晨潮，再移走 Qt 配置和 GTK 3 样式表，向 GTK 4 样式表追加一条无效声明。分别检查 Qt 回退、GTK 3 回退到系统 Adwaita、GTK 4 解析失败。恢复原文件后重测 |
| `profiles` | 海港的 Qt 配置依次损坏、深色墨色无效、版本不兼容、标识不符，再开启高对比度覆盖损坏的配置，最后恢复。GTK 样式表保持正常 |
| `drawings` | 单独采集搜索框常态，检查绘制标识、未知标识回退及不支持的效果，详见下文 |

在报告的控件列表中选“三栏分区”。沿两个分隔线从上往下看，顶栏、导航、底栏不应割断边线。普通模式逐行检查 1 个逻辑像素宽的分隔线，主次侧栏分别以各自的原生底色混入 0%、5%、18% 强调色，文档正文保留原色。对照同变体的选区与标签下划线，取色和边界见 `results.json`。libadwaita 另测侧栏内再次分栏、独立分栏和从右到左。分栏场景只测稳定帧，悬停、按下和焦点由单控件场景覆盖。

### 同参数的绘制风格

`drawings` 使用同一份柔和尺寸和混色参数，统一调整按钮底色以便区分半透明搜索框。导入的 `drawings.tbtheme` 含四个变体，分别指定 `standard`、`enhanced`、`soft` 和未知的 `future`。每个框架各用自己的搜索框作参考。每组只采一张搜索框。这里比较的是原有的绘制模板标识，与内置变体新用的 `native`、`relaxed`、`tinted` 分开验证。

- 标准增强须与标准有差异。GTK 及 libadwaita 的搜索框固定宽 224，实测图标距左侧从标准增强的 9 逻辑像素增至柔和的 13 逻辑像素。Qt 不支持 `search.inset`，柔和应与标准增强相同。“应有差异”对照在容差内没有差异时判为失败。
- `future` 须与标准增强同图。Qt 5/6 Widgets、Quick 与 Kirigami 还需报告 `unknown-drawing-style`，保留变体标识，整份主题无回退。
- `results.json` 的 `drawings` 保存应用前的效果查询，包含各框架支持的 `button.gradient`、不支持的 `button.innerShadow` 和 Qt 不支持的 `search.inset`。实测诊断在 `probes` 中。

### 控件与隔离

沿用[阅读清单](../../themebridge/samples/)的实际控件、主按钮标记和开关属性，用 256 像素宽的窄窗将各控件放在独立的 72 像素高的行中。按钮宽 112，高度随样式变化。滑块行内容宽 224，值为 50%，保留样例轨道两端的留白。开关使用自然尺寸。每组采集普通按钮、主按钮、滑块和开启的开关各自的常态、悬停、按下、Tab 焦点、禁用，再加开关关闭，共 21 张。各框架另采集输入框、选中行和选中切换按钮的常态、悬停、按下。GTK 系列额外检查标题栏、工具栏、导航侧栏、标签页、菜单栏、表头、滚动条、连体按钮、导航选中行与标签页的交互。GTK 4 和 libadwaita 还检查最小化、最大化、关闭按钮的原生反馈。GTK 3 每组 42 张，GTK 4 和 libadwaita 各 49 张，各 Qt 端 30 张。2× 直接绘制 512 × 144 像素，不重新缩放。实测相同的状态仍保留独立截图。

启动器清空继承的显示和主题环境，使用临时 HOME、XDG 目录和键文件 GSettings，字体固定为 Adwaita Sans 11，关闭动画。沿用预览的 `prepare_theme` 和插件路径。GTK 用 XTest 向专用 Xvfb 发送输入，在绘制完成后捕获探针自己的窗口内容。Qt 用 Test 输入和 offscreen 平台，传入 `XDG_CURRENT_DESKTOP=GNOME` 读取隔离的桌面字体并固定 `QT_FONT_DPI=96`，Quick 使用软件渲染。各探针的 `geometry` 按宽高记录控件逻辑尺寸。Qt Widgets 滑块左右各留 8 像素，由样式在控件内另留 4 像素。原生参考不导入主题叠加规则。GTK 3 的明暗字段取自主题名，缺失时以 CSS 诊断和截图为准。隔离应用先核对 GTK 3 和 Qt 登录文件，再传入 GTK 3 模块、Qt 插件路径和测试字体，未覆盖真实登录、Wayland 合成、动画过程。完整阅读清单布局由[整窗检查](#阅读清单整窗检查)单独验证。

### Kirigami 取样

`kirigami` 和 `quick` 分别启动 Qt 6 进程，使用相同的交互顺序与画布。Kirigami 进程另加载 [KirigamiProbe.qml](KirigamiProbe.qml)，由平台主题提供窗口底色，用 `Kirigami.AbstractCard` 承载选中行。检查卡片是否铺满 224 像素宽的选区，并在同变体下对照纯色和尺寸。卡片自带的细边和阴影需结合原图复核。分栏和搜索框不显示卡片，仍检查同一窗口中的平台主题和尺寸。

普通 Quick 样式加载后还要核对 Kirigami 平台插件的配色、尺寸、当前变体及回退原因。报告的 `probes` 中每个 Kirigami 场景单独记录窗口、标题栏和卡片颜色，以及卡片圆角和按表单规则计算的单侧内边距。标准和染色的圆角与内边距都是 12，柔和分别为 14 和 15。高对比度应沿用标准尺寸。个人主题改变内容行高时，平台用行高差的一半调整小间距，最小为 1，最大为大间距。另用 [表单检查](../../engines/themebridge-qt/kirigami/check.py) 的 `--formcard` 选项检查 Kirigami Addons 实际表单行，并保留 KDE Connect 实窗对照。

### 后续联测

- TB-40 的引擎提供 `validationField` 时，自动检查无效颜色指向 `palette.dark.ink`、版本错误指向 `version`、标识错误指向 `style`。合入并重编后，运行 `--case profiles --require-fields` 可防止未提供该属性的旧插件误通过。导入阶段的字段校验仍由主题校验用例负责。
- `drawings` 需使用包含 TB-41 接口的源码和重新构建的引擎。可与 `profiles` 合并运行，同时检查配置错误和模板回退。
