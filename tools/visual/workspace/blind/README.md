# 七端框架盲测

按[看板的框架盲测规程](../../../../AGENTS.md#主题与框架盲测)准备同一主题变体的两组材料。现代自适应和传统专业分组乱序，每组七份。每份含整窗、一个局部和连续操作的逐步实窗画面。TB-148 只准备素材。两人两轮的人工判断从 TB-158 开始。主题辨认另行测试。

## 从真实回放准备一轮

在仓库根目录运行。第一项参数指向[统一回放](../replay/README.md)矩阵的 `cases` 目录，第二项须是新目录。默认取 `handoff/soft-blue-default-1x-sizes/run-1`，不会按成功结果另挑轮次补缺。可用 `--scenario`、`--condition` 和 `--run` 指定另一组，条件串按回放目录原名填写。原生参照和高对比度回退不能替代受管样本。

```sh
python3 -m tools.visual.workspace.blind prepare build/matrix/cases build/blind/one
python3 -m tools.visual.workspace.blind verify build/blind/one --cases build/matrix/cases
```

每组从明确的 14 个目录逐案调用回放的 `audit`，核对全部步骤、数据、进程、窗口、活动样式、原图哈希和尺寸。使用与采集时相同的 `spec/`。再对照请求、主题、字体、缩放、屏幕、构建指纹及操作次序。运行号重复、换图和少一端都会中止。不同端真实绘出相同图像时保留各自证据并登记相同哈希，不修改像素。尺寸不一致时仍能整理试用材料，不能判为通过。单案审计不能替代整轮矩阵验收。

| 场景 | 整窗 | 局部 | 连续操作片段 |
|---|---|---|---|
| handoff 现代 | open | keyboard 常规导航 | pointer、tab、edit |
| handoff 传统 | scroll | keyboard 常规导航 | cancel、narrow |
| settings | ready | horizontal 常规导航 | vertical、network、modify |
| transfer-actions | ready | select 第一行 | pause、resume、history |
| file-chooser | ready | grid 网格按钮 | list、choose、cancel |
| device-pair | ready | phone 手机 | expand、toggle、offline |
| edit-draft | image | focus 正文 | write、prompt、keep |
| button-states | ready | activate 操作按钮 | hover、press、release |

设置页专项用 `settings`。完整工作区按所需场景和变体分别准备，悬停、按住与移出释放看 `button-states`。默认 handoff 共 63 张图，一轮不覆盖所有控件和状态。片段按操作顺序展示，每帧固定停留 900 毫秒，允许暂停与逐帧查看。实际采集时间、相对起点、响应和截取耗时沿用回放的 `timestamp`、`elapsedMs`、`responseMs` 和 `captureMs`，仅保存在私有表。离散步骤不足以判断帧间过渡、速度或性能，须另采相应证据。

## 分发与记录

1. 组织者先检查实际画面和文件名。**只给评审者一份独立的 `public/` 副本**，外层目录用中性名称。网页直接离线打开 `index.html`，没有网络服务和外部资源。图片按随机名逐字节复制，禁止图片文本等多余数据块。局部通过 CSS 视口展示目标周围的 320 × 220 逻辑像素。现代组在页面上统一挡住标题侧上角 180 × 46 逻辑像素，原图仍在副本内。遮挡只防止观看中意外提示，无法抵御刻意查找源图。分发前需检查遮挡范围，特别是大字、双向布局和新内容。若出现名称、标识、文件名或遮挡目标控件等问题，停用该组，重新取样。
2. `private/answers.json` 及校验值由组织者留存，保留同一轮的原始 cases。表内含运行号、源目录、加载记录、步骤、窗口、计时、视口和图片哈希。`findings` 列出尺寸差异及同图来源。`verify` 不带 `--cases` 可在同版工具下离线复查页面、图片、私有表和多余文件。校验值用于发现意外更改，不能证明采集人的身份。
3. 两名未看过答案的评审者独立查看每一份的全部画面，记录判断范围、名称、画面、控件、状态和依据。可以选择“无法判断”，写明原因。具体框架名按七端常用名称填写，框架族填 GTK 或 Qt。发现泄漏要勾选并说明。两轮使用同一评审代号。每人每轮完成后导出一份 JSON，分别存放，避免同名覆盖。页面只在当前会话保留输入。完成两轮之前不得揭晓答案。

## 换样及复核

在保留初测的前提下，在独立的构建副本中仅更换 `spec/data.json` 中面向观察者的等价内容，重新采集同条件回放并从该副本执行以下命令。可换常规与网络项名称、文件和传输名、设备名、分类、偏好路径、编辑正文与纸张、展示页文字。保留筛选命中、任务结构和控件状态。换样必须能从所有取用画面中看出变化。若当前样例的某一画面没有可变内容，先补充样例数据及对应回放，再做该组复测。不能靠换目录、改图或调整清单降低标准。

```sh
python3 -m tools.visual.workspace.blind prepare build/second/cases build/blind/two \
  --previous build/blind/one
python3 -m tools.visual.workspace.blind verify build/blind/two --cases build/second/cases
python3 -m tools.visual.workspace.blind compare build/blind/one build/blind/two \
  build/blind/review build/records/a1.json build/records/b1.json \
  build/records/a2.json build/records/b2.json
```

复测检查等价数据结构、清单、环境、构建、两布局重新乱序、运行号和原图未重用。还须人工核实实际可见内容等价且未见过。错误、泄漏、自报演示、缺项、代号重复、整份判断雷同等会以退出码 1 中止，保持待验证。工具无法证明代号属于不同真人，程序生成记录不具验收效力。

`review/report.json` 按人逐条列出判断、正确识别的框架或族。即使具体版本猜错，仍核对是否认出同一框架族。两轮中控件、状态和原因相同且判断命中同一框架或族时列在 `repeated`，退出码 2，请复核原画面。其余两轮同族命中保留在 `needsReview`，人工比对同义线索。退出码 0 只表示已完成整理，程序不会自动判为通过。任何一人凭同一可核实线索反复认出框架或族即未通过。人数、内容、证据或遮挡不足时保留待验证。修复后重新换样复测。
