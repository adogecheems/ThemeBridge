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
| qBittorrent，Qt 6 Widgets | menu、terminal、file | 1240×840 主窗的菜单、工具栏、侧栏、浏览区和工具按钮悬停。关联文件会先显示添加对话框，保存原图后按 Esc 取消 |
| Nautilus，libadwaita | menu、terminal、file、dbus | 1090×738 列表侧栏和浏览区。用键盘选中前两行，再悬停第三行，分别取色 |

默认执行所选应用适用的全部入口。指定入口时按表取交集，每个所选应用和入口至少要有一个适用组合。文件关联只写临时账户。用 `gio open` 打开本地私有种子样本或含七份测试文件的文件夹。种子样本没有 Tracker，临时用户默认停止添加的任务，测试不提交任务。Nautilus 使用系统 D-Bus 服务文件的副本，显式激活调用 `org.freedesktop.Application.Open`，逐次核对服务所有者、实例和窗口归属。桌面文件由 gtk-launch 打开，终端由普通 bash 直接启动。沙箱没有桌面门户，libadwaita 从临时 GSettings 读取外观偏好。所有入口共用显示设置，不为某个应用注入主题变量。

每次应用先运行 `apply --style 变体 --preflight --json`。只允许本次计划预设的登录冲突。首次接管 existing 或 combined 场景须报告预置旧样式。核对范围后只提交一次 `--confirm`，记录计划和结果，不保存摘要。出现未知冲突、确认失效或配置改变就停止。override 和 combined 只给 Qt 终端附加旧工具覆盖，并额外运行排障命令。它们能复现预期冲突时测试工具返回成功，对应普通入口仍记未生效。

选择 Nautilus 且请求至少两个变体时，在第一次切换保留一个实例。使用最后一个适用的 Nautilus 入口，默认是 dbus。切换后正常关窗，确认窗口已消失、进程仍在，再从原入口打开。复用时 PID 和启动刻度必须相同，窗口号须改变。出现旧变体只记待重开。随后等实例自然退出，再用新进程复核。各应用退出使用窗口关闭事件或 Ctrl+Q。退出超时或缺少权限时记录失败或无法确认，不以发送终止信号完成测试。

[多应用判定](verify.py)重新核对计划、配置、启动命令、插件与搜索路径、实例、图像摘要、独立取色和恢复。主图为 `main.png`，交互后为 `active.png`，种子对话框为 `file.png`。GTK 4 读完样式后可能解除映射，因此只在启动和取窗期间监听受管文件的打开事件。inotify 不报告读取者 PID。证据还需同时满足隔离环境中的唯一目标实例、总线归属、受管导入与变体资源核对、实窗分区与两行选区及第三行悬停。标准变体保留原生绘制，不能单靠原生色阶证明入口加载。GTK 取色和读取事件限本次隔离核验，禁止用于个人会话。Qt 另核实插件文件身份，Quick 配色模块不能代替实际控件反馈。

上述入口仅覆盖隔离 X11、空设备列表、本地文件和私有总线。GNOME Shell 应用网格、完整登录、快速重登、真实配对、网络和其余框架的结论由联合验收单列。沙箱没有 Tracker 索引服务、网络挂载和桌面通知服务，应用可能报告这些服务不可用。
