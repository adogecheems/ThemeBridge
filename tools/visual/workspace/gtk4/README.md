# GTK 4 与 libadwaita 综合样例

入口 `run` 是可执行的 Python 3 脚本，不需要额外编译。两端都需要 PyGObject、GTK 4、GdkX11、GdkPixbuf 和 Pango。只在 `--framework libadwaita` 时加载 Adw 1，并使用 AdwWindow、分区标题栏、表单行与展开行。普通端只用 GTK。两个进程读取同一份[共享数据](../spec/README.md)，不读取回放场景或预期结果。

## 启动和自测

在仓库根目录运行以下专项测试。图形测试依赖 Xvfb、xvfb-run、xauth、dbus-run-session、XTest 和 Python cairo，在临时目录和私有总线中执行。缺少图形工具导致的跳过需单列。

```sh
python3 -m unittest discover -s tests -p 'test_workspace_gtk4.py' -v
```

手动检查时先按共享协议准备独立的显示、用户目录、总线和 GSettings，再在隔离会话内启动。每轮使用新的状态路径。可设置 `THEMEBRIDGE_WORKSPACE_RTL=1` 切换到从右向左。

```sh
mkdir -p build
out=$(mktemp -d "$PWD/build/gtk4-workspace-XXXXXXXX")
base=tools/visual/workspace
cp "$base/spec/data.json" "$out/data.json"
"$base/gtk4/run" --framework gtk4 --layout modern --page transfers \
    --data "$out/data.json" --state "$out/state.json"
```

合入 TB-175 后，使用独立回放工具和本树构建的 `build/bundle` 验证受管端与官方参照。给普通 GTK 4 的临时主题和给 libadwaita 的临时叠加均由回放环境准备。原生参照使用新的进程与临时配置，必须确认实际加载 libadwaita 且无叠加标记。对照结果单列。

```sh
python3 -m tools.visual.workspace.replay --framework gtk4 --layout classic \
    --scenario handoff --output build/replay/gtk4-classic
python3 -m tools.visual.workspace.replay --framework libadwaita --layout modern \
    --scenario settings --output build/replay/adw-managed
python3 -m tools.visual.workspace.replay --framework libadwaita --layout modern \
    --native --scenario settings --output build/replay/adw-native
```

## 手动操作补充

- 传输页点击表头排序，拖动名称列尾端调宽。双击行或按回车进入窄窗详情。右击单元格内容可移动选区，撤销恢复原分类。传统布局可展开分类树、拖动上下分隔条，用溢出菜单切页。现代布局收窄后用左上角按钮打开导航，Escape 关闭。
- 文件页双击目录和文件，右击或按 F2 重命名，回车提交，Escape 取消。可拖到目录或主目录面包屑。缩短窗口高度至内容超出视口后检查滚动条。选择器使用临时样本目录，业务层只记录所选名称。移动、编辑和重命名仅修改内存副本，不改选择器中的初始样本。
- 设备页通过侧栏切换设备。展开设备操作后可独立切换共享、发送。新设备的第一次配对按数据超时，切换设备不会将结果写到其他设备。
- 首选项两种导航同步选中。网络分区从水平导航按 Tab 进入通知。路径为空会阻止应用。取消恢复已提交值并返回传输页，单纯切页保留草稿。
- 编辑页在原图、纸张和文本间切换。图片按最近邻放大，纸张原色只作用于文档段落。查找框按回车定位下一处，替换修改选中匹配。文本视图使用 GTK 输入法与原生选区。关闭有修改的文档时可继续或放弃。
- 控件页悬停帮助按钮看工具提示，点击打开弹层。操作菜单含二级菜单，可逐级按 Escape 退出。加载先显示旋转指示器，再模拟失败。

## 观测边界

`window` 记录当前操作表面的 XID、PID、逻辑尺寸、倍率和原生表面的坐标变换。弹层和独立对话框切换到各自的坐标系。控件框来自 GTK 分配，裁剪考虑滚动视口和隐藏溢出的祖先。图文导航记录子控件框和 Pango 首行基线。`focusVisible` 取 GTK 的焦点可见性，实际焦点四边、圆角和色值需另测原图。列宽手柄与名称表头共享 GTK 标题控件，`columnGrip.hit` 指向实际列尾，`rect` 记录标题分配，不代表手柄宽度。标题、表格行、分隔条和下拉弹窗的定位依赖 GTK 内部子控件结构，升级后须重测。

`load` 记录实际版本、主题名、方向、窗口类型和样式颜色标记。`scroll` 为列表顶部逻辑偏移，取整方式与重排后的逻辑像素对齐，`scrollRaw` 保留 GTK 原始调整值。自动场景不包括全部人工状态、输入法、无障碍和性能检查。样例运行结果与普通入口接管证据分别记录。
