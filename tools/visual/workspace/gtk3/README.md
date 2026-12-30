# GTK 3 传输工作区

使用 Python 3、PyGObject、GTK 3.24 和 GdkX11 的类型库。无需编译样例，主题与事件模块按[构建说明](../../../BUILD.md)准备。普通 GTK 3 进程不导入 GTK 4 或 libadwaita。部分页面沿用 GTK 4 样例的业务逻辑，布局、事件、模型及采集由 GTK 3 实现。

## 运行和复核

[统一回放](../replay/README.md)提供 Xvfb、独立会话总线、临时用户、设置、数据副本和实窗取证。每次使用新目录。在包含回放工具和引擎构建的仓库根目录执行。

```sh
python3 -m unittest discover -s tests -p test_workspace_gtk3.py -v
for layout in modern classic; do
    for scenario in handoff transfer-actions file-chooser device-pair settings edit-draft button-states; do
        python3 -m tools.visual.workspace.replay --framework gtk3 --layout "$layout" \
            --scenario "$scenario" --output "build/gtk3-workspace/$layout-$scenario" || exit 1
    done
done
python3 -m tools.visual.workspace.replay --framework gtk3 --layout classic --scenario handoff \
    --scale 2 --style enhanced --scheme prefer-dark --rtl --output build/gtk3-workspace/rtl
```

专项测试包括无效输入、拒绝覆盖旧快照和隔离显示内的实际鼠标操作。独立控件测试使用系统 GTK 3，检查拖动表头、上下分隔条、分类筛选、溢出菜单、半选、网格切换、行内改名、文件拖动和抽屉。主题与事件模块另由统一回放核对。没有私有显示工具时跳过窗口测试，不计入通过的窗口数。

入口只读[协议 1 数据](../spec/README.md)。下列五个参数供已隔离的调用方使用。进程不读取场景或预期。所有修改保留在本次进程中，文件选择器默认进入临时样本目录。设置 `THEMEBRIDGE_WORKSPACE_RTL=1` 可检查从右到左布局。

```sh
tools/visual/workspace/gtk3/run --framework gtk3 --layout modern --page transfers \
    --data "$out/data.json" --state "$out/state.json"
```

## 读数

- 顶层 `pid`、`window.xid` 与当前 GTK 窗口对应。独立首选项和文件选择器以各自的客户区为原点。嵌入窗口的弹出层沿用所属窗口，原生菜单使用其实际顶层。真实焦点归到最近的已登记控件，没有对应目标时为 null。
- 首次映射后在绘制结束和主循环定时检查状态，有变化才增加序号、原子替换快照。`load` 含 GTK 版本、实际主题名、布局方向、窗口类型及从样式上下文查得的 `tb_tab_checked_active` 标记。标记与事件模块是独立证据，后一项由回放从进程映射核实。
- 控件的 `rect` 是 GTK 分配，`clip` 是客户区与已知滚动视口内的可见矩形。图标记录 GtkImage 的分配，文字和基线来自 Pango 布局。内外距与边框 `padding`、`margin`、`border` 按上右下左排列。容器的 `containerBorder`、GtkBox 的 `spacing` 另记。焦点描边、实际着色范围、图标透明边缘及不规则遮挡需配合原图测量。
- GtkTreeView 行和进度单元格用真实绘制窗口、背景区与单元格区定位。表头拖动点取自可调整列边缘。滚动值 `scroll` 为树视图实际可见矩形的顶部，`scrollRaw` 单列滚动调整值。GTK 在尺寸改变时可能将小数调整值更新为整数而保持可见像素不变。
- 目录、分类与传输行的失活状态逐一查询可见列中的实际 `GtkCellRenderer.get_state()`。有渲染器且都带 `BACKDROP` 才记录整行失活。进度单元格独立查询进度列。目录半选和选中状态保留，失去键盘焦点不能单独充当失活证据。着色变化仍要复核原图。

## 额外检查

| 区域 | 操作 |
|---|---|
| 工作区 | 拖表头后排序，按记录标识复核多选。现代布局收窄后点击抽屉进入分类，选中任务进入详情并返回。传统布局可折叠侧栏、展开分类树、拖动上下分隔条，用菜单或更多按钮切换页面 |
| 文件 | 点击目录树复选框切换全选与半选，切换网格后检查勾选。选文件按 F2 改名或拖入文件夹，双击进入，点击主目录返回。向上拖详情分隔条后检查滚动条和末行。双击受限目录应显示提示 |
| 设备 | 切换设备时观察侧栏上下及空白处。展开设备操作，开关与发送按钮独立处理。未配对设备按数据中的延时超时，重试成功 |
| 设置 | 用 Tab 和鼠标在两种导航间切换，核对图文和焦点。修改单选、协议、并发连接与音量，清空路径验证提示，修复后应用或取消。传统布局使用独立对话框 |
| 编辑 | 放大色块并核对原色。纸张使用文档内容配色。文本模式下选中、查找、替换、编辑，关闭后可继续编辑或放弃草稿 |
| 控件 | 按住执行按钮后移至禁用按钮释放。操作连体按钮、只读输入、日历、菜单与子菜单。悬停操作按钮查看提示，选择查看信息打开弹出层。检查颜色及字体对话框、通知、加载与错误状态 |

以上条目是复核步骤。自动回放只覆盖[场景清单](../spec/manifest.json)中的路径，真实输入法、失活反馈、读屏与人工视觉测量应单独记录。
