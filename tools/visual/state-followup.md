# 独立输入程序复测

补测器在按下后换窗、移入圆角或键盘滚动后丢失目标时，保留原始失败，在同一冻结样例和构建上补发真实操作。此入口只选用另一组输入路径。每批沿用受测树的隔离目录、会话、窗口、加载校验、截图、原始动作记录和[原判据](workspace/exercise/README.md)。不会更改样例、伪造状态或放宽超时标准。

在受测仓库根目录执行。先从原图和原始操作复算缺项，再重测。驱动可以来自独立工作树，脚本用绝对路径指定，所有样例模块取自当前受测工作树。每个目录只能用于一份计划。不要用常规运行入口续跑独立输入程序的目录。

```sh
driver="$PWD/tools/visual/state_followup.py"
python3 -m tools.visual.workspace.exercise retry build/state-original build/state-dialogs --errors-only --batch-size 4
python3 -I -B "$driver" build/state-dialogs --min-memory-mib 1600
python3 -I -B "$driver" build/state-dialogs --audit
```

逐行重测悬停时同时检查选中态，避免 Tab 将已滚到的行带离视口。需要键盘证据时另跑焦点计划。裁剪、失焦、按下未反馈、控件无响应等都单列，不能从行被选中推断鼠标悬停。

```sh
python3 -m tools.visual.workspace.exercise plan build/state-rows --framework gtk3 --page transfers \
    --object 'row.*' --state hover --state selected-hover --batch-size 12
python3 -I -B "$driver" build/state-rows
```

- 按下和实际移出前各核对一次活动窗口。触发登记的弹层时原位释放。仅在弹层仍可见时用 Escape 关闭，核对原窗口、原页面和原控件。原控件没有完成移出释放时保留缺项。未登记的窗口或错误的返回目标按失败处理。
- 优先使用窗口边缘中点避开透明圆角。行间移动取其他可见行的实际命中点。重新滚动后仍找不到目标时停止该项。所有指针移动都由 X 服务器回读位置和目标窗口。
- 菜单项先测操作，后通过另一个真实窗口取走焦点。若菜单随之关闭，必须回到原窗口。不能据此判定菜单内对象的失活样式已出现。
- 首次执行在计划旁保存输入脚本原文与 `controller.json`，记录脚本和计划的 SHA-256。每个完成批次都保留该身份。续跑需同一驱动、计划和受测版本，已有批次不覆盖。离线复查使用可信来源且摘要一致的原驱动，切勿直接执行未知来源的归档脚本。结果码 0 表示全部状态有证据，2 表示仍有缺项，1 表示执行或复核错误。控制器归档补充了原始来源信息，不能作为第三方签名使用。

### 设备展开与菜单补测

设备列表依次选到离线平板后，展开项会禁用或消失。单独运行展开项，从默认的已配对手机开始，核对真实选中、按下、移出和释放。菜单入口也单独运行，避免一个弹层影响下一个目标。

```sh
python3 -m tools.visual.workspace.exercise plan build/device-expand --page devices --object expand --batch-size 1
python3 -m tools.visual.workspace.exercise plan build/menu-triggers --page controls --object submenuTrigger --object infoTrigger --batch-size 1
python3 -m tools.visual.workspace.exercise plan build/menu-focus --object protocolMenu --object menuPopup --state focused --batch-size 1
for folder in build/device-expand build/menu-triggers build/menu-focus; do
    python3 -I -B "$driver" "$folder" || test "$?" = 2 || break
done
```

单独核对能直接打开的对话框、菜单和抽屉时，每批只选一个对象的 `focused`。以下示例覆盖两种布局的颜色、字体、路径和文件选择器、未保存提示、右键菜单，以及传统布局的设置窗口和溢出菜单、现代布局的抽屉。

```sh
python3 -m tools.visual.workspace.exercise plan build/dialog-focus --state focused --batch-size 1 \
    --object colorDialog --object fontDialog --object pathDialog --object settingsDialog \
    --object chooser --object unsaved --object context --object menu --object drawer
python3 -I -B "$driver" build/dialog-focus
```

补测器按登记入口操作。抽屉按钮不可见时先收窄，未保存提示须先确认正文已修改。弹层可见且活动后才开始 Tab 遍历。弹层仍在原窗口和页面时用 Escape 退出，再核对打开前的窗口、页面和入口。关闭与回焦另用原计划复核，保留打开和 Escape 的连续帧。

只有 Tab 前后焦点从其他对象转到目标，且同窗同页的目标报告聚焦状态，才算观察到焦点。打开即持焦点且始终未变、仅子项持焦点或框架未报告焦点均保留缺项。Tab 期间顶层窗口改变，原采集器会报错。嵌套的 `submenu` 和 `popover` 沿用各自的悬停或点击入口，未登记的内部控件不能定向操作。若退出子菜单也关闭上级菜单，原入口已不可见，保留失败记录。

对于初始禁用的暂停、继续和撤销按钮，单目标键盘计划先选择一条传输，再执行必要的暂停或移动，确认按钮可用后才用 Tab 遍历。若鼠标原本位于按钮上，先移开。只要求按键焦点或切回鼠标时使用这条路径，不从按钮已启用推断焦点。组合计划继续保留初始状态和原有操作顺序。

在长表中从相邻行移入时，优先将指针移到该行可见的进度条，避免文件名提示遮住待测行。待测行本身仍使用实测命中点。子菜单连同父菜单一起关闭时，须以原打开操作、页面、窗口和按钮焦点确认已经返回。原位释放不计为移出释放。

单独复查编辑页的替换按钮时，初始禁用帧仍然保留。如果查找框为空且正文包含小写 f，先点击查找框，确认仍在原窗口，再键入 f。只有查找框回读该字符、正文未变且按钮已启用，才继续核对 Tab、切回鼠标、悬停、按下和移出释放。按钮本来可用时不改查找条件。失活、组合计划和初始状态的判定仍按原路径执行。

文件单击选中与同位置单独按住之间保留至少 800 毫秒。之前在 229 和 436 毫秒后再次按下时，GTK 3 打开了文档或子目录。实测仍须核对同一窗口、页面、原目标与移出后释放。专门用来进入子目录的双击不改变两次点击间隔。

现代布局收窄后，等待抽屉入口或第一行实际可见。进入详情时沿用 `panels` 连续操作的激活方式，GTK 3、Quick 和 Kirigami 单击，普通 GTK 4、libadwaita 和两版 Widgets 双击。只有同一窄窗仍选中第一行、列表已隐藏、详情和返回按钮可见时，才操作返回按钮。

抽屉的单项键盘计划等待窗口可交互，展开 450 毫秒后才开始检查。抽屉在同一窗口的矩形和裁剪范围需连续稳定 100 毫秒。隐藏、失活或换窗后重新计时，仍使用原来的三秒超时和取图前后快照一致性检查。展开成功不代表 Tab 已抵达。

### 用 IceWM 复测 GTK 窗口失活

无窗口管理器的 Xvfb 可以把 X 焦点交给另一个窗口。在当前 GTK 3、GTK 4 和 libadwaita 样本中，应用随后报告窗口失活，控件仍未报告 BACKDROP。需要对照时，另建只含上述三端、每个对象仅有 `inactive` 的计划。默认入口继续按原方式运行。只给采集和续跑显式传入已核实来源的 IceWM 可执行文件绝对路径。离线复核只读取记录，无需安装或启动 IceWM。

```sh
driver="$PWD/tools/visual/state_followup.py"
wm="$(command -v icewm)"
python3 -m tools.visual.workspace.exercise plan build/gtk-inactive \
    --framework gtk4 --layout classic --page preferences --object cancel --state inactive
python3 -I -B "$driver" build/gtk-inactive --icewm "$wm"
python3 -I -B "$driver" build/gtk-inactive --audit
```

每批在单独的临时用户目录、私有总线和已核实进程的 Xvfb 中运行。驱动核对 IceWM 进程文件、EWMH 支持窗、名称、进程号和焦点能力，关闭任务栏，限制附属程序的搜索路径。由窗口管理器处理顶层焦点。驱动在当前页面创建另一个窗口接收焦点，核实其外框未覆盖目标客户区，再销毁接收窗并等待原客户窗恢复。除下述传输列表外，只检查当前页可见对象，不自动展开弹层。不可见、未执行、未报告失活状态等缺项沿用原判。原有无窗口管理器的批次应单独保留。

传输页可将同一行或相邻两行的 `row.tNN` 和 `progress.tNN` 单独编为一批，最多四个对象。若有目标初始不可见，先用真实滚轮在 `list` 内定位，再移交焦点。每个滚动帧的 `wheel` 记录各次按下和释放时的指针位置、命中父链、焦点、按键和时刻。复查会核对步数和偏移方向，要求全部目标从失活前一帧到恢复帧同时在列表可见范围内。未抵达或越过目标后无法同时定位时保留错误。列表、行和进度条各自取证，父容器的 BACKDROP 不计入子项。旧版无滚动记录仍按原动作序列复核。

- `controller.json` 仍为版本 1，输入脚本按原方式归档。额外的 `wm.json` 绑定计划摘要、驱动摘要、IceWM 绝对路径、可执行文件摘要和首选项。续跑必须显式指定相同路径与文件。驱动不执行证据中提供的程序。
- 完整批次的 `result.json` 在顶层追加 `windowManager`，包含配置副本、实际运行的管理器身份、私有显示号和与原帧对齐的 `frames`。每帧记录客户窗及其进程、XGetInputFocus 实际读数、两条 X 窗口父链、EWMH 活动客户窗、焦点标记和原取图时间。父链从自身起，止于根窗口之前。键盘焦点可以落在客户窗的子窗，不能仅凭两个 XID 不同判定失活。失活要求焦点在独立接收窗的父链内，恢复要求原客户窗、实际焦点 XID 和父链同时回到原值。
- 复核时使用受信任且摘要一致的独立驱动。完整结果和 `wm.json` 缺少任一侧的管理器证据即拒绝，失败批次保留现场。普通补测入口不会交叉核对这组额外记录，请勿用它续跑或验收 IceWM 批次。记录用于追溯，不提供第三方签名。
