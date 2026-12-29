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

每次采集使用新的输出目录。离线复核重读原始串口、启动镜像和原图，重新生成 `results.json`。退出码 0 表示所选计划的采集检查通过，1 表示缺证据、操作失败或预期不符，2 表示完成了快速重登计划但有入口环境尚未更新。保留 `conflicts` 以及原记录，后续完整登录通过也不会覆盖先前的失败。

- `smoke` 验证一次真实登录、GNOME Console、桌面搜索、目标进程和自然注销。仅确认工具能运行。
- `full` 两个账号分别执行首次登录并应用、完整重登并同步及切换、恢复后再完整重登。完整登录要求新会话、新 Shell 和新用户管理器。申请冲突确认时先获取当前命令的预检结果，再按该计划明确确认。检查原配置摘要、独立的终端环境、桌面与用户管理器环境、GTK 唯一入口、服务、用户后续改色和恢复。
- `rapid` 仅用已有配置的账号。通过客体内的 linger 保留用户管理器，分别在应用和恢复后快速重登，再完整重登。快速重登也要求换会话、换 Shell，必须验证确实复用了同一个用户管理器。模拟的是复用条件，不能推断所有桌面每次重登的等待时长。
- 菜单场景通过客体专用 QMP 设备输入快捷键和搜索文字。按三个已标注标题的宽度定位主程序，点击后核对可执行文件、同一实例的启动时间和插件。保留搜索及应用原图，人工检查窗口是否遮挡、设备页和实际色阶。终端由 GNOME Console 启动交互式 Bash，普通入口不写入主题变量。七端探针只证明被测进程中的加载、样式和控件状态。
- 菜单截图、终端探针与配置检查均不代替目标应用的交互验收。结合[实窗入口工具](../takeover/README.md)和[应用对照](../visual/README.md)核实文件关联、总线激活、旧实例和边距、焦点、颜色。其他 Shell 版本、已配对设备和其他桌面另行验证。
