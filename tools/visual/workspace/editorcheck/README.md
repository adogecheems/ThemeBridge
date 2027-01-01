# 实窗编辑与智能拼音

本专项在真实窗口操作共享数据中的演示文档。使用[常规回放](../replay/README.md)的临时主目录、独立会话总线、Xvfb 身份检查、样例入口、加载断言、状态等待和原图采集。先准备七端所需的本树 `build/bundle` 和样例可执行文件。

```sh
tools/visual/workspace/widgets/build
tools/visual/workspace/quick/build
python3 -m tools.visual.workspace.editorcheck build/editor --min-memory-mib 1434 --limit 2
python3 -m tools.visual.workspace.editorcheck build/editor --resume --min-memory-mib 1434
python3 -m tools.visual.workspace.editorcheck build/editor --audit
```

- 每组启动一个新的隔离显示，串行运行。默认七端双布局，柔和、蓝色、默认明暗、1 倍、关闭动画。可用 `--framework gtk3`、`--layout classic`、`--scale 2` 缩小范围或改变倍率。`--check edit` 只检查常规业务，`--check ime` 只检查输入法，默认 `both` 在放弃修改后重新打开同一份文档再检查输入法。每轮使用本工作树 `build/` 下的新目录。
- 第一次生成 `plan.json` 和 `build.json`。`--limit` 限制本次新增进程组数，`--min-memory-mib` 逐组检查 Linux 可用内存，低于设定值就停在下一组之前。`--resume` 要求构建身份和工作区内容不变，只执行未启动组。重测失败项需另开目录。`--audit` 根据原计划离线重读原图、初值、状态和输入。返回 0 表示指定范围内所有组复核通过，1 表示参数、采集或复核错误，2 表示尚有未启动的组。
- `summary.json` 分开列出已观察、未执行和错误。每组下有 `request.json`、`data.json`、`state.json`、`result.json`、原始 PNG 与会话日志。结果包含实际插件、窗口进程和尺寸、各步输入、控件、业务值及原图摘要。出现错误时另存最后状态和可取得的失败帧。离线复核能检查记录之间的一致性，进程映射和总线归属在采集时核查。

## 判据

1. XTest 点击正文，Ctrl+Home 移到开头，逐键输入 `draft`。Shift+Home 选中这五个字符。核对正文全文、未保存标记和选区的起止位置。以 Unicode 码点计数的半开区间表示选区，无选区时两端都等于插入点。Qt Quick 另外保留原始 UTF-16 偏移。
2. 在共享小窗和宽窗之间切换，再点击实测侧栏中的控件展示页并返回编辑页。检查每次恢复后的正文和选区。切换图片、文档及文本时保留草稿。以预览控件可见区域内四种输入色的连续像素测量放大与恢复。放大到 125% 时每边允许 2 个物理像素的光栅舍入差，恢复原尺寸允许 1 个。纸张检查内容原文和白底黑字像素，版式与字形仍需另行评审。
   复核会同时比较键盘选取和查找命中前后的原图。只有同一个正文视口中，原正文背景出现连续可见的选区底色，才记录 `visuals.select` 和 `visuals.match` 的正文底色、选区色、实测像素数量和最长水平跨度。控件另行证明起止位置和焦点。图像读数无法推断预编辑内部光标。
3. 在查找框键入 `for` 并按回车，核对匹配区间。在替换框键入 `sync`，点击替换，核对完整正文。打开未保存提示并继续编辑，确认焦点返回正文，在末尾输入 `x`，再次关闭并放弃修改。沿用应用原有返回页，GTK 返回文件，Qt 返回传输。点击侧栏重新打开，检查原文和未修改状态。
4. 输入法检查额外需要本机已安装的 IBus、智能拼音、GTK 和 Qt 输入法模块。工具拒绝外部会话总线和既有 IBus 地址。验证当前 dbus-daemon 使用本轮临时配置文件，在临时运行目录启动新 ibus-daemon，逐次核对 Unix 套接字的进程号。先确认普通英文键盘，再切到 libpinyin，实测窗口进程加载输入法库。向正文送入 `nihao`，等待控件报告完整预编辑，逐次保留稳定后观察到的不同原文。只接受“你好”、`nihao`、`ni hao` 或 `ni'hao`，拒绝按键处理中间值。此时正文未改变、插入点为 0，发送空格前再次核对预编辑原文。记录的是控件中的预编辑文本和正文插入点，未读取候选列表和预编辑串内部光标。空格提交后预编辑清空，正文前增加“你好”，光标位置为 2。无预编辑、未加载模块、直接键入拼音、只发生控件级事件或无法提交均不能通过。保留引擎切换命令的退出码及警告，另行回读实际引擎。未覆盖 XIM、候选窗布局、其他输入法、真实登录或 Wayland。

专项测试为 `python3 -m unittest discover -s tests -p 'test_workspace_editorcheck.py' -v`。人工构造的反例不计入实窗报告。
