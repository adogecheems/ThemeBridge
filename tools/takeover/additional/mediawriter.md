# 普通 Quick 的第三方实窗

在非 Kirigami 的 Fedora Media Writer 主窗口核实实际单选项、页脚与窗口颜色。它使用 QApplication 且主界面由 Qt Quick Controls 绘制。受管时同时检查 Qt 6 与 Quick 插件及实际控件库，排除 Kirigami。项目自带的每日清单仍用于独立对照。

## 固定副本

测试对象是 Arch Linux extra 的 `mediawriter-5.3.2-1-x86_64.pkg.tar.zst`。用发行版密钥环验证软件包签名并对照软件仓库摘要，SHA-256 为 `494c58828fb2f0d7bb7b355246023d2fa2d8c51088f593666a9e665a6623205d`。只需将可信软件包解到单独的本地目录，无需系统安装。测试不会下载软件。解包目录含以下两项。

- `usr/bin/mediawriter`
- `usr/share/applications/org.fedoraproject.MediaWriter.desktop`

[核对程序](mediawriter.py)绑定两个文件的摘要，同时拒绝符号链接和无执行权限的程序。换用其他版本时须先核对来源、首屏布局和入口，保留旧证据。只在私有挂载空间的临时 `/usr/local` 只读映射这两个文件。外层文件系统只读，临时用户、证据和运行目录独立。隔离网络、系统总线与设备，拒绝可见的块设备。程序尝试获取发行版列表时会收到网络不可用的错误，测试只使用本地首屏。

## 复核操作

先准备包含 Qt 适配器和 Kirigami 分包的完整构建，按[普通入口](../README.md)准备 Xvfb 和隔离工具。从项目根目录执行以下命令。将 `copy` 改为上面已核对的副本路径。

```sh
copy=build/mediawriter
for profile in clean existing
do
    out="build/mediawriter-$profile"
    python3 -m tools.takeover.additional --mediawriter-root "$copy" \
        --apps mediawriter --entries menu terminal --profile "$profile" \
        --require-activation --output "$out" || exit 1
    python3 -m tools.takeover.additional --audit "$out" --require-activation || exit 1
done
```

每个账号各核对初始、柔和、染色与恢复四个阶段，同一阶段各启动两个新进程。菜单入口以 gtk-launch 使用原桌面文件，终端以普通 bash 执行程序名。每次须核实进程归属、标题、控件库、插件、会话配置和原图。识别首页的图案、标题、两个来源单选项和两个页脚按钮，在第二项标签中点击并核对两个指示器的选中标记互换，排除悬停和窗口其他区域大幅变化。不点击下一步，不选择文件、下载或写入设备。退出后确认没有后台实例。各入口的恢复结果与其自身初始值比较。

此项只核对固定版本的 X11 首屏和真实反馈。关于对话框、其他页面、下载与写盘行为均不能据此认定通过。GNOME 菜单点击、完整登录与快速重登使用独立的桌面实测。
