# 七端框架盲测

按[看板的框架盲测规程](../../../../AGENTS.md#主题与框架盲测)准备同一主题变体的两组材料。现代自适应和传统专业分组乱序，每组七份。每份含整窗、一个局部和连续操作的逐步实窗画面。TB-148 只准备素材。两人两轮的人工判断从 TB-158 开始。主题辨认另行测试。

## 从真实回放准备一轮

在仓库根目录运行。选用[统一回放](../replay/README.md)矩阵的 `cases/`，上一级须有原始 `plan.json` 和 `build.json`。使用采集时的 `spec/`。下例假设联合采集根目录为 `build/TB-148/joint`，输出目录须为新目录。命令只读回放，准备两种布局各七份的 `handoff` 样本。

```sh
cases=build/TB-148/joint/matrix/cases
output=build/TB-148/blind/one
python3 -m tools.visual.workspace.blind prepare "$cases" "$output" --latest
python3 -m tools.visual.workspace.blind verify "$output" --cases "$cases"
```

默认场景与条件为 `handoff/soft-blue-default-1x-sizes`。可用 `--scenario settings` 准备首选项专项，用 `--condition` 指定目录中的完整条件串。原生参照和高对比度回退不能替代受管样本。

- `--latest` 按 14 组分别取整数编号最大的 `run-N`。缺少一端、末次失败、未结束、原图变更或存在同次或更新的失败标记，整轮都中止。不会从较早的成功运行中补图。
- `--run N` 固定取每组的第 N 次，不与 `--latest` 同用。省略两项时沿用第 1 次。固定轮次适合复查指定历史记录。
- 工具从筛选条件重建计划，逐组调用 `verify_case` 与 `audit`，核查全部步骤、数据、进程、窗口、活动样式、原图摘要和尺寸。逐端对照矩阵构建、主题、字体、缩放、屏幕和操作次序。普通 GTK 4 与 libadwaita 共用源码，Qt 5 和 Qt 6 Widgets 共用源码但分别核对各自的程序，Quick 与 Kirigami 还须共用同一个宿主程序。
- `verify --cases` 重新选轮和审计，对照计划与构建文件摘要、所选运行、原始记录和图片。在 `--latest` 模式下，即使新增的末轮也成功，旧包也会报告来源变化。应保留旧包并另建一轮。本组核验不能替代整轮矩阵验收。

| 场景 | 整窗 | 局部 | 连续操作片段 |
|---|---|---|---|
| handoff 现代 | open | keyboard 常规导航 | pointer、tab、edit |
| handoff 传统 | scroll | keyboard 常规导航 | cancel、narrow |
| settings | ready | horizontal 常规导航 | vertical、network、modify |
| transfer-actions | ready | select 第一行 | pause、resume、history |
| file-chooser | 仅私下核查 | 选择器可能显示真实路径 | 禁止出包 |
| device-pair | ready | phone 手机 | expand、toggle、offline |
| edit-draft | image | focus 正文 | write、prompt、keep |
| button-states | ready | activate 操作按钮 | hover、press、release |

设置页专项用 `settings`。完整工作区按所需场景和变体分别准备，悬停、按住与移出释放看 `button-states`。默认 handoff 共 63 张图，一轮不覆盖所有控件和状态。片段按操作顺序展示，每帧固定停留 900 毫秒，允许暂停与逐帧查看。实际采集时间、相对起点、响应和截取耗时沿用回放的 `timestamp`、`elapsedMs`、`responseMs` 和 `captureMs`，仅保存在私有表。离散步骤不足以判断帧间过渡、速度或性能，须另采相应证据。

## 用个人主题复核七端

采集前指定同一份个人定义和变体。每次回放独立导入，计划保留完整定义，构建记录分别固定源定义和解析结果的摘要。续跑和离线复核沿用原目录的计划。只分发最后生成的 `public/`，保留含主题信息的计划和原始记录供维护者复核。

```sh
python3 -m tools.visual.workspace --scenario handoff --sizes --jobs 1 \
    --import-theme tools/takeover/harbor.tbtheme --import-variant dawn --output build/harbor-workspace
python3 -m tools.visual.workspace --audit build/harbor-workspace
python3 -m tools.visual.workspace.blind prepare build/harbor-workspace/cases build/harbor-blind \
    --scenario handoff --condition user-harbor-dawn-blue-default-1x-sizes --latest
python3 -m tools.visual.workspace.blind verify build/harbor-blind --cases build/harbor-workspace/cases
```

可用 `--matrix core` 和 `--matrix journeys` 分别复查主要场景与连续操作。个人定义不与内置变体、独立导航覆盖或原生参照混用。采集通过只说明完成了计划内操作，侧栏颜色、导航尺寸、焦点和盲测结果仍需分别核查。

## 分发与记录

1. 组织者先逐张看图，检查标题、路径、标识和文件名。**只给评审者一份独立的 `public/` 副本**，外层目录用中性名称。网页直接离线打开 `index.html`，没有网络服务和外部资源。局部通过视口展示目标周围的 320 × 220 逻辑像素。现代布局每张公开 PNG 在标题侧上角固化 180 × 46 逻辑像素的遮罩，通常位于左上角，右向左布局位于右上角。核查遮罩内为固定色，外部像素逐一不变，传统布局逐字节保留原图。文件名随机，禁止多余的图片元数据。大字号标题可能超出遮罩，拒绝出包。共享内容含已知身份提示、路径或遮罩与取样控件相交也会中止。程序无法识别画面中的任意文字或图标，发现泄漏或遮住控件须停用该组并重新取样。
2. 组织者保留同轮原始矩阵及 `private/`。原图存于 `originals/`，与公开图片同名。`answers.json` 第 2 版保留构建、运行号、源目录、加载记录、步骤、窗口、计时、视口和两套图像摘要。`findings` 列出尺寸差异及同图来源。尺寸不一致可用于排查，不能判为通过。省略 `--cases` 可在同版工具下离线核查页面、图片、私有表和多余文件。校验值用于发现意外更改，不能证明采集人身份。第 1 版公开图片仍含未遮挡的原始内容，禁止分发，请从原矩阵重建。
3. 两名未看过答案的评审者独立查看每一份的全部画面，记录判断范围、名称、画面、控件、状态和依据。可以选择“无法判断”，写明原因。具体框架名按七端常用名称填写，框架族填 GTK 或 Qt。发现泄漏要勾选并说明。两轮使用同一评审代号。每人每轮完成后导出一份 JSON，分别存放，避免同名覆盖。页面只在当前会话保留输入。完成两轮之前不得揭晓答案。

## 换样及复核

在保留初测的前提下，在独立的构建副本中仅更换 `spec/data.json` 中面向观察者的等价内容，重新采集同条件回放并从该副本执行以下命令。可换常规与网络项名称、文件和传输名、设备名、分类、偏好路径、编辑正文与纸张、展示页文字。保留筛选命中、任务结构和控件状态。换样必须能从所有取用画面中看出变化。若当前样例的某一画面没有可变内容，先补充样例数据及对应回放，再做该组复测。不能靠换目录、改图或调整清单降低标准。

```sh
python3 -m tools.visual.workspace.blind prepare build/second/cases build/blind/two \
  --latest --previous build/TB-148/blind/one
python3 -m tools.visual.workspace.blind verify build/blind/two --cases build/second/cases
python3 -m tools.visual.workspace.blind compare build/TB-148/blind/one build/blind/two \
  build/blind/review build/records/a1.json build/records/b1.json \
  build/records/a2.json build/records/b2.json
```

复测检查等价数据结构、清单、环境、构建、两布局重新乱序、运行号和原图未重用。还须人工核实实际可见内容等价且未见过。错误、泄漏、自报演示、缺项、代号重复、整份判断雷同等会以退出码 1 中止，保持待验证。工具无法证明代号属于不同真人，程序生成记录不具验收效力。

`review/report.json` 按人逐条列出判断、正确识别的框架或族。即使具体版本猜错，仍核对是否认出同一框架族。两轮中控件、状态和原因相同且判断命中同一框架或族时列在 `repeated`，退出码 2，请复核原画面。其余两轮同族命中保留在 `needsReview`，人工比对同义线索。退出码 0 只表示已完成整理，程序不会自动判为通过。任何一人凭同一可核实线索反复认出框架或族即未通过。人数、内容、证据或遮挡不足时保留待验证。修复后重新换样复测。

## 设置页的独立主题定义

采集前以 `--scenario settings --settings-variant standard` 或 `--scenario settings --settings-variant wide` 固定一种定义。两种定义各用独立目录。同一轮的七端都要核实导航、表单、宿主和插件摘要。两种定义不混合计数。示例命令在仓库根目录执行。

```sh
python3 -m tools.visual.workspace --scenario settings --settings-variant standard --output build/settings-standard
python3 -m tools.visual.workspace.blind prepare build/settings-standard/cases build/first-standard --scenario settings --condition soft-blue-default-1x --latest
python3 -m tools.visual.workspace.blind verify build/first-standard --cases build/settings-standard/cases
```

换用等价内容时，从相同提交和构建另取一份工作区，仅修改展示数据。用同一筛选条件重新采集，准备时指定初测目录 `--previous`，两轮分别复核原图。缺少采集前的计划、构建指纹或独立评审记录时，保留待验证状态。
