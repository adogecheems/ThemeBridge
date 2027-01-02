# 普通入口与旧主题覆盖的隔离对照

先构建含 Kirigami 的完整主题包。运行前固定 X11 软件绘制、1 倍、Adwaita Sans 11、粉色、浅色，以及 945×685 的 KDE Connect 设备页。使用系统的桌面应用文件、普通 shell 及独立的登录环境生成器。临时账户处于独立用户目录、进程、网络、Xvfb 和 D-Bus 环境。原有文件以只读方式提供，真实家目录隐藏。每组证据使用本树 `build/` 下的新目录。

```sh
python3 -m tools.takeover --profile clean --output build/entry/clean
python3 -m tools.takeover --profile existing --output build/entry/existing
python3 -m tools.takeover --profile override --output build/entry/override
python3 -m tools.takeover --profile combined --output build/entry/combined
python3 -m tools.takeover --audit build/entry/combined
```

依赖系统提供的 bwrap、Xvfb、xauth、xvfb-run、dbus-run-session、gtk-launch、gsettings、qml6、KDE Connect、Python cairo、PyGObject 和 systemd 的环境生成器。覆盖反例需已安装的 QtAdwaita，默认读取用户数据目录下的 `QtAdwaita`，可通过 `--qtadwaita` 指定实际安装根目录。只读挂载到沙箱，缺少真实插件时报告无法复现。工具不下载插件、不读取或修改登录脚本。

## 计划与判定

在多应用模式下，`--styles soft enhanced standard user-harbor-dawn` 还会通过命令行导入[海港](harbor.tbtheme)，用浅蓝色的窗口、侧栏和卡片区分个人主题与内置变体。采集前固定源文件摘要，复核时按内容比对导入副本和原件，并要求恢复前后个人文件逐字节一致。联合验收的干净和已有设置场景各包含九个个人主题入口。

隔离 X11 中的私有总线早于测试账号的模拟登录启动。每次模拟登录后，用同一登录生成器的输出刷新私有总线的激活环境，普通终端也沿用该生成器。Nautilus 另从实际进程核对服务激活参数，结合总线所有者区分终端进程和服务进程。真实登录时的继承与切换延迟由独立的 GNOME 客体检查。

| 场景 | 登录输入 | 接管后桌面文件 | 接管后普通 shell | 恢复后 |
|---|---|---|---|---|
| clean | 干净配置 | 所选变体 | 所选变体 | 两个入口与原来相同 |
| existing | 原有 Fusion、Basic、含空格的插件路径和 QML 路径 | 所选变体 | 所选变体 | 原文件逐字节相同，入口恢复 |
| override | 终端在读取登录结果后强制加载旧 QtAdwaita | 所选变体 | 实际冲突 | 原有 QtAdwaita 和原入口恢复 |
| combined | 原有工具和终端强制覆盖同时存在 | 所选变体 | 实际冲突 | 原有配置和两端实窗恢复 |

每组先从两个入口获取未接管对照。经命令行实际应用柔和、切换染色，再恢复。可通过 `--styles standard soft enhanced` 调整顺序。只有覆盖反例额外调用专用排障命令。该命令能复现正确变体也不得覆盖终端冲突。所有进程都使用本次沙箱内的普通关闭事件退出。已有实例、身份无法确认、未正常退出、原始图像缺失、主题构建变化、颜色不符、恢复遗漏或反例未按预期发生均返回非零。

- `request.json` 在运行前列出场景、入口、变体和构建摘要。每步采集新实例的 PID 和启动时钟、窗口号、Qt 与 GTK 相关环境键、目标插件、原图、侧栏两点、标题栏、背景、卡片取色及悬停反馈。期望色值和单通道容差 1 集中在 [contract.py](contract.py)。不从本次渲染推断期望。
- 打开 `index.html` 可并排复核接管前、主题切换及恢复后的原图、悬停和实际插件。
- `result.json` 按入口分别保留[接管判定](../../docs/takeover-diagnostics.md)，同时保存部署、原文件摘要、独立探针与恢复状态。`--audit` 检查记录和原图，不执行新的桌面操作。覆盖组返回成功只表明正确复现冲突，对应普通入口的产品结果仍为未通过。
- 本层的 `menu` 通过 gtk-launch 使用系统桌面文件，`terminal` 通过普通 bash 命令启动。负例只在临时 shell 中执行定向覆盖。普通路径不通过 `themebridge run`，不会为某个应用另设 ThemeBridge 变量。生成器复现不含完整登录、GNOME Shell 应用网格点击、热重登、文件关联、应用驻留或实际配对设备。完整会话和七框架分别按[专项验收](../../AGENTS.md#主题接管可靠性验收)补测。

离线正反例可用 `python3 -m unittest discover -s tests -p 'test_takeover*.py' -v` 复测。

## 多应用与文件关联

加 `--apps` 使用第二版计划和实窗记录。不加时保留上面的 KDE Connect 对照及原有 `--audit` 记录。两种采集方式均需带[预检与确认](../../docs/takeover-transaction.md)的命令行。额外依赖 Linux pidfd 与 inotify、gio、gdbus、所列应用和对应系统桌面文件。复测前固定应用版本、主题包、桌面文件和系统服务版本。

```sh
python3 -m tools.takeover --apps nautilus --entries dbus --output build/entry/nautilus-dbus
python3 -m tools.takeover --apps qbittorrent --entries terminal file --profile existing --styles enhanced --output build/entry/downloads
python3 -m tools.takeover --apps kdeconnect-app --profile combined --styles soft --output build/entry/devices
python3 -m tools.takeover --apps kdeconnect-app qbittorrent nautilus --output build/entry/all
python3 -m tools.takeover --audit build/entry/all
```

| 应用与框架 | 适用入口 | 核对的操作和画面 |
|---|---|---|
| KDE Connect，Kirigami | menu、terminal | 设备侧栏上下、标题栏、窗口、卡片与卡片悬停 |
| qBittorrent，Qt 6 Widgets | menu、terminal、file | 1240×840 主窗的菜单、工具栏、侧栏、浏览区和工具按钮悬停。侧栏取固定夹具的原生与加宽分栏共有区域，核对四个纵向位置和底色覆盖，避免把右侧主表当成侧栏。关联文件会先显示添加对话框，保存原图后按 Esc 取消 |
| Nautilus，libadwaita | menu、terminal、file、dbus | 1090×738 列表侧栏和浏览区。用键盘选中前两行，再悬停第三行，分别取色 |

默认执行所选应用适用的全部入口。指定入口时按表取交集，每个所选应用和入口至少要有一个适用组合。文件关联只写临时账户。用 `gio open` 打开本地私有种子样本或含七份测试文件的文件夹。种子样本没有 Tracker，临时用户默认停止添加的任务，测试不提交任务。Nautilus 使用系统 D-Bus 服务文件的副本，显式激活调用 `org.freedesktop.Application.Open`，逐次核对服务所有者、实例和窗口归属。桌面文件由 gtk-launch 打开，终端由普通 bash 直接启动。沙箱没有桌面门户，libadwaita 从临时 GSettings 读取外观偏好。所有入口共用显示设置，不为某个应用注入主题变量。

每次应用先运行 `apply --style 变体 --preflight --json`。只允许本次计划预设的登录冲突。首次接管 existing 或 combined 场景须报告预置旧样式。核对范围后只提交一次 `--confirm`，记录计划和结果，不保存摘要。出现未知冲突、确认失效或配置改变就停止。override 和 combined 只给 Qt 终端附加旧工具覆盖，并额外运行排障命令。它们能复现预期冲突时测试工具返回成功，对应普通入口仍记未生效。

选择 Nautilus 且请求至少两个变体时，在第一次切换保留一个实例。使用最后一个适用的 Nautilus 入口，默认是 dbus。切换后正常关窗，确认窗口已消失、进程仍在，再从原入口打开。复用时 PID 和启动刻度必须相同，窗口号须改变。出现旧变体只记待重开。随后等实例自然退出，再用新进程复核。各应用退出使用窗口关闭事件或 Ctrl+Q。退出超时或缺少权限时记录失败或无法确认，不以发送终止信号完成测试。

[多应用判定](verify.py)重新核对计划、配置、启动命令、插件与搜索路径、实例、图像摘要、独立取色和恢复。主图为 `main.png`，交互后为 `active.png`，种子对话框为 `file.png`。GTK 4 读完样式后可能解除映射，因此只在启动和取窗期间监听受管文件的打开事件。inotify 不报告读取者 PID。证据还需同时满足隔离环境中的唯一目标实例、总线归属、受管导入与变体资源核对、实窗分区与两行选区及第三行悬停。标准变体保留原生绘制，不能单靠原生色阶证明入口加载。GTK 取色和读取事件限本次隔离核验，禁止用于个人会话。Qt 另核实插件文件身份，Quick 配色模块不能代替实际控件反馈。

上述入口仅覆盖隔离 X11、空设备列表、本地文件和私有总线。GNOME Shell 应用网格、完整登录、快速重登、真实配对、网络和其余框架的结论由联合验收单列。沙箱没有 Tracker 索引服务、网络挂载和桌面通知服务，应用可能报告这些服务不可用。

## 资源故障和恢复

在已有完整构建的工作树运行。工具为每个场景创建独立临时用户和构建副本，分开启动断网的 bwrap、Xvfb、私有总线及 GSettings，串行实测。使用上文的应用及依赖，另需 Python GI 的 GTK 3 绑定。默认执行下表全部场景。也可加 `--cases qt-path gtk3` 选择子集。每次使用新的证据目录。

```sh
python3 -m tools.takeover.faults --output build/faults --require-scope
python3 -m tools.takeover.faults --audit build/faults --require-scope
```

联合验收使用 `--require-scope`，强制检查成功体的配置范围、预检问题和下一步提示。默认兼容 TB-194 之前的历史记录，如果提供了范围信息就必须完整且正确。

只使用系统登录生成器和普通终端，固定浅色、粉色强调色及柔和变体。实际应用前执行 CLI 预检并限定确认范围，确认摘要只提交一次。每个实窗步骤先用 `status --terminal --json` 核对配置及入口，独立探针只供排障。测试依次检查接管前、无故障、注入后、重试恢复后和撤销后。每次均正常关窗或退出并等待该实例结束，禁止以强退替代重开。

| 场景 | 注入和实测 | 重试和撤销 |
|---|---|---|
| `qt-path` | 用后加载的用户配置指向同名、内容相同但文件身份不同的插件。核实 qBittorrent 实际映射了哪个文件，颜色相同仍算路径冲突 | 重新应用调整受管路径顺序，保留第三方路径、插件和文件，撤销后仍读到用户原路径 |
| `kirigami` | 移走平台插件，检查 KDE Connect 实窗、Qt 6 和 Quick 映射。配色仍正确也不能证明 Kirigami 生效 | 缺件时额外重试和开窗，仍须提示扩展缺失。测试台放回原插件后再应用 |
| `gtk3` | 移走事件模块。XSettings 转发临时 GSettings 的实际主题名，独立 GTK 3 小窗用 XTest 按住开关，核实主题标记、事件样式类、模块映射和按住区域的像素变化 | 预检和应用均应拒绝，原配置保持不变。测试台放回原模块后再应用 |
| `gtk4-import` | 在 GTK 4 用户样式中追加另一份已知染色导入，实测 Nautilus 浏览区、侧栏和选区从柔和变为染色 | 产品重试暂停旧导入，撤销逐字节还原用户追加的规则，实窗应采用用户追加的染色 |
| `gtk4-replaced` | 直接改写受管块内的导入，实测同样的染色覆盖 | 预检、应用和撤销都应拒绝改写。测试台还原受管块后再应用并撤销 |

查看 `request.json` 的构建摘要和场景计划。场景目录中有 `apply.json`、`retry.json`、`restore.json` 和各阶段的 `diagnosis.json`、`window.json`、原图与日志。涉及人工修复的场景另留 `repair.json` 和 `reapply.json`，不得计作产品自愈。拒绝撤销的记录保存在 `refused.json`。离线复核重读原图、实测目标和各步配置。成功只表示预设故障、处置边界与恢复结果全部复现。GTK 4 两例的实窗使用 libadwaita，普通 GTK 4 只核实其配置状态。完整桌面登录、其他入口和框架覆盖仍须联合验收。

## 附加应用的悬停证据

Xournal++、Rygel 首选项和 VLC 使用固定窗口大小、同一个普通入口的真实新进程。每次只移动一次指针。等待首个稳定画面后，若目标区少于 25 个像素发生变化，则继续观察同一窗口，最多 8 帧，限时 5 秒。即使末图有反馈，超过时限也不算通过。该检查用于判断控件最终是否响应，不能作为延迟性能结论。

```sh
python3 -m tools.takeover.additional --output build/entry/hover --profile clean \
    --apps xournalpp rygel-preferences vlc --require-activation
python3 -m tools.takeover.additional --audit build/entry/hover --require-activation
```

每个窗口目录下保留 `main.png`、从 `hover-00.png` 起的连续稳定画面、`active.png` 和 `hover.json`。记录输入前、真实移动后、每次截屏前后的指针和按键、根窗口下的命中窗口、进程、窗口原点、大小与时序。复核程序重新核对每张图片的摘要和目标区变化数量，检查第一张有反馈的采样是否与末图相同。未命中、按键未松开、进程或窗口变化、超时和无反馈分别失败。原版没有指针记录的归档应在原提交复核，不能据其推断命中或延迟。第三方普通 Quick 的主动单选操作见[单独说明](additional/mediawriter.md)。
