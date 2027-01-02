# 主题接管的同版联合验收

本计划供 TB-185 与迭代 12 的 TB-165 复测。按[接管标准](../AGENTS.md#主题接管可靠性验收)逐一回答用户从普通入口打开的窗口能否使用所选变体，退出并重开后是否一致，撤销后是否回到原有选择。计划与原始记录独立核对。单独启动程序、生成登录文件、配置就绪、进程映射插件或独立探针成功都不能证明实际生效。

## 准备

1. 提交本轮受测程序与工具，固定 Git 提交。合入 TB-189 的会话工具、TB-200 的部署改动和待测引擎后，按[构建说明](../tools/BUILD.md)在联合工作树构建完整七端，保留原目录。正式复测还需支持 `apps` 模式的 TB-201 和 TB-202，以及 TB-203 的附加应用工具。尚未合入的模式不能计为通过。
2. 准备[普通入口工具](../tools/takeover/README.md)的 Xvfb、bwrap、私有总线、QtAdwaita 只读目录和系统应用。先在离线环境保存应用和系统版本。每次采集使用临时用户，禁止在真实桌面切换主题、改写登录脚本或强制结束应用。
3. 由维护者安排可信的一次性 KVM 夹具。使用 TB-189 的本地专用模板和断网的 GDM 账号。宿主只运行下列顶层命令，不直接执行客体程序。不可运行未知来源的镜像。
4. 在项目根目录执行。第一次 `--run` 传入 `build/` 下尚未创建的目录。后续组和原场景复测使用同一路径。只有明确给出的组会执行。下例中的 `--fixture` 是预先准备好的本地夹具目录。

```sh
python3 -m tools.takeover.acceptance --plan
python3 tools/build.py --check --kirigami on
python3 -m tools.takeover.acceptance --run build/TB-185/joint --groups checks
python3 -m tools.takeover.acceptance --run build/TB-185/joint --groups clean existing
python3 -m tools.takeover.acceptance --run build/TB-185/joint --groups override combined --qtadwaita "$HOME/.local/share/QtAdwaita"
python3 -m tools.takeover.acceptance --run build/TB-185/joint --groups faults
python3 -m tools.takeover.acceptance --run build/TB-185/joint --groups additional-clean additional-existing
python3 -m tools.takeover.acceptance --run build/TB-185/joint --groups full rapid --fixture build/TB-189/fixture
python3 -m tools.takeover.acceptance --run build/TB-185/joint --groups apps --fixture build/TB-189/fixture
python3 -m tools.takeover.acceptance --audit build/TB-185/joint
```

要验证第三方普通 Qt Quick Controls，运行前准备已验证来源的 Fedora Media Writer 程序副本。`$MEDIAWRITER_ROOT` 指向包含 `usr` 的父目录。显式加上 `--mediawriter-root` 后，计划从 11 组扩展至 13 组。必须从第一次采集起在同一目录的每次 `--run` 中传入该参数，包括其他 X11 组和 GNOME 组。不能把两组新结果追加到未冻结 Media Writer 的旧计划。示例中的程序副本仅供隔离沙箱只读使用，无需安装。

```sh
python3 -m tools.takeover.acceptance --plan --mediawriter-root "$MEDIAWRITER_ROOT"
python3 -m tools.takeover.acceptance --run build/TB-185/extended --mediawriter-root "$MEDIAWRITER_ROOT" --groups checks
python3 -m tools.takeover.acceptance --run build/TB-185/extended --mediawriter-root "$MEDIAWRITER_ROOT" --groups mediawriter-clean mediawriter-existing
python3 -m tools.takeover.acceptance --audit build/TB-185/extended
```

只想查看计划或做离线反例时无需构建和虚拟机。在隔离的测试用户环境中运行 `python3 -m unittest discover -s tests -p 'test_takeover_acceptance*.py' -v`。原始复核仍需相应版本的采集工具和 Python cairo。

## 预期和适用范围

| 组 | 登录与操作 | 必须取得的结果 |
|---|---|---|
| checks | 临时目录、内存 GSettings、禁用会话总线。复用事务、分包和限制测试 | 9 个指定测试全过。包含取消与确认、用户后改、手工编辑、高对比度暂停、逐处写入失败回滚、恢复重试、组件增减、缺件和限制提示。跳过按缺测处理 |
| clean、existing | 分别使用干净配置和已有 Fusion、Basic、含空格的插件路径。接管前、柔和、染色、标准、海港清晨、恢复后各 9 个入口 | 每组 55 次。切换时额外从总线复用 Nautilus，核对关窗前后进程相同且窗口不同。等待自然退出后从原入口复测新实例。接管时需保留第三方原文件，恢复后实窗和配置与初始一致 |
| override、combined | 在临时 Qt 终端最后加载旧 QtAdwaita，后者叠加已有配置。桌面文件和终端对照，柔和后切换染色 | 每组 20 次，含 4 次排障。独立探针正常、桌面文件生效、终端仍用旧样式。每组 4 个终端冲突均是普通入口未通过，专用启动不抵扣 |
| faults | 完整构建的独立副本，`--require-scope` 强制核对成功体。使用柔和、普通终端与独立撤销 | 5 个故障共 26 个窗口。路径抢先及 GTK 4 追加导入应由产品重试修复。Kirigami 缺件、GTK 3 模块缺失及 GTK 4 受管块被替换须保护原配置。测试台还原后才能重试，不计产品自行修复 |
| additional-clean、additional-existing | 临时 X11 账号分别使用干净与已有配置。初始、柔和、染色、恢复四阶段 | 每组 9 个入口共 36 窗。调用 TB-203 的严格复核，检查原始程序、插件和脚本摘要、窗口与操作、自然退出、原用户设置和服务管理器提示。每组含 4 个项目清单窗口 |
| mediawriter-clean、mediawriter-existing | 仅在明确传入程序副本时启用。临时 X11 账号，分别使用干净和已有设置 | 每组四阶段，每阶段从桌面文件和普通终端各开一个 Fedora Media Writer 新窗口。核对实际程序、Qt 6 与普通 Quick 控件和反馈、自然退出与恢复，排除 Kirigami |
| full | fresh、existing 各首次应用、完整重登、改色与切换、撤销、再完整重登 | 6 次 GDM Wayland 登录，逐次更换 Shell 和用户管理器。验证旧配置、服务、单一 GTK 入口与后改的明暗和强调色。核实 KDE Connect 菜单实例、前台、设备页颜色和插件 |
| rapid | existing 应用和恢复后各快速重登，再完整重登 | 5 次登录。快速重登须保留同一用户管理器并更换 Shell。分开核对菜单、Console、服务激活、Shell、自动启动及用户管理器。两次终端诊断均需核对七端，应用后只确认已配置，恢复后应为无法确认。随后完整重登成功仍保留快速登录偏差 |
| apps | 两账号的 GNOME 实窗。初始、柔和、染色、标准、海港清晨、恢复六阶段 | 每阶段 9 个入口，共 108 个新实例。检查个人主题原件和导入文件，在撤销及重登后核对文件保留情况。逐窗核对目标、前台、原图、控制反馈与恢复。接口按 TB-201 和 TB-202 联调。现有 full、rapid 或 X11 结果均不能代替此组 |

### 应用与入口

| 应用 | 框架 | 普通入口与识别依据 |
|---|---|---|
| KDE Connect | Kirigami | 菜单、终端。设备侧栏上下、工具栏、主区、卡片反馈与三份实际插件 |
| qBittorrent | Qt 6 Widgets | 菜单、终端、文件关联。菜单和工具栏、侧栏、浏览区及悬停。关联打开本地私有种子，取消添加 |
| Nautilus | libadwaita | 菜单、终端、文件关联、D-Bus。样式读取、总线归属、侧栏与浏览区、两行选择及第三行悬停。标准变体保留原生绘制，仍需核实资源归属 |

**文件列表就绪**　X11 下的 Nautilus 使用固定 1090×738 窗口。主图和操作图都要求七个文件的图标与文件名区域已绘出。每张图最多等待 25 秒，连续两帧稳定才保存。离线复核同样检查七行内容，拒绝只有侧栏、空列表和加载提示的画面。就绪判据不依赖所选变体，主题色、样式读取与选区反馈另验。

**服务管理器的适用范围**　X11 私有总线不连接宿主的 systemd 用户服务。预检与成功体都须报告 `activation=unavailable`，登录设置改变时还需提示完整注销。所有 X11 组均须核对恢复命令是否告知用户完整注销并重新登录。已有配置的第一次应用同时核对当前进程和已有文件中的四个 Qt 框架及冲突键。正式联合验收要求 TB-189 第 5 版以上的串口记录和 `activationReview=true`，旧版只可作历史对照。GNOME 客体首次应用须报告刷新，随后只切换变体时无需刷新。应用和恢复后的即时读数分别与已核实的完整重登环境核对，任何偏差均单列。后续完整登录成功不能消除先前冲突。

在 clean、existing、override 与 combined 四组中，分别将接管前和恢复后的登录生成器结果与预设账号比对。每次切换都要核实 GTK 3 模块、Qt 插件和 QML 的完整搜索路径、原有用户路径顺序，以及实际进程读取到的非空值。只核对受管路径排在最前会漏掉原有路径丢失。Nautilus 经桌面文件、文件关联或总线启动时，由隔离的私有总线提供空的主题环境。普通终端启动时则继承登录生成器的结果。旧 QtAdwaita 反例还要核对覆盖前后的终端路径和插件。

X11 的菜单指系统桌面文件经 `gtk-launch` 打开。GNOME 菜单单独检查 Shell 搜索和点击。私有总线的 Nautilus 实例和 GNOME 的独立激活测试服务分开判断。full 和 rapid 中的七框架终端探针仅证明探针进程本身的表现。设备页单次菜单取色单独列出，不延伸至其他页面和入口。

**附加应用**　下表限 TB-203 的隔离 X11。按实际加载的控件库和插件核对框架，文件关联使用临时样本。GNOME 入口另测。

| 程序 | 框架 | 适用入口与操作 |
|---|---|---|
| Xournal++ | GTK 3 | 桌面文件、终端、文件关联。检查笔记纸面和工具栏，打开 notes.xopp |
| rygel-preferences | 普通 GTK 4 | 仅终端。桌面文件排除 GNOME 菜单，核对 GTK 4 样式和按钮 |
| VLC | Qt 6 Widgets | 桌面文件、终端、文件关联。本机界面库加载 Qt 6，关联静音 silence.wav |
| qmleasing-qt5 | Qt 5 Widgets | 仅终端。编辑时长为 730，排除 Quick 预览区域 |
| 每日清单 | 普通 Qt 6 Quick Controls | 仅终端。通过 qml6 打开项目 Checklist.qml，验证写入、勾选和重置。只列作项目样例 |

`exampleWindows` 单列清单实窗，不写入普通应用的 `effectiveRoutes`。默认计划保持第三方普通 Quick 待验。扩展计划仅在两组 Media Writer 均复核通过后，才从 `pendingRoutes` 清除此缺项。记录绑定二进制、桌面文件和插件摘要，离线复核不再读取原程序目录。GTK 3 开关故障夹具、QQuickView 预览和 Kirigami 都不补计为其他应用。

**已知限制**　沙箱与应用自定样式只核实提示逻辑，高对比度和组件增减在此处仅验证配置策略。另行保存实窗和受影响范围。专用排障、联网配对、外部索引、真实传输及应用自绘区域均不可用于推断普通入口已接管。窗口变体正确但焦点、边距或命中区不符时，另记视觉失败。迭代 12 在最终构建重新执行本计划，另扩展个人主题、连续操作和底层样式干预，结合 TB-165 的盲测及性能验收。

## 单独复核已完成的登录记录

运行 `python3 -m tools.takeover.acceptance --session build/TB-189/rapid-05` 可只读复核指定的 full 或 rapid 记录。只接收已写出完整汇总的第五版及以后记录，仍要由原始串口、镜像与原图重算。输出为独立记录，`scope=standalone`，不会补入联合目录。旧版快速重登对照允许复核工具与采集时不同，并明确列出 `harnessMatch` 和 `activationReview`。冲突或未完成返回 1，采集时未核实用户管理器或脚本摘要不符返回 2。只有本专项核对通过才返回 0。独立记录不能证明 TB-201 多应用或第三方实窗覆盖。

## 记录与复核

- `manifest.json` 在开始前冻结预期。普通入口的 `build_id` 与客体的 `tree_digest` 采用不同算法，在同一个 `build/bundle` 计算后按各自字段比对。客体第 5 版起还要比对开机串口回传的两份构建摘要、提交和桌面工具。每组前后核对源码、完整构建、桌面工具、内核及三款应用、桌面文件、服务和生成器摘要。合入 TB-203 后还要固定附加程序、控件插件、桌面文件、清单及采集脚本摘要。提交或构建变化时用新目录重新采集。
- 每组按 `组名/0001/` 递增，保留 `start.json`、`run.log`、`raw/` 和 `end.json`。结束记录绑定当次原始 JSON 和串口摘要。重跑不覆盖上次，复核用最新一次。中断或最后一次失败不会回退到旧成功。原图、启动镜像及探针由对应工具重读。正式采集拒绝引入其他工作树的桌面脚本。桌面复核要求本地脚本摘要与采集时相同，在临时目录重算，忽略旧的 `results.json`。
- `review.json` 的 `results` 保留各组逐窗结果和历史目录。X11 的旧实例待重开、入口冲突和排障结论另存原因与下一步。缺项看 `incomplete`，实际入口看 `effectiveRoutes`，冲突看 `conflicts`。未取得普通应用实窗的框架单列在 `missingFrameworkWindows`。`verified` 仅说明该组预设检查成立，`reproduced` 仅表示复现了预置的终端覆盖。后续操作仍需用户修改登录设置或专用启动的入口判为未通过。
- `--run` 返回 0 只说明所选采集程序按计划结束。`--audit` 返回 1 表示缺组、证据损坏或采集复核失败，返回 2 表示记录齐备但仍有产品冲突或待核范围。本阶段保留旧样式覆盖和未接入的实窗，不提供整体通过结论。

### 新窗口接口

桌面采集组的 `tools.desktop_session.host.verify(dest)` 负责从原始证据重算，返回 `mode`、`commit`、`records`、`images`、`status` 和 `conflicts`。第 5 版起另返回 `bundle`、`build` 和 `harness`。full 与 rapid 返回 `colors`。apps 返回 `windows`，`images` 将图片文件名映射到 SHA-256 摘要。每个冲突窗用 `account`、`phase`、`application`、`entry` 定位。若汇总遗漏实窗冲突，联合复核会从逐窗结果中补记。待确认窗单列在 `pending`，保留原因。每个通过项还须核对图像测量的归属、识别出的变体、交互反馈和适用的文件弹窗。apps 组拒绝符号链接原图，复核在临时目录使用硬链接，跨设备时使用副本。窗口包含 `application`、`entry`、`account`、`phase`、`style`、`pid`、`ticks`、`exe`、`session`、`manager`、`plugins`、`env`、`image`、`measured` 和 `verdict`。应用标识沿用 [APPS](../tools/takeover/applications.py)。联合层再次核对完整矩阵、实例及图片重复、预期和缺项。其他框架扩展时，先在采集组明确适用入口和独立取样规则，再将其加入联合层的实测计划。
