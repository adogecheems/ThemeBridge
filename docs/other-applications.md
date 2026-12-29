# 其他五款应用的普通入口

本轮用同一份完整主题包复核粉色、浅色、单倍显示下的九个入口。每个入口先留原始对照，应用柔和，切换染色，恢复原设置。四次均用新进程。每个账户共 36 个窗口。新账户和已有第三方设置分开运行。

| 程序 | 框架与适用入口 | 识别窗口和验证操作 |
|---|---|---|
| Xournal++ | GTK 3，桌面文件、终端、文件关联 | 笔记工具栏、缩略图外侧和纸张，移动到新建按钮。新文档有横线，关联的 `notes.xopp` 在白纸上有绿色笔迹 |
| Rygel Preferences | 普通 GTK 4，终端 | 核对共享开关、媒体文件夹和网络列表，悬停开关但不启用共享。系统桌面文件明确排除 GNOME 菜单 |
| VLC | 本机 Qt 6 Widgets，桌面文件、终端、文件关联 | 核对菜单、播放区和底部控制栏，悬停播放按钮。关联的 `silence.wav` 为 90 秒静音，须同时看到文件名和时长 |
| QML Easing Curve Editor | Qt 5 Widgets，终端 `qmleasing-qt5` | 在时长框输入 730，切走再选中，使用私有剪贴板读回。只从编辑区判断 Qt 5，曲线预览不计入普通 Quick |
| 每日清单 | Qt 6 Quick Controls，终端 `qml6 Checklist.qml` | 键入首项，勾选后取消，每步回读已保存的内容。退出后从原入口打开，任务必须仍可见。检查输入框与窗口的独立配色 |

VLC 的界面插件会随发行版变化。本机的 `libqt_plugin.so` 依赖 Qt 6，实例也加载了 Qt 6 Widgets。若换成 Qt 5 版，当前计划会失败，须重新核对应用和控件。曲线编辑器可间接加载 GTK 3 事件模块，仍需 Qt 5 控件库、实际受管 Qt 5 插件和时长编辑操作。1500×800 的主窗留出时长编辑区，1240×720 时曲线画布可能遮住它。

[每日清单](../tools/takeover/additional/Checklist.qml) 是随工具提供的独立本地应用。可添加、完成和删除任务，退出后保存在用户配置目录的 `daily-checklist.ini`。它直接使用系统 Qt Quick Controls，不读取 ThemeBridge 的设置或样式。此项只验证该程序，第三方纯 Quick Controls 桌面程序未测。正式采集只在一次性账号中使用临时数据。

## 采集

在工作树内准备[七框架构建](../tools/BUILD.md)及[隔离入口工具](../tools/takeover/README.md)的依赖。另需 Linux pidfd、inotify、xprop、Python GI 的 GTK 3 绑定，表中系统应用及对应桌面文件。运行下列命令会分别创建新的证据目录。不要直接调用 `worker`。

```sh
python3 -m tools.takeover.additional --profile clean --output build/entry/extra-clean
python3 -m tools.takeover.additional --profile existing --output build/entry/extra-existing
python3 -m tools.takeover.additional --apps xournalpp vlc --entries file --output build/entry/extra-files
python3 -m tools.takeover.additional --audit build/entry/extra-clean
python3 -m unittest discover -s tests -p 'test_additional_apps*.py' -v
```

`--apps` 与 `--entries` 按适用入口取交集，未知、重复或没有对应项的选择会报错。联合验收加 `--require-activation`，要求预检与应用结果均明确指出私有总线的用户管理器不可用，登录设置有变化时还应提示完整注销。早期对照构建没有该字段，只能复核其他项目。

- bwrap 隔离进程、网络、用户目录和系统总线。Xvfb 运行独立显示，临时账号使用私有会话总线和 GSettings。按实际的 GSettings 转发 XSettings 主题名。所有程序继承同一次登录生成器结果。桌面文件用 `gtk-launch`，终端用普通 Bash，文件关联用 `gio open`。X11 的桌面文件和普通 Bash 结果不能代替 GNOME Shell 搜索点击、GNOME Console、完整登录和快速重登。
- 在临时账号生成真实文档、媒体目录及 MIME 关联。VLC 预先关闭托盘、联网查询和首次隐私提示，使用虚拟音频输出。Rygel 第一次启动可能报告没有现成的用户配置。工具不执行配对、外部传输或真实媒体共享。
- `existing` 保留 Fusion、Basic、含空格的插件目录和额外 QML 路径。只通过产品预检、确认和恢复操作改变接管状态。核对第三方文件摘要、生成器结果、每窗实际继承值与实测外观。正常退出以进程身份和 pidfd 为准，驻留、异常退出和提前结束均失败。

## 原图复核

`request.json` 固定计划、构建及应用文件摘要。`result.json` 包含申请与确认记录、配置、实例、插件文件身份、交互和原图摘要。每次操作保留 `main.png` 和 `active.png`，若正文未就绪则保留 `loading-*.png` 和 `session.log` 中的原因。只等待内容出现，观测到错误变体不会重试成通过。操作前后的主窗口、标题和 PID 必须相同。GTK 4 读取样式后可解除映射，需结合实窗、唯一实例及打开事件。inotify 事件本身没有进程标识。

离线复核从原始资料重算 `review.json`。每张图先核对目标内容、边界和操作区域，再按两个独立区域匹配粉色浅色预设，单通道容差为 1。首次启动为 `baseline`，匹配目标变体为 `effective`，恢复与原窗口配色一致为 `restored`。其他已识别变体记 `conflict`，不能匹配的接管结果记 `pending`，两者均返回非零。缺失证据、错窗口或无反馈直接报错。人工仍需抽检整窗、控件可见性和内容完整性。

后续 GNOME 客体可独立复制 [additional 目录](../tools/takeover/additional/)，使用 `routes.CASES`、`routes.describe` 和受客体标记限制的 `routes.prepare`。主机通过 `images.measure(path, app, entry, bounds)` 核对原图和实际客户区边界。当前取样位置已在 X11 验证，Wayland 的标题栏、窗口边界和缩放需按首轮原图复核。该路径还不覆盖旧实例复用、其他缩放、系统高对比度、个人主题和深色。
