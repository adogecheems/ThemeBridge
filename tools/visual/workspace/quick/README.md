# Qt Quick 与 Kirigami 传输工作区

两端使用同一份[协议 1 数据和动作](../spec/README.md)。普通 Quick 使用 `ApplicationWindow` 和 `Frame`，Kirigami 使用 `K.AbstractApplicationWindow` 和真实的 `K.AbstractCard`。两端共同使用 Qt Quick Controls 的列表、表格、分隔条、抽屉、菜单、表单与对话框。布局取决于业务内容、父容器和控件的自然尺寸。编辑页的纸色、文字和图片属于文档内容。

## 构建和独立检查

先按项目[构建说明](../../../BUILD.md)准备 Qt 6、样式插件和 KF6 Kirigami。宿主使用 C++17、pkg-config、Qt6Quick 与 Qt6QuickControls2。运行还需要 Qt.labs.qmlmodels、Qt Quick Dialogs 和独立测试显示所需的 Xvfb、xauth、xvfb-run、dbus-run-session 及 PyCairo。2× 时，若 Xvfb 输出默认限制在 1280×1024，需要 xrandr 扩大隔离显示的可点击范围。

在仓库根目录执行以下命令。每次选新的输出目录，`check` 会隔离用户目录、显示、设置与会话总线。测试通过 XTest 点击实际实窗，在每一步读取原子快照，按清单核对结果。独立检查记录步骤状态和部分关键截图。正式取帧、时序验收与跨端报告交给统一回放。

```sh
q=tools/visual/workspace/quick
"$q/build"
"$q/check" --framework quick --layout modern --scenario handoff --output build/demo-handoff
"$q/check" --framework kirigami --layout classic --scenario file-chooser --extra --output build/demo-files
"$q/check" --framework kirigami --layout classic --scenario handoff --scale 2 --rtl --dark --style enhanced --output build/demo-rtl
python3 -m unittest discover -s tests -p test_workspace_quick.py -v
```

`build` 可从任意目录执行，每次单独编译宿主并原子替换 `build/workspace/quick/host`。UI 按启动目录下的 QML 源码加载，无需重新编译宿主。独立检查的 `--style` 默认 standard，另可传 soft、enhanced。`--high-contrast` 核对高对比度标志和预期的 `high-contrast` 回退原因。清单内七条场景都可传给 `--scenario`。`--extra` 会继续操作该页的手动检查项。复测两端两种布局时可使用以下循环。

```sh
for framework in quick kirigami; do
    for layout in modern classic; do
        for scenario in handoff transfer-actions file-chooser device-pair settings edit-draft button-states; do
            "$q/check" --framework "$framework" --layout "$layout" --scenario "$scenario" \
                --output "build/workspace-quick/$framework-$layout-$scenario" || exit 1
        done
    done
done
```

## 接入回放

统一回放在隔离环境中通过 `qt_adapter.environment` 提供插件和样式，`preview.write_preview_selection` 指定实际变体。把数据复制到本次运行目录后按以下形式启动。传入 `THEMEBRIDGE_WORKSPACE_RTL=1` 可检查从右到左布局。启动器校验输入后以同一 PID 执行宿主。程序只读取数据文件，不读取场景清单或预期。文件选择器使用临时目录内的样本，编辑、配对和传输均不触发真实外部操作。

```sh
tools/visual/workspace/quick/run --framework kirigami --layout classic --page transfers \
    --data "$out/data.json" --state "$out/state.json"
```

- 首帧后在 Qt 正常分发按键和鼠标按放事件后立即读取状态，另每 16 毫秒检查一次当前窗口和布局，只有快照内容变化时递增 `seq` 并用 QSaveFile 发布。该间隔是观察频率，受系统负载影响，性能计时需单独采集。用 `pid`、`window.xid` 和 X11 窗口树交叉核对身份。独立首选项、文件、目录、颜色和字体选择器按实际弹窗的客户区坐标回报。同窗菜单和抽屉使用主窗口原点。
- `load` 记录运行时 Qt 版本、样式、请求标识、实际变体、绘制、回退原因、布局方向和高对比度。用真实工具按钮的类型和背景引用确认 `quickLoaded`，Kirigami 再检查平台配色来源、单位与变体的一致性，输出 `kirigamiLoaded`。回放还要独立核对进程映射，普通 Quick 的成功不能替代 Kirigami。
- `objects` 从实际可见项读取外框、可见裁剪区、内部命中点及交互状态。焦点按实际活动项和最近的已登记祖先定位。标准委托可读时另记图标、文字布局框和基线。复杂行中的多段文字、裁剪形状和焦点绘制路径要结合原图复核，宿主不从主题参数推断焦点边界。
- 页面状态在本次进程内保留。设备栏在两端使用同一套记录，选择设备后展开共享行，尾部开关和发送按钮独立处理。传统布局使用原生 TreeView 分类、TableView 表格和独立设置窗口。收窄后可从侧栏按钮或溢出菜单切换。现代布局可从抽屉切页，点传输进入详情，返回后延续筛选和滚动。

## 手动复核

| 场景 | 清单以外的操作 |
|---|---|
| handoff | 在筛选和排序后用上下方向键移动到相邻可见行，检查焦点和选区。按住 Ctrl 点击添加选区，用 Ctrl 加方向键只移动焦点 |
| transfer-actions | 拖表头竖线调整列宽，点名称排序。现代布局收窄后用抽屉切分类和 Esc 回焦，再点任务往返详情。传统布局拖上下分隔条、折叠再显示侧栏、从菜单或溢出按钮切页 |
| file-chooser | 点击目录总复选框检查半选，列表和网格间切换。选中文件按 F2 或右击重命名，拖到照片目录后双击进入，用面包屑返回。向上拖底部文件详情分隔条，缩小文件区域后拖滚动条 |
| device-pair | 切回手机，展开共享行，打开共享并点发送，核对行仍展开。复核卡片、侧栏顶部与末项以外的空白区 |
| settings | 两套图文导航共享分组，Tab 从网络项进入通知。调节单选、协议、并发数和音量，清空路径再应用，检查报错并从目录选择器取消回焦 |
| edit-draft | 搜索框按回车查找，输入替换内容后全部替换。检查中英文输入法、选区和草稿。缩放图片并对比原始色块，关闭时可继续编辑或放弃 |
| button-states | 移出释放、单击、加载和失败后，复测颜色和字体选择器的取消、悬停提示、嵌套菜单、日历、只读选区和连体按钮 |

以上手动清单说明可操作范围。真实输入法、完整无障碍组合和全部交互叠加状态仍需逐项举证，正式验收以同一构建下的独立回放记录为准。
