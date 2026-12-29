# 按清单补测实窗状态

在仓库根目录运行。准备与[常规回放](../replay/README.md)相同的本树引擎、样例二进制、Python 环境和 Xvfb 工具。仅 `run` 打开隔离的测试窗口，每批一个临时用户目录、一条独立总线、一个 Xvfb 和一个样例进程。样例只收到框架、布局、起始页、初值和快照路径这五个参数。所有操作限于样例的模拟数据。

## 规划、分批运行和复查

```sh
python3 -m tools.visual.workspace.exercise plan build/state-buttons \
    --framework gtk3 --layout modern --page controls --object action --object 'linked*'
python3 -m tools.visual.workspace.exercise run build/state-buttons --limit 1
python3 -m tools.visual.workspace.exercise audit build/state-buttons
```

也可直接给出 TB-148 或上次补测生成的 `coverage.json`。它应是包含 `framework`、`layout`、`page`、`object` 和 `missing` 的行数组。只读取这些字段筛选适用状态，保存来源文件摘要。旧图、旧结论和未列出的对象不会转入新报告。

```sh
python3 -m tools.visual.workspace.exercise plan build/state-gaps \
    --missing build/size-probe/coverage.json --batch-size 8
python3 -m tools.visual.workspace.exercise run build/state-gaps --limit 2
python3 -m tools.visual.workspace.exercise run build/state-gaps --limit 2
python3 -m tools.visual.workspace.exercise plan build/state-retry \
    --missing build/state-gaps/coverage.json --framework qt6 --layout classic \
    --object chooser --state dismiss --state refocus
```

若原始批次和计划都在，优先直接复查旧记录。以下命令读取原计划、原图与操作，重新判断缺项，并在独立目录生成重测计划。旧汇总不会被读取或覆盖。默认包含未执行、采集错误和缺测。只重测采集或复核错误时加 `--errors-only`。旧计划须与当前共享规范一致，兼容旧清单的筛选另用 `--missing`。每次只报告本次重测范围，不拼接不同版本的成功项。

```sh
python3 -m tools.visual.workspace.exercise retry build/state-gaps build/state-recheck --batch-size 2
python3 -m tools.visual.workspace.exercise run build/state-recheck --min-memory-mib 2458
python3 -m tools.visual.workspace.exercise audit build/state-recheck
```

- 不筛选时，按[共享清单](../spec/README.md)生成七端、双布局、六页及布局公共对象。公共对象用 `--page layout` 单独筛选，从传输页起步。页面筛选只包含该页对象。`--object` 可用通配符，`--object` 和 `--state` 都可重复。每批默认 8 个对象，可设为 1 至 24。批内共享操作历史，受前一步影响的目标可在新目录单独复跑。
- 默认受管柔和、蓝色、默认明暗、1 倍、关闭动画。可选 `--style`、`--accent`、`--scheme`、`--scale`、`--rtl` 和 `--animations`。每份计划只对应一种环境。高对比度、原生参照和大字体用常规回放另验。
- `plan` 必须使用本工作树 `build/` 下的新目录，生成 `plan.json`、`plan.sha256` 和待测清单。无匹配项、未知对象、重复对象和不适用状态会报错。`run` 的 `--limit` 只计算本次新运行批次，不设时串行运行所有剩余批次。`--min-memory-mib` 逐批检查 Linux 可用内存，低于门槛则暂停后续批次。已有目录保留，即使上次中断也不覆盖。重测需另建计划。
- 首次运行写入 `build.json`，续跑核对源码提交、工作区、核心库、引擎、规范、前端和适用的二进制摘要。每批独立记录身份。归档后可在兼容规范下用 `audit` 离线复核已保存的身份、加载和序列。离线检查无法重建当时的进程映射，也不能证明手工改写过的整套记录可信。
- `plan` 和 `retry` 成功返回 0。`run` 和 `audit` 返回 0 表示本计划状态都有证据，返回 2 表示仍有缺项（包括分批尚未执行），返回 1 表示参数、构建、采集或复查错误。查看 `index.html`、`summary.json` 和 `coverage.json`。每行 `results` 中的 `frames` 从零开始，对应本批 `result.json` 的帧数组，`evidence` 链接到状态原图。提示常态链接到悬停出现的帧，拖动链接到移动后的按住帧，其余链接到末帧。
- 每批的 `batches/编号/` 含请求、初值、状态、日志和结果。各帧保存窗口、控件、实测加载、X 焦点、指针与按住状态、实际操作和时间。同批相同像素的整窗原图只存一次，按 PNG 文件摘要命名。复查原图摘要、尺寸、非空画面和事件顺序。任一证据损坏则整批记采集错误，保留现场。运行或复核结束才重算汇总，长任务可按需分段。

## 覆盖如何判断

- 窗口和对象均使用实际坐标。输入要求在对象、裁剪区和窗口交集内命中原目标，回读指针。滚轮按当前可见行决定方向。悬停与按住要求目标有新的实测反馈，叠加态要求同一对象前后均选中。移出释放检查按住、移出、释放三步和按键回读，并比较业务值及选中状态。
- 拖动须有同一目标从实际按下、移动到释放的完整记录。允许其间插入未派发输入的被动观察帧，要求窗口、页面、按键和指针连续。只计移动前最后一帧到移动后出现的拖动状态、几何或数值变化。只按下时改变数值，随后移动无反馈的情况不算通过。
- 搜索选区和空结果分别输入 s 与 zzz，用全选、退格和任务列表重新出现核对原查询已清空，再继续同批其他对象。定位文件选择器取消按钮时，等待选择器及按钮都已可见。
- 文件夹实测双击时回读每次按下与释放的位置、按键和时点，打开照片目录须同时看到目录标识变化和湖畔文件行。若双击只选中原行，保持在主目录且原行仍持焦点时用真实回车重试，单独列入 `summary.json` 的 `directoryAttempts`。两个操作的证据都保留。已展开目录树中原本可见的复选框可以直接测。访问受限目录前通过面包屑回到主目录，核对错误码、提示对象和所在目录。
- GTK 3 悬停菜单按钮，GTK 4 与 libadwaita 悬停帮助按钮，Qt 四端悬停执行按钮。核实提示出现、移到原窗口只读框后提示消失，检查执行次数不变。GTK 与 Widgets 需要独立提示顶层的窗口号及原图。旧版 GTK 4 未登记帮助按钮或 Widgets 只报告父窗口时，记录为无法确认。Quick 和 Kirigami 可在原窗口显示。另测失活时再次悬停，不能从所在窗口的焦点变化推断提示自身失活。
- 常态、只读、禁用、选中、半选和加载通过可见对象的实际状态记录。失活通过第二个 X 窗口接收焦点，原窗口和控件都需报告失活。仅窗口失焦时保留控件缺项。
- 键盘焦点要求 Tab 实际到达并由目标报告焦点。保留经过的焦点名称，合并未命中待测对象的中间 Tab。六页共用侧栏标识时允许连续穿过各行。Tab 未到目标记为 `unreached`，仅经过目标而未单独取帧记为 `transit`，停在目标但控件反馈不足才记为 `no-feedback`。核对经过的帧可查 `tabFrames`，三类均为缺项。切回鼠标要求紧随该焦点的真实移动产生新悬停反馈。焦点轮廓是否消失需另看原图。弹层要求可见且活动，Escape 后原窗口、页面和触发控件重现，回焦另查触发控件是否接收焦点。
- 加载失败、配对超时、无权限和路径校验列在 `expectedErrors`。同时核对触发动作、业务反馈值和对应提示控件。采集异常另列 `errors`。入口或控件状态无法确认记为 `unconfirmed`，未出现的对象为 `invisible`，真实操作后缺少指定反馈为 `no-feedback`。禁用、裁剪、未执行及采集错误分别保留，均不计为已观察。
- 键盘遍历、滚动和动态展开均有上限。没有可定位入口的子菜单、气泡、内部编辑器、虚拟列表深处的行，或共用一个焦点标识的复合控件，可能仍需补充操作路径。某些控件初始已选中且没有报告常态，部分框架不报告悬停、失活或拖动。这些状态不从其他控件、其他框架或画面颜色推断。
- 补测记录反馈到达后的稳定快照，无指定过渡时点。按住时最多等待 900 毫秒的状态回报，收到后即采集，超时仍按实际状态判断。面包屑需等到主目录和目标入口重新出现。结果只说明此处实测到的状态，不能替代常规业务回放的定时采样、视觉评审、性能基线、盲测或普通桌面入口验收。

专项测试可用 `python3 -m unittest discover -s tests -p 'test_workspace_exercise*.py' -v`。合成测试记录只验证判断边界。
