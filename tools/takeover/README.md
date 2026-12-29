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
