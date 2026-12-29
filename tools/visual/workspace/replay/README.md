# 逐步回放综合样例

先按对应目录的说明构建真实窗口，准备可用的本树 `build/bundle`。工具需要 Xvfb、xvfb-run、xauth、xrandr、dbus-run-session、XTest、Python cairo 和 PyGObject。每轮使用新的证据目录。无显示时也可执行最后一条复核命令。

```sh
python3 -m tools.visual.workspace.replay --framework qt6 --layout classic \
    --scenario handoff --output build/replay/qt6
python3 -m tools.visual.workspace.replay --framework gtk4 --page preferences \
    --scheme prefer-dark --style enhanced --accent pink --scale 2 --output build/replay/gtk4
python3 -m tools.visual.workspace.replay --framework libadwaita --native \
    --scenario settings --output build/replay/reference
python3 -m tools.visual.workspace.replay --audit build/replay/qt6
```

- 使用[共享输入](../spec/README.md)中的七个框架、两种布局及七条操作链。指定 `--page` 时只取起始页，无操作结果。默认使用柔和、蓝色、系统默认明暗、1 倍及关闭动画。可另选 `--large-text`、`--rtl`、`--high-contrast` 和 `--animations`。从右往左需要窗口回报实际方向。官方 libadwaita 参照单独运行，禁止用原生窗口替代受管窗口。
- 临时桌面不继承真实服务总线、主题变量或个人文件路径。独立 keyfile 保存 GNOME 偏好，GTK 在无 XSettings 的环境另读临时 settings.ini。回放端只把数据、框架、布局、起始页及新快照路径传给样例。预览样式由适配器准备，普通桌面入口需要另做接管验收。
- 进入新显示后核对 X 服务器身份、有效输出范围、进程窗口、物理尺寸、插件映射与实际样式。GTK 3 另查事件模块，普通 GTK 4 与 libadwaita 分开，Kirigami 要求平台插件和 Quick 实际控件同时成功。系统高对比度下验收相应的 GTK 系统样式与 Qt 明确的无障碍处理原因。其他意外回退均失败。
- 仅发送 XTest 键鼠事件和窗口尺寸请求。无窗口管理器时分配顶层激活，完全离屏的普通顶层移回原点并记录移动，不调整内容和弹出层。弹窗按所属进程、实际窗口号和尺寸定位，按下前核对屏幕指针回读。Tab 逐次等待焦点，列表可连续经过同一容器中的不同子项。滚动稳定 550 毫秒后取样，读帧后再次核对偏移。定时帧从按下或释放动作完成计时，超过一个 60 Hz 刷新周期就记错过，不能用稍后的图片补位。
- `request.json` 固定计划，`data.json` 保留初值，`state.json` 是末次快照，`result.json` 保存原始状态、窗口、加载、构建摘要、事件与截图对应关系。每步先核对前提和实测后再保存。失败返回非零，保留已通过步骤、当时可读的状态、错误、`session.log` 及可取得的 `failed.png`。进程退出或卡死时可能没有失败帧。离线复核再次检查步骤、身份、预期、尺寸及原图完整性，不能替代现场的进程检查。
- `responseMs` 包括稳定等待，`captureMs` 只记录读帧耗时。两者用于定位时序问题。性能需另按[性能预算](../../../../docs/visual-roadmap.md#性能预算)采样。操作完成、几何和颜色合格、人工检查、盲测与常规入口生效分别记录。

在仓库根目录运行 `python3 -m unittest discover -s tests -p 'test_workspace_replay.py' -v`。独立测试窗口使用同名主窗和弹窗，实际发送点击、输入与 Escape，再分别取帧。未安装 Xvfb 工具时该项跳过，不能当成实窗结果。
