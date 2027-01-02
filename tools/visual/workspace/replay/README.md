# 逐步回放综合样例

先按对应目录的说明构建真实窗口，准备可用的本树 `build/bundle`。工具需要 Xvfb、xvfb-run、xauth、xrandr、dbus-run-session、XTest、Python cairo 和 PyGObject。每轮使用新的证据目录。无显示时也可执行最后一条复核命令。

```sh
python3 -m tools.visual.workspace.replay --framework qt6 --layout classic \
    --scenario handoff --output build/replay/qt6
python3 -m tools.visual.workspace.replay --framework gtk4 --page preferences \
    --scheme prefer-dark --style enhanced --accent pink --scale 2 --output build/replay/gtk4
python3 -m tools.visual.workspace.replay --framework libadwaita --native \
    --scenario settings --output build/replay/reference
python3 -m tools.visual.workspace.replay --framework gtk4 --scenario settings \
    --import-theme tests/fixtures/settings.tbtheme --import-variant wide --output build/replay/personal
python3 -m tools.visual.workspace.replay --audit build/replay/personal
python3 -m tools.visual.workspace.replay --audit build/replay/qt6
```

- 使用[共享输入](../spec/README.md)中的七个框架、两种布局及七条操作链。指定 `--page` 时只取起始页，无操作结果。默认使用柔和、蓝色、系统默认明暗、1 倍及关闭动画。可另选 `--large-text`、`--rtl`、`--high-contrast` 和 `--animations`。从右往左需要窗口回报实际方向。官方 libadwaita 参照单独运行，禁止用原生窗口替代受管窗口。
- `--import-theme` 在本轮临时用户目录中执行管理器同一套导入。用 `--import-variant` 指定文件中的变体，默认 `standard`。与 `--style`、`--native`、`--navigation-theme` 互斥。复核时按请求中保存的主题重新解析并核对源数据、选择快照、实际变体和插件。请求会包含主题全文，分享证据前请检查内容。
- 临时桌面不继承真实服务总线、主题变量或个人文件路径。独立 keyfile 保存 GNOME 偏好，GTK 在无 XSettings 的环境另读临时 settings.ini。回放端只把数据、框架、布局、起始页及新快照路径传给样例。预览样式由适配器准备，普通桌面入口需要另做接管验收。
- 进入新显示后核对 X 服务器身份、有效输出范围、进程窗口、物理尺寸、插件映射与实际样式。GTK 3 另查事件模块，普通 GTK 4 与 libadwaita 分开，Kirigami 要求平台插件和 Quick 实际控件同时成功。系统高对比度下验收相应的 GTK 系统样式与 Qt 明确的无障碍处理原因。其他意外回退均失败。
- 仅发送 XTest 键鼠事件和窗口尺寸请求。无窗口管理器时分配顶层激活，完全离屏的普通顶层移回原点。部分露出的窗口仅在有效目标点离屏、且该窗口是最上方的普通顶层时移回。复查同一窗口及尺寸，记录原因和移动前后的实测坐标。带临时父窗的独立对话框还要核对普通窗或对话框类型及父窗所属进程。菜单、气泡等弹出层及已在屏内的遮挡不触发此修正。按下前核对屏幕指针回读，不更换目标点。
- Tab 逐次等待焦点。独立控件无反馈时最多等 6 秒，超时失败，避免多发按键越过目标。未报告焦点的控件以及容器中的多个子项可能共用同一个焦点标识，此时仍按原有 900 毫秒窗口观察。滚动稳定 550 毫秒后取样，写图后再次核对偏移。
- 带指定时点的点击先移动并按下，确认同窗同页的目标实际报告按下，且命中点仍在有效区域，再松开。保持原有至少 40 毫秒按住，900 毫秒内等不到按下反馈则失败。保留从按下请求、按下完成、收到反馈到请求释放的四个单调时点及快照序号。定时点击从实际释放完成计时，单独取按下画面从按下完成计时。完整操作时间仍包含输入排队和反馈等待。
- 定时步骤在输入完成后按清单的 `atMs` 取样。先验证状态、窗口和样式，到点前快照变化就重新检查。实际发起 XGetImage 读帧的时刻必须落在目标时刻至其后一个 60 Hz 刷新周期内，早于目标或偏晚超过 16,666,666 纳秒就失败。不能用下一帧补位。按住后移出释放或等待自然完成时，最多暂存上一张原图，下一次取帧后再按顺序编码。失败退出时也尝试写出暂存帧。异步任务可能在两步之间结束。仅允许已验证的上一帧和同页同窗的新快照满足 `wait` 的预期，此时记录 `alreadyReached`，不发送额外输入。
- `request.json` 固定计划，`data.json` 保留初值，`state.json` 是末次快照，`result.json` 保存原始状态、窗口、加载、构建摘要、事件与截图对应关系。每步先核对前提和实测后再保存。失败返回非零，保留已通过步骤、当时可读的状态、错误、`session.log` 及可取得的 `failed.png`。进程退出或卡死时可能没有失败帧。离线复核再次检查步骤、身份、预期、尺寸及原图完整性，不能替代现场的进程检查。
- 新结果标注 `timingVersion=1`，定时帧记录同一单调时钟上的 `input.completedNs` 和 `requestNs`，分别为输入动作完成和发起读帧的时间。复核以纳秒差为准，舍入后的 `responseMs` 也须相符。旧结果只有毫秒值，按原始精度复核。上述时点反映回放端发起请求的时刻，无法证明显示器实际呈现时刻。一般步骤的 `responseMs` 包括稳定等待，`captureMs` 记录读取原始像素和空白检查，`encodeMs` 单列 PNG 编码与写盘。性能需另按[性能预算](../../../../docs/visual-roadmap.md#性能预算)采样。操作完成、几何和颜色合格、人工检查、盲测与常规入口生效分别记录。

在仓库根目录运行 `python3 -m unittest discover -s tests -p 'test_workspace_replay.py' -v`。独立测试窗口使用同名主窗和弹窗，实际发送点击、输入与 Escape，再分别取帧。未安装 Xvfb 工具时该项跳过，不能当成实窗结果。

### 重叠按钮

普通点击在移动前和按下前都检查目标的窗口、位置、裁剪和命中点。若同一点落入两个按钮，必须区分它们的层级。Quick 与 Kirigami 的 `popupOwner` 来自真实可视父级，页面按钮记为 `null`，弹层按钮记录所属弹层，无法识别时省略。只有目标属于当前可见的弹层、命中点在其有效区域内、重叠按钮明确属于底层页面时才可继续。同层重叠、层级不明或弹层已经移走均不通过。离线复核重读点击前的快照。

## 核对大字号路径首字

同一窗口先收窄、再展开，比较浅色设置页保存路径的可见字形。以双倍 RTL 为例，以下命令在本次新建的回放目录中读取原图。

```sh
python3 -m tools.visual.workspace --scenario settings --layout classic --framework qt5 \
    --style enhanced --scale 2 --large-text --rtl --sizes --output build/path-test
python3 -m tools.visual.field_ink \
    build/path-test/cases/qt5/classic/settings/enhanced-blue-default-2x-large-text-rtl-sizes/run-1
```

先核对操作、原图摘要和路径值，再排除四边各 4 个逻辑像素的边线，比较三档阈值的墨迹。按字形右上角对齐，宽度和缺失、增加的点数均按物理像素记录。退出码 1 表示条件不满足或无法量测，2 表示存在差异。差异仍需核查原图，单凭两张图一致也无法排除两次都已截字。

## 从个人主题复核设置页

在同一构建上分别执行三组，七个框架各测两种布局和两个变体。每组保存导入请求、实窗原图、点击和量测。复核时不需要原来的临时用户目录。

```sh
for form in sparse expanded renamed
do
    python3 -m tools.visual.navigation_check "build/personal-$form" --personal "$form" --pixel-probe
done
python3 -m tools.visual.navigation_check build/personal-expanded --audit
```

`sparse` 直接读取设置页主题，`expanded` 把各变体继承的参数写全，`renamed` 仅改主题标识和名称。组内只将横排图文间隔从 8 改到 12，其他尺寸和颜色单独核对。跨组还需在同一框架、布局和变体下比对原图与逐项读数。以上专项不覆盖普通桌面入口。
