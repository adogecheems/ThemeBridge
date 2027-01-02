# Qt Widgets 传输与设备管理中心

Qt 5 和 Qt 6 共用同一份 C++ 界面。依赖 C++17、pkg-config 和相应版本的 Qt Widgets 开发文件。在仓库根目录执行以下命令。构建脚本也可从其他目录调用，两版串行编译至 `build/workspace/widgets/qt5` 和 `qt6`。可附加 `qt5` 或 `qt6` 单独构建。

```sh
base=tools/visual/workspace/widgets
"$base/build"
"$base/check" --scenario handoff
"$base/check" --extra
"$base/check" --style enhanced --dark --scale 2
"$base/check" --rtl --scenario settings
python3 -m unittest discover -s tests -p test_workspace_widgets.py -v
```

## 启动与验证

`check` 需要本次验收的 `build/bundle`、Python 视觉检查依赖、Xvfb、xvfb-run、xauth 和 dbus-run-session，双倍显示还需 xrandr。测试固定构建时可通过 `--bundle` 指定其目录，同一轮只使用一份构建。它会创建独立的临时用户、键文件、显示与会话总线，并用项目的预览接口选择变体。测试通过 XTest 发送键鼠事件，按[共享清单](../spec/README.md)逐步核对窗口、插件映射、实际变体、页面、焦点、对象和业务结果。加 `--output build/新目录` 可用 ImageMagick 的 import 保存控件所在顶层的逐步截图和状态，目录不得已存在。自测以交互为主，过渡时点、像素差异、逐项覆盖和性能由联合回放另验。

`--framework qt5`、`--layout classic` 和 `--scenario file-chooser` 可组合筛选，默认遍历两版、两布局和七条场景。加 `--extra` 按清单补测拖动表头与分隔条、恢复面板、菜单、窄窗抽屉与详情进退、文件重命名和拖放、设置校验、查找替换、继续编辑和取消选择器。

`run` 只启动已编译的程序，通过 exec 保持进程号。主题、倍率、明暗、显示和临时目录由调用方提供。下例供已准备好隔离环境的回放器使用。

```sh
base="$PWD/tools/visual/workspace"
out="$(mktemp -d "$PWD/build/widgets-XXXXXXXX")"
cp "$base/spec/data.json" "$out/data.json"
"$base/widgets/run" --framework qt6 --layout modern --page transfers \
  --data "$out/data.json" --state "$out/state.json"
```

启动时可传 `THEMEBRIDGE_WORKSPACE_RTL=1` 验证从右到左布局。所有数据在进程内重置。文件操作使用模拟条目，选择器用临时目录中的样本，设备不发起连接。

## 操作与读数

- 侧栏切换六页，分类和搜索组合过滤。按 Ctrl 多选，拖动表头边界调整列宽，右键移动后可撤销。现代布局收窄后，双击记录进入详情，再用返回按钮回到列表。传统布局保留可折叠分类树、菜单、工具栏、分隔条与底部状态栏。
- 首选项用两个原生 QListWidget 比较图标在左和图标在上的导航。两组导航分别在左列和右栏顶部，切换分组时保留同一份表单，网络项按 Tab 进入通知选项。取消会还原草稿并回焦工具栏。传统布局的首选项是独立窗口，直接启动此页时要按 `window.xid` 激活对话框。
- 文件树原生联动半选，列表与网格使用同一组条目。双击打开，F2 或按钮重命名，拖放到照片目录。操作设备时分别验证展开行、共享开关和尾部按钮。预览页可缩放四色图片、阅读纸张、编辑与查找替换。控件展示使用原生日历、嵌套菜单、弹出层、颜色及字体选择器。
- 状态文件由事件触发并经 QSaveFile 原子替换。初次就绪后仅在内容变化时递增 seq。额外的 `pid`、`window.xid` 和 `load` 分别记录进程、当前顶层窗口和 Qt 样式属性。窗口号供 X11 验证，弹窗随当前窗口切换坐标系。导航项 rect 取自 visualRect，icon 与 text 取自样式的 subElementRect。两者描述样式的布局框。带有 paintedBaseline 接口的受管视图另报最近实际绘制的基线。接口缺失或已失效时保留缺数。双倍缩放按原生鼠标事件的浮点位置判断边界，pointerPosition 是窗口内的逻辑坐标，位置本身不产生新的操作结果。实际焦点线、字形墨迹及颜色需从原图复核。
