# 构建 ThemeBridge

在仓库根目录执行以下命令。构建过程不需要网络，不更改桌面设置，也不向系统或用户的主题目录写入文件。

```sh
python3 tools/build.py
python3 tools/build.py --check
```

第一次运行需要准备以下开发工具。

- Python 3、Bash、Meson 1.3.2 或更新版本、Ninja 和 Dart Sass。
- C++17 编译器、GNU Make、pkg-config、GLib/GIO 开发文件，以及 Qt 5.15 和 Qt 6.10 或更新版本的开发文件。构建脚本使用 `qmake-qt5` 与 `qmake6`。安装 Pango 开发文件还可启用界面字体适配。
- 运行 Qt 预览时需要对应的 Qt 平台插件、Qt SVG 以及 Qt 6 的 Qt Quick Controls。GTK 运行时和管理器依赖见[项目说明](../README.md)。

脚本首先查找 PATH 中的 `sass`，随后查找项目根目录和 `engines/themebridge-gtk` 各自的 `.build-tools/node_modules/.bin`。如果系统没有 Dart Sass，可以预先安装一份项目内副本。此步骤需要 npm 和网络。

```sh
npm install --prefix .build-tools --ignore-scripts --no-audit --no-fund --save-exact sass@1.97.3
```

可用 `JOBS=2 python3 tools/build.py` 限制编译并行度。单独运行 `python3 tools/tokens.py --check` 可检查源码中的生成文件是否同步。

## 从风格定义到主题

1. [风格目录](../themebridge/catalog.py) 解析 [tokens.json](../tokens.json) 的默认参数和 [内置主题文件](../builtins/adwaita.tbtheme) 的明暗色板及变体参数，校验风格标识、颜色、混色比例与控件尺寸。构建器和管理器使用同一个目录计算 GTK 主题名。每份 `builtins/<id>.tbtheme` 使用与个人主题相同的版本 1 格式。文件损坏、缺少默认变体或标识冲突都会中止构建。
2. 参数生成器写出默认 GTK 参数与供 Qt 引擎使用的完整风格表。ThemeBridge GTK 的 Meson 工程在临时源码副本中生成 `themebridge-gtk` 和 `themebridge-gtk-dark` 两个模板，提供原生主题目录和资源。构建器使用 Dart Sass 生成 GTK 3 的明暗样式和 GTK 4 的调整规则，再写入每个变体的参数。GTK 4 的 `accent-widgets.css` 从 `tokens.css` 加载当前变体需要的规则。每份资源保留四张模板样式表，供个人主题选择。
3. [ThemeBridge Qt](../engines/themebridge-qt/) 编译一组共享的插件，按当前风格切换参数。新增主题或变体后，重新构建即可更新 Qt 内置色板和尺寸。无需逐个修改构建命令或复制 Qt 插件。
4. 构建器核对所有注册主题的索引、强调色、GTK 3/4 参数、Qt 文件及程序。验证通过后才会发布到 `build/bundle/`。

[用户导入的主题](../docs/theme-format.md)在预览和应用时由已构建的引擎加载。构建脚本只读取项目内置定义，不打包个人主题。旧版引擎可能使用相同的内置定义，更新源码后需重新构建一次。

## 产物

| 相对路径 | 内容 |
| --- | --- |
| `build/bundle/.themebridge-import-v1` | 标识引擎支持第 1 版主题配置 |
| `build/bundle/themes/` | Adwaita 三种变体各有九种强调色，每种颜色含浅色与深色 GTK 3/4 主题，共 54 份 |
| `build/bundle/qt/qt5/styles/`、`build/bundle/qt/qt6/styles/` | 以 `ThemeBridgeQt` 加载的 `libthemebridgeqt5.so` 和 `libthemebridgeqt6.so` |
| `build/bundle/qt/qml/ThemeBridgeQt/` | Qt 6 Quick Controls 样式和 `Theme/libthemebridgeqttheme.so` 插件 |
| `build/bundle/samples/` | Qt 5 和 Qt 6 Widgets 的原生预览程序 |
| `build/bundle/tokens.json`、`build/bundle/builtins/*.tbtheme` | 本次构建使用的共享参数与内置主题原文件 |

构建先在 `build/` 下的独立临时目录中完成。检查通过后，脚本只替换带有 `.themebridge-bundle` 标记的旧产物。请勿在该目录里存放自己的文件。编译失败时，原有产物仍可使用。

`--check` 检查已有输出中的参数和风格定义副本、主题索引、强调色、必要的样式文件、插件和预览程序。它不会编译或运行程序。Qt 插件及预览程序与本机的架构和 Qt 版本相关，换平台后请重新构建。

## 为发行包暂存文件

完成构建后，在仓库根目录执行以下命令。开发时直接运行 `./bin/themebridge`，可以跳过暂存。

```sh
python3 tools/stage_package.py --destdir build/package
build/package/usr/bin/themebridge styles
```

目标必须是项目 `build/` 下尚不存在或为空的子目录。脚本拒绝使用 `build/bundle/`、其子目录以及符号链接。重新打包请指定另一个空目录。脚本在临时目录核对产物，检查通过后才将文件放到目标目录，整个过程无需管理员权限。

把 `build/package/` 作为发行包的文件系统根目录，保留相对链接和隐藏文件。由包管理器负责安装、升级和卸载。安装时无需运行 `apply`，用户在管理器中自行选择何时应用主题。卸载前请先恢复桌面集成，以免主题链接、Qt 搜索路径或登录同步项指向已移除的文件。

| 包内路径 | 用途 |
| --- | --- |
| `/usr/lib/themebridge/` | 管理器、主题引擎、内置主题、预览程序和同步命令 |
| `/usr/bin/themebridge` | 指向管理器命令行入口的相对链接 |
| `/usr/share/applications/io.github.themebridge.Manager.desktop` | 系统应用菜单入口 |
| `/usr/share/icons/hicolor/scalable/apps/io.github.themebridge.Manager.svg` | 应用菜单和管理器共用的图标 |
| `/usr/share/licenses/themebridge/` | GTK 和 Qt 引擎的许可文件 |

## 运行时验证

在可用的图形会话中运行 `tools/check-runtime.sh`。如需使用虚拟显示，可运行 `GDK_BACKEND=x11 xvfb-run -a tools/check-runtime.sh`。此项额外依赖 Python 的 PyGObject 及 GTK 3、GTK 4 类型库，Qt 测试还需 Qt 6 Quick 开发文件。

测试用 GTK 3 和 GTK 4 解析所有注册主题入口，并在 1× 与 2× 下[实测三个变体](../engines/themebridge-gtk/scripts/check-variants.py)的输入框、按钮、导航和卡片行。GTK 4 还会检查最小化、最大化和关闭按钮在常态、悬停和按下时的圆形底色与外层留白。再用 GTK 3 离屏窗口检查每个主题的表格选区。可通过 `JOBS` 限制窗口测试并行度。Qt 5、Qt 6 Widgets 和 Qt 6 Quick 测试在临时用户目录中切换 GNOME 设置，检查每个风格的运行时配色、动画和高对比度响应。

构建完成后，可用 `python3 -m unittest discover -s tests -p test_build.py -v` 在临时目录中测试缺少风格文件、GTK 参数不匹配等情况。

### 导入主题的验证

```sh
python3 -m unittest discover -s tests -p test_theme_validation.py -v
python3 -m unittest discover -s tests -p test_packages.py -v
python3 -m unittest discover -s tests -p test_custom_gtk.py -v
tools/check-import-qt.sh
python3 tools/check-import-manager.py
```

第一项以同一批版本 1 样例核对 Python 与离屏 Qt 5/6 插件的校验结果和错误字段。修改 [共享规则](../themebridge/rules.py) 后，先运行 `python3 tools/tokens.py` 并重新构建，确保插件使用新的校验表。接下来的两项验证跨进程同步、部署恢复和 GTK 资源。Qt 检查在临时目录中运行离屏应用，比较海港、Adwaita 三个变体及其导入副本的实际控件色板与尺寸。最后一项需要图形显示，可用 `xvfb-run -a`。它模拟文件选择器返回结果，检查导入成功、取消和冲突提示，再预览、应用并恢复主题。还会同时移走 Qt 导入配置和 GTK 3 样式表、破坏 GTK 4 样式表，核对三个报告各自的原因及修复后的结果。所有测试都使用隔离目录。

### 跨框架控件视觉回归

运行 `tools/check-visual.sh --output build/visual`，用独立 Xvfb 与 Qt 离屏窗口对照 GTK 3、GTK 4、原生 libadwaita、Qt 5/6 Widgets 和 Qt 6 Quick。打开 `build/visual/index.html` 按控件和交互状态查看差异。依赖、历史基线与回退场景见[视觉检查说明](visual/README.md)。
