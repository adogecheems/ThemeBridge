# 传输与设备管理中心协议 1

[数据](data.json)只含初值。[清单](manifest.json)定义页面、布局、对象、适用状态、分步操作、预期、环境和证据字段。七端共用同一份输入，回放端独立判断。修改协议时同步更新两个文件的版本、读写样本、校验器、各端和测试。

在仓库根目录可直接运行以下检查。它们只检查格式和样本，不启动桌面，也不计入实窗覆盖率。

```sh
spec=tools/visual/workspace/spec
python3 "$spec/validate.py" --plan
python3 "$spec/validate.py" --state "$spec/ready.json" --scenario handoff
python3 "$spec/validate.py" --state "$spec/multi.json" --scenario handoff --step multi
# 以下两条应返回非零，分别为错步骤和样例报错
python3 "$spec/validate.py" --state "$spec/ready.json" --scenario handoff --step multi
python3 "$spec/validate.py" --state "$spec/error.json"
python3 -m unittest discover -s tests -p test_workspace_spec.py -v
```

## 启动和重置

各实现目录提供可执行文件 `run`，保留相同的五个参数。统一入口另选场景和输出目录，启动样例时只传起始页。每次启动新进程，从数据文件创建内存副本。更改、配对、文件操作和错误均在临时环境模拟，绝不读写个人文件或发起真实连接。文件选择器使用此轮临时用户目录内的样本。不同运行放在不同的隔离显示、会话总线、用户目录与 GSettings 中。

```sh
# 实现组接入后的示例。在隔离会话内执行
base="$PWD/tools/visual/workspace"
mkdir -p build
out="$(mktemp -d "$PWD/build/workspace-XXXXXXXX")"
cp "$base/spec/data.json" "$out/data.json"
"$base/gtk3/run" --framework gtk3 --layout modern --page transfers \
  --data "$out/data.json" --state "$out/state.json"
```

| 目录 | 可用的 `--framework` |
|---|---|
| gtk3 | gtk3 |
| gtk4 | gtk4、libadwaita |
| widgets | qt5、qt6 |
| quick | quick、kirigami |

`--layout` 为 modern 或 classic，`--page` 为 transfers、files、devices、preferences、editor、controls。现代布局使用分区标题栏、侧栏和详情，收窄时折叠为抽屉和逐页导航。传统布局使用菜单栏、工具栏、分类树、多列表格、可拖动分隔条、详情标签和状态栏，收窄时可折叠面板。首选项在传统布局中为独立对话框。两种布局都要提供水平图文导航和上图下文导航。不得用样例边距、固定行高或代画来弥补引擎差异。

## 就绪、状态查询和报错

- 仅样例进程写 `--state`。完成首帧布局且可操作时写入 [ready.json](ready.json) 格式，后续事件、焦点、布局、滚动和定时变化后持续更新。每次写完整 UTF-8 JSON，`seq` 从 1 起严格递增。用同目录临时文件写完关闭再原子替换。Python 可调用 `validate.write_state(path, state)`，C++ 可用 QSaveFile，QML 通过宿主写入。
- 回放只读快照。启动使用新路径，文件尚未出现表示未就绪。发现版本不符、序号倒退、进程提前退出、身份不符、非法格式和超时均应保存现场并报错。初始化或运行失败时尽可能写入 [error.json](error.json) 格式，向标准错误说明原因并非零退出。正常关窗退出为 0。三个随附快照均为人工示例。
- `framework`、`layout` 是实际运行的实现与布局，`page` 为当前业务页。`active`、`focus`、`window` 和 `objects` 取当前操作窗口的实测结果。打开独立首选项时切到 preferences，文件选择器仍属 files。弹窗应切换到相应窗口坐标系。动态 `window.title` 可变，回放需结合进程和实际活动窗口定位，不能仅按标题找窗口。
- `window.width/height` 为客户区逻辑尺寸，`scale` 为实际倍率。`objects` 只列当前可见对象。每项含 `rect: [x,y,width,height]` 和非空 `states` 数组。可选 `clip`、`icon`、`text`、`focusRect` 使用相同格式，`baseline` 为基线纵坐标，`hit` 为可操作的内部点 [x,y]，均相对当前窗口客户区左上角，以逻辑像素计。读不到的字段省略，在证据中另记原因或实测方法。取样不允许用设计值补齐。
- `focus` 为持有实际焦点的已报告对象标识，未持有或无法识别时为 null。适用状态见 `profiles`。状态可叠加，如 `["selected","hover"]`，`selected-hover` 与 `selected-pressed` 表示需检查的组合。移出释放、回焦和键鼠切换需要记录连续操作。控件的焦点几何与实际渲染须另行量取。
- `values` 只保存实际业务值。只有本步涉及的字段必须可读，字段名与类型见 `validate.VALUES`。记录标识取自数据的 id，不随顺序变化。传输行、进度、分类、文件、勾选框及设备分别使用 row.t01、progress.t01、category.work、file.notes、fileCheck.notes、device.phone 形式。文件树以 home 为根。时间、超时、图标、错误、文档纸张、图片像素和控件初值均来自数据。图片按行从上至下读取色块，单次放大增加 25 个百分点。

## 场景和等待条件

`validate.load_manifest()` 校验清单和同目录数据，按记录标识展开对象与检查中的星号。页面对象与 `layouts[layout]` 合并后得到可定位范围。`profiles` 给出控件状态清单，`checks` 和 `layoutChecks` 给出逐组核查内容，`scenarios` 为自动回放路径。每次从 start 启动，先验证 before。每步输入前核对上一步结果、对象仍然可操作且未被遮挡。输入后等待 expect 和 sample 全部满足。缺图、漏操作、未测状态或未勾选的人工检查均不得计为通过。

```python
from tools.visual.workspace.spec import validate

spec = validate.load_manifest()
scenario = spec["scenarios"]["handoff"]
state = validate.read_json("tools/visual/workspace/spec/multi.json")
validate.validate_state(state, spec)
step = next(item for item in scenario["steps"] if item["id"] == "multi")
assert validate.matches(state, step["expect"], history={}, sample=step["sample"])
```

| 操作 | 真实输入与等待方式 |
|---|---|
| click、double-click、ctrl-click、right-click | 移到可命中点，单击、双击、按住 Ctrl 单击或右击。没有 hit 时用可见矩形中心 |
| hover、press、release-at | 移入，按下左键保持，移到另一对象再抬起。atMs 相对输入时刻，先验证目标状态再在该时点取样，错过时点记失败 |
| type、key、tab-to | 目标有焦点才输入文本或指定按键。tab-to 至少发送一次 Tab，再逐次等待实际焦点，循环或超时记失败。不能通过接口直设焦点 |
| scroll、resize、wait | 指针移入目标再滚轮滚动，ticks 正数向下。按 data.window 的尺寸改变窗口。wait 等待定时变化，不改业务状态 |

`validate.matches(state, expect, history, sample)` 要求状态为 ready、窗口活动、页面正确、sample 对象可见、absent 对象不可见，按指定的焦点、状态子集及业务值逐项核对。`history[step["id"]]` 保存已通过步骤的完整实测状态。滚动值使用列表顶部起算的逻辑偏移，gt 表示严格大于，same 引用先前步骤同一字段。必须等滚动停止后再记录。命令行用 `--history` 传入该字典的 JSON 文件。窗口大小、进程身份、真实事件、时点和插件加载由回放程序另外核对。

首轮先用宽窗执行 handoff。搜索按名称忽略大小写匹配，selected 按原始数据次序保存。点击网络导航后 section 为 network，再按一次 Tab 进入通知复选框。notify 是已提交值，draftNotify 是草稿。取消时放弃草稿，返回传输页并回焦 preferences。应用后也返回传输页。窗口宽度小于 breakpoint 时 narrow 为真。收窄后再展开，筛选、选区与滚动位置应保持。滚动中不把暂时离开视口的行当作取消选中。

## 证据与范围

每步按清单 evidence 记录运行标识、构建、框架、布局、当前页、场景、步骤、时间戳、实际加载证据、原始状态、当前窗口物理原点、物理尺寸和原图路径。记录主题、变体、字体、缩放、方向、渲染器和版本。性能另按[路线图](../../../../docs/visual-roadmap.md#性能预算)独立采样。先按 environment 列出计划，对每个组合分别记录实测、缺测、误操作、回退和视觉偏差。自动场景只覆盖部分交互，完整状态、不同窗口和特殊环境仍应按清单逐项核对。
