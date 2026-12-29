# 在隔离的 GNOME Wayland 桌面复验接管

仅供本地开发验收。此工具启动一个无盘、断网的临时 KVM 客体，使用只读的本机 `/usr` 和独立的内存根文件系统。所有 GDM 登录、注销、主题变更、故障对照和关机都在该客体内完成。不要在宿主上直接执行 `probe`、`supervisor`、`guest.py` 或 `supervisor.py`。

## 准备

1. 准备已核对来源的本机测试镜像、与内核匹配的模块和 QEMU，确保当前用户可以访问 KVM。这个目录会执行本地二进制，不接受外来镜像或未检查的归档。宿主需要 Python 3、pycairo、Git、cpio 和 tar。按[构建说明](../BUILD.md)构建完整七端，提交受测的产品源码。程序核对核心文件与 Git 版本及构建完整性，记录源码提交、工具和构建摘要。
2. 将本地专用模板放在 `build/TB-189/fixture`，其中 `qemu/usr` 包含系统模拟器、固件及库，`initram` 含早期挂载脚本、内核模块及 `rootfs`。当前使用 TB-145 的隔离镜像副本，模板不含 `rootfs/opt/tb`。客体从只读 9p 挂载系统文件，`/opt/setup` 准备测试账号并启动 systemd。客体需在图形启动目标执行 `/bin/bash /opt/supervisor`，在每个登录桌面自动执行 `/bin/bash /opt/probe`。两个启动文件由打包器写入临时副本。
3. 使用 `fresh` 和 `existing`，UID 分别为 1001 和 1002，家目录为 `/home/账号`。镜像初始用 GDM 自动登录 fresh。existing 的 `~/.config/environment.d/80-existing.conf` 使用 Fusion、Basic 及含空格的额外插件路径，具体期望见 `protocol.expected_env`。GNOME 的默认 GTK 主题为 Adwaita。本次夹具使用英文 GNOME Shell 51.2，1280×800，搜索结果有 KDE Connect 主程序、指示器及短信工具。镜像、内核、默认主题与搜索界面变化时先重做烟测。

## 执行与复核

```sh
python3 -m tools.desktop_session --fixture build/TB-189/fixture --mode smoke --output build/login-smoke
python3 -m tools.desktop_session --fixture build/TB-189/fixture --mode full --output build/login-full
python3 -m tools.desktop_session --fixture build/TB-189/fixture --mode rapid --output build/login-rapid
python3 -m tools.desktop_session --audit build/login-full
```

每次采集使用新的输出目录。离线复核重读原始串口、启动镜像和原图，重新生成 `results.json`。退出码 0 表示所选计划的采集检查通过。1 表示缺证据、操作失败或实测与预期不符。2 表示完成了快速重登计划，目标窗口符合预期，但仍有环境或配置偏差。保留 `conflicts` 以及原记录，后续完整登录通过也不会覆盖先前的失败。

- `smoke` 验证一次真实登录、GNOME Console、桌面搜索、目标进程和自然注销。仅确认工具能运行。
- `full` 两个账号分别执行首次登录并应用、完整重登并同步及切换、恢复后再完整重登。完整登录要求新会话、新 Shell 和新用户管理器。申请冲突确认时先获取当前命令的预检结果，再按该计划明确确认。检查原配置摘要、独立的终端环境、桌面与用户管理器环境、GTK 唯一入口、服务、用户后续改色和恢复。
- `rapid` 仅用已有配置的账号。通过客体内的 linger 保留用户管理器，分别在应用和恢复后快速重登，再完整重登。快速重登也要求换会话、换 Shell，必须验证确实复用了同一个用户管理器。两次快速重登均重新查 GNOME 菜单和 Console，保存终端诊断。快速恢复的窗口颜色还须和随后完整重登的同账号、同偏好窗口一致。模拟的是复用条件，不能推断所有桌面每次重登的等待时长。
- 菜单场景通过客体专用 QMP 设备输入快捷键和搜索文字。连续两帧核对空搜索框、英文搜索提示和底部收藏栏的轮廓，确认概览已展开，快捷键未响应时重试活动按钮。按三个已标注标题的宽度定位主程序。发出点击前等待指针悬停，另查客体实际指针坐标，点击后核对可执行文件、同一实例的启动时间、环境和插件。先测菜单再打开 GNOME Console，避免命令完成后保留的只读窗口遮挡目标。Console 启动交互式 Bash，普通入口不写入主题变量。七端探针只证明被测进程中的加载、样式和控件状态。
- 菜单截图、终端探针与配置检查均不代替目标应用的交互验收。结合[实窗入口工具](../takeover/README.md)和[应用对照](../visual/README.md)核实文件关联、总线激活、旧实例和边距、焦点、颜色。其他 Shell 版本、已配对设备和其他桌面另行验证。

## 核对各入口继承的设置

第 4 版记录在每次登录启动独立的 D-Bus 测试服务。服务文件只放入客体指定账号的数据目录，测试程序通过会话总线调用 `StartServiceByName`，要求首次激活，随后查询名称的实际拥有者。另向用户管理器查询 GNOME Shell 主进程。两者都读取当前测试账号进程的 `/proc` 记录，检查可执行文件、PID 及启动刻，前后确认同一实例。同步状态只查 GNOME 会话服务直接启动的对应 scope 或 systemd 根据 `themebridge-sync.desktop` 生成的运行单元，避免将测试服务误计为同步进程。

在 `results.json` 的每条记录中，`shellProcess.env`、`dbus.env`、`launcher`、`userManager`、`terminal`、`menu.env` 分别来自 Shell 启动时、新激活服务、桌面自动启动程序、用户管理器、Console 终端和菜单下的实际 KDE Connect 进程。只保留 `QT_PLUGIN_PATH`、`QML_IMPORT_PATH`、`QT_STYLE_OVERRIDE`、`QT_QUICK_CONTROLS_STYLE`、`GTK3_MODULES`。菜单进程按 Qt 的四项环境核对，GTK 3 模块由终端实测。总线测试服务仅能确认激活时的继承，真实应用的总线入口仍按[实窗入口工具](../takeover/README.md)检查。缺失进程和证据时拒绝记为通过。旧版烟测资料可离线复核，正式或快速重新登录需第 4 版或更新的采集。

第 5 版在镜像内记录 `commit`、`build`、`bundle`、`harness` 和采集版本，开机时经串口回传。复核时逐项比对 `plan.json`。其中 `build` 沿用普通入口工具的构建摘要，`bundle` 为本工具的主题目录摘要，`harness` 为本工具目录摘要。预检先限定申请的操作、变体、GTK 目标和登录变更。仅已有配置账号首次应用时允许已知四个 Qt 框架、来源和键名的确认项。保留去掉确认值的计划及提交结果。带激活功能的程序还需核对七框架的配置范围和全部冲突。另在两次应用后保留 CLI 的 `activation`（旧程序无该字段时记为空）与即时用户管理器环境。撤销时记录命令行输出和即时环境。这些读数用于排障，入口判定仍取自下一次登录。

## 菜单窗口取证

测试程序只将 [前台观察器](foreground/extension.js) 装入一次性客体内指定账号的用户扩展目录。它检查启动标记和账号，每 200 毫秒读取 GNOME Shell 的前台及边界，向该用户的运行目录报告状态。不激活、移动、关闭任何窗口。当前绑定 GNOME Shell 51 的启动阶段和窗口接口，更新 Shell 时需重新核对。启动动画结束后才能搜索。目标需在前台稳定至少一秒，并且截图前后焦点、窗口序号、PID、应用标识、可见性和位置均相同。连续两帧都要有稳定的侧栏提示和主区卡片内容。原有 Basic 样式允许两区背景同色。任何进程、焦点、菜单选择或图像证据缺失均中止，不据此判断产品故障。

每次菜单检查保存 `NN-menu.png`、`NN-point.png`、`NN-window.png` 三张原图及其摘要。额外的 `NN-launch.png` 只作点击后的过渡排障，不能用来确认应用已就绪。离线复核重读图像和串口，核对 Wayland 客户端、鼠标坐标、窗口边界与两处侧栏、工具栏和主区域的取色。粉色柔和变体的期望值分别为 `#eae4e9`、`#eae4e9`、`#f9f4f7` 和 `#faf7fa`，单通道容差 1。仍须人工抽检整窗和设备页。

`results.json` 的 `records` 保存原始配置、入口及过程记录，`colors` 按窗口给出测量和结论，`conflicts` 逐项列明来源。无接管烟测记为 `baseline`，实测生效为 `effective`，已撤销为 `restored`。快速重登若实窗颜色或插件与目标矛盾，窗口记为 `conflict`。保持原计划，继续采集后续登录和恢复。全部注销后写入完整报告并把总体结果记为 `failed`，退出码为 1。若窗口外观符合但菜单继承或配置仍有偏差，记为 `pending`。启动器、用户管理器和终端的偏差独立保留。窗口结论只覆盖本次 GNOME 菜单下的设备页。其他入口和交互需按各自证据验收。
