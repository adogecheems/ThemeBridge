# 构建 ThemeBridge

在仓库根目录执行以下命令。构建过程不需要网络，不更改桌面设置，也不向系统或用户的主题目录写入文件。

```sh
python3 tools/build.py
python3 tools/build.py --check
```

第一次运行需要准备以下开发工具。

- Python 3、Bash、Meson 1.3.2 或更新版本、Ninja 和 Dart Sass。
- GTK 模块需要 C11 编译器、GTK 3 和 GTK 4 开发文件，以及 GIO 和 GModule。GTK 4 设置布局要求运行时版本至少为 4.12。构建器读取 `CC`，默认使用 `cc`。
- C++17 编译器、GNU Make、pkg-config、GLib/GIO 开发文件，以及 Qt 5.15 和 Qt 6.10 或更新版本的开发文件。构建脚本使用 `qmake-qt5` 与 `qmake6`。安装 Pango 开发文件还可启用界面字体适配。
- 运行 Qt 预览时需要对应的 Qt 平台插件、Qt SVG 以及 Qt 6 的 Qt Quick Controls。GTK 运行时和管理器依赖见[项目说明](../README.md)。

默认检测 Qt 6 安装前缀下的 KF6 Kirigami Platform 开发文件。找到所需接口时同时构建可选插件，常规 Qt 插件无需链接 Kirigami。可用 `python3 tools/build.py --kirigami on` 要求构建，或用 `--kirigami off` 跳过。打包前用 `python3 tools/build.py --check --kirigami on` 核对产物。本机验证版本为 Kirigami 6.33 和 Kirigami Addons 1.16。

脚本首先查找 PATH 中的 `sass`，随后查找项目根目录和 `engines/themebridge-gtk` 各自的 `.build-tools/node_modules/.bin`。如果系统没有 Dart Sass，可以预先安装一份项目内副本。此步骤需要 npm 和网络。

```sh
npm install --prefix .build-tools --ignore-scripts --no-audit --no-fund --save-exact sass@1.97.3
```

可用 `JOBS=2 python3 tools/build.py` 限制编译并行度。单独运行 `python3 tools/tokens.py --check` 可检查源码中的生成文件是否同步。

## 从风格定义到主题

1. [风格目录](../themebridge/catalog.py) 载入 [tokens.json](../tokens.json) 和 [内置主题文件](../builtins/adwaita.tbtheme)。每份 `builtins/<id>.tbtheme` 使用与个人主题相同的[版本 2 格式](../docs/theme-format.md)。[解析器](../themebridge/definition.py)先校验 `defaults`，再合并各变体的参数，按模式保留显式控件色。文件损坏、版本错误、缺少默认变体或标识冲突都会中止构建。
2. 参数生成器写出默认 GTK 参数与供 Qt 引擎使用的完整风格表和校验表。ThemeBridge GTK 的 Meson 工程在临时源码副本中生成 `themebridge-gtk` 和 `themebridge-gtk-dark` 两个模板，提供原生主题目录和资源。构建器使用 Dart Sass 生成 GTK 3 的明暗样式和 GTK 4 的调整规则，再写入每个变体的参数。GTK 4 的 `accent-widgets.css` 从 `tokens.css` 加载当前变体需要的规则。四张模板样式表按内容共享，个人主题只引用需要的规则。
3. [ThemeBridge Qt](../engines/themebridge-qt/) 编译一组共享的插件，按当前风格切换参数。新增主题或变体后，重新构建即可更新 Qt 内置色板和尺寸。无需逐个修改构建命令或复制 Qt 插件。
4. 构建器核对所有注册主题的索引、强调色、GTK 3/4 参数、Qt 文件及程序。验证通过后才会发布到 `build/bundle/`。

[用户导入的主题](../docs/theme-format.md)在预览和应用时由已构建的引擎加载。构建脚本只读取项目内置定义，不打包个人主题。版本 2 直接替换版本 1，升级时须重新构建，并将管理器、内置主题与插件一同更新。个人主题请按[升级步骤](../docs/theme-format.md#从版本-1-升级)重新导入并应用。参数或生成器变更后先运行 `python3 tools/tokens.py`，将生成的源码与输入一起提交。

## 产物

| 相对路径 | 内容 |
| --- | --- |
| `build/bundle/.themebridge-import-v2` | 标识引擎支持版本 2 个人主题配置，打包时保留此隐藏文件 |
| `build/bundle/themes/` | Adwaita 三种变体各有九种强调色，每种颜色含浅色与深色 GTK 3/4 主题，共 54 个入口 |
| `build/bundle/gtk3/libthemebridge-gtk3.so` | GTK 3 事件模块，提供开关、标签页的按住反馈和键鼠切换时的按钮焦点提示，接管已识别的设置导航与表单 |
| `build/bundle/gtk4/modules/libthemebridge-loader.so` | GIO 引导模块，只检查进程中已有的 GTK 符号 |
| `build/bundle/gtk4/libthemebridge-gtk4.so` | GTK 4 设置页模块，按主题目录中的 `gtk-4.0/navigation.ini` 接管已识别的控件 |
| `build/bundle/gtk-shared/` | 按内容复用 GTK 3 基础样式和原生规则、GTK 4 模板和配色。两个版本共用图片目录 |
| `build/bundle/qt/qt5/styles/`、`build/bundle/qt/qt6/styles/` | 以 `ThemeBridgeQt` 加载的 `libthemebridgeqt5.so` 和 `libthemebridgeqt6.so` |
| `build/bundle/qt/qml/ThemeBridgeQt/` | Qt 6 Quick Controls 样式和 `Theme/libthemebridgeqttheme.so` 插件 |
| `build/bundle/qt/qt6/kf6/kirigami/platform/ThemeBridgeQt.so` | 可选的 Kirigami 平台插件，提供配色和尺寸 |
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

### 分包与精简组合

未指定组件时暂存完整发行包。加一次 `--component` 只暂存该包独占的文件，重复指定可模拟多个包合装。分包使用同一次完整构建。在发行版的依赖声明中让每个可选包依赖相同版本的核心，包括同一个打包修订号。推荐的默认安装包含前四个包。若构建了 Kirigami 插件，完整暂存会带上它，单独暂存 `qt` 不包含它。

| 组件 | 文件归属 | 运行依赖 |
| --- | --- | --- |
| `core` | CLI、内置定义、共享状态、诊断入口、部署和恢复 | Python 3、PyGObject、GIO、支持强调色的 GNOME 设置架构 |
| `manager` | 图形管理器、缩略图程序、图标、唯一的应用菜单入口 | 核心、GTK 4 和 libadwaita 类型库、PyCairo。缩略图需要 GTK 适配器 |
| `gtk` | GTK 适配器、模板生成器、主题与共享资源、预览及诊断程序、引擎许可 | 核心、GTK 3 和 GTK 4，预览和诊断需要对应类型库 |
| `qt` | Qt 适配器、两个 Widgets 插件、Quick 样式、预览及诊断程序、引擎许可 | 核心、Qt 5 和 6 Widgets、Qt SVG、Qt 6 Quick Controls，Quick 预览及诊断需要 qml6 |
| `kirigami` | Kirigami 平台插件与独立阅读清单 | 同版本 Qt 适配器和 KF6 Kirigami Platform，预览及诊断需要 qml6 和 Kirigami QML 模块 |

```sh
for component in core manager gtk qt; do
    python3 tools/stage_package.py --component "$component" --destdir "build/packages/$component"
done
python3 tools/stage_package.py --destdir build/qt-only --component core --component qt
build/qt-only/usr/bin/themebridge frameworks
python3 -m unittest discover -s tests -p test_split_package.py -v
```

已构建扩展时，运行 `python3 tools/stage_package.py --component kirigami --destdir build/packages/kirigami` 单独暂存。用 `python3 engines/themebridge-qt/kirigami/check.py` 在隔离目录检查三变体明暗、动态切换、应用自定颜色和高对比度。装有 Kirigami Addons 时加 `--formcard`，对照真实表单卡片与 Quick 控件。

将每个目录作为独立的包根目录，保留权限、隐藏文件和相对链接，安装时合并目录。单独的适配器包不带核心程序。不要在安装钩子中调用主题切换命令。测试按文件内容和链接目标对比所有已构建的分包与完整包，模拟增减适配器、保留外部设置、损坏插件和移除适配器后的恢复。

## 运行时验证

在可用的图形会话中运行 `tools/check-runtime.sh`。如需使用虚拟显示，可运行 `GDK_BACKEND=x11 xvfb-run -a tools/check-runtime.sh`。此项额外依赖 Python 的 PyGObject 及 GTK 3、GTK 4 类型库，Qt 测试还需 Qt 6 Quick 开发文件。

测试用 GTK 3 和 GTK 4 解析所有注册主题入口，并在 1× 与 2× 下[实测三个变体](../engines/themebridge-gtk/scripts/check-variants.py)的输入框、按钮、导航和卡片行。GTK 4 还会检查最小化、最大化和关闭按钮在常态、悬停和按下时的圆形底色与外层留白。再用 GTK 3 离屏窗口检查每个主题的表格选区。可通过 `JOBS` 限制窗口测试并行度。Qt 5、Qt 6 Widgets 和 Qt 6 Quick 测试在临时用户目录中切换 GNOME 设置，检查每个风格的运行时配色、动画和高对比度响应。

检测到 `xvfb-run` 时，运行时验证还会在专用 Xvfb 上自动对照三个变体的浅色 1× 阅读清单常态和[三栏分区](visual/README.md#场景)切换前后两帧。完整的明暗、双缩放、窄窗和交互使用[阅读清单整窗检查](visual/README.md#阅读清单整窗检查)。运行前确保有 Qt 5/6 XCB 平台插件和 `qml6`。

构建完成后，可用 `python3 -m unittest discover -s tests -p test_build.py -v` 在临时目录中测试缺少风格文件、GTK 参数不匹配等情况。

### GTK 设置页模块

构建为每个主题的 `gtk-3.0` 和 `gtk-4.0` 写入对应的 `navigation.ini`。预览和部署使用相同的资源生成器。GTK 3 复用事件模块，GTK 4 的引导目录与实际控件模块分开存放。分包时请保留两者的相对位置，避免在引导目录放入其他动态库。

在项目根目录执行 `python3 -m unittest tests.test_gtk_settings_runtime`。需要 C 编译器、两个版本的 GTK 开发文件和 Xvfb。独立窗口核对图文间隔、图标、行距及禁用态，也检查先访问文件系统的启动顺序、旁组不受影响、未启用主题和错误资源时的回退。仅加载 GIO 的进程不应额外引入 GTK。

桌面集成把 `GTK3_MODULES` 和 `GIO_EXTRA_MODULES` 写入同一份受管登录文件。两个列表分别保留已有路径。核对登录环境后，还需检查目标进程及真实控件。引导模块执行后可能已经卸载，单凭它的路径无法判断控件是否受管。

### GTK 3 按住反馈与按钮焦点

通过 `tools/check-visual.sh --case standard soft enhanced --framework gtk3 --apply --output build/gtk3-press` 对照明暗和双缩放。预览使用当前构建的模块。桌面集成在 `environment.d/99-themebridge-gtk3.conf` 中设置 `GTK3_MODULES`，沿用已有模块路径。GTK 3 启动后仅对加载 ThemeBridge 样式的开关和标签页提供按住状态，标签的颜色以同变体的 libadwaita 为准。

运行 `tools/check-visual.sh --focus --framework gtk3 --output build/gtk3-focus`，在阅读清单中先按 Tab，再点重置。模块会在最近一次按键约 3 秒后隐藏按钮焦点线，再按 Tab 仍有完整焦点线。加 `--high-contrast` 时预览使用系统主题并停用该模块。

升级旧部署时重新应用一次，完整退出登录会话后再登录。在原有模块列表的账号上检查 `printenv GTK3_MODULES`，第一个路径应指向上表中的模块，随后仍有原模块。用 GTK 3 应用按住开关、标签页，再松开，核对开关只切换一次、标签恢复悬停或选中底色。恢复后重新登录，确认原有列表和文件保持不变。不会继承该变量的应用可能只显示悬停反馈。

### GNOME Wayland 重新登录

在可注销的虚拟机中使用两个临时账号，分别验证全新环境和已有 Qt 配置。第二个账号在首次登录前准备 `~/.config/environment.d/80-existing.conf`，设置已有的 `QT_PLUGIN_PATH`、`QML_IMPORT_PATH`、`QT_STYLE_OVERRIDE` 和 `QT_QUICK_CONTROLS_STYLE`。可用带空格的目录和两段插件路径，原样式分别选 `Fusion` 和 `Basic`。保留文件副本，记录初始 GTK 主题与四个变量。

1. 在测试账号的 GNOME 设置中选择默认明暗模式和粉色强调色，再在项目根目录运行 `./bin/themebridge apply --style soft`。注销并等待该账号的旧会话和 systemd 用户管理器退出，再从 GDM 登录同一账号。用 `loginctl list-sessions` 和 `loginctl show-session <会话编号> -p Type` 核对会话编号已变，类型为 `wayland`。
2. 从桌面新开的终端进入项目根目录，运行下列命令。保留登录时继承的环境，直接启动样例。`status` 和预览会自行设置插件路径，无法单独证明登录继承。

   ```sh
   printenv QT_PLUGIN_PATH QML_IMPORT_PATH QT_STYLE_OVERRIDE QT_QUICK_CONTROLS_STYLE
   systemctl --user list-units '*themebridge*'
   build/bundle/samples/qt5 --diagnose
   build/bundle/samples/qt6 --diagnose
   QT_FORCE_STDERR_LOGGING=1 qml6 themebridge/samples/Diagnose.qml
   ```

3. 确认 `build/bundle/qt/` 下的 `qt6`、`qt5` 依次排在插件路径开头，`qml` 排在 QML 导入路径开头，原路径按原顺序各保留一次。两个样式变量均为 `ThemeBridgeQt`。三个样例的 `styleId` 均为 `soft`，回退原因均为空，Quick 还应报告 `loaded=true`。
4. 保持登录时自动启动的同步进程，在 GNOME 设置中先改为青色，再改为深色。每步核对 `gsettings get org.gnome.desktop.interface gtk-theme` 和 `~/.local/share/themes/` 中唯一受管链接，依次为 `ThemeBridge-soft-teal`、`ThemeBridge-soft-teal-dark`。再次运行三个样例。
5. 运行 `./bin/themebridge restore`，注销并重新登录。核对原 GTK 主题、四个变量和原配置文件均已恢复，手动选择的青色和深色保留。确认没有 ThemeBridge 同步进程、受管链接、登录配置和自启动项。

### 已应用变体与预览草稿

在图形会话中运行 `python3 tools/check-transitions.py`，或使用 `GDK_BACKEND=x11 xvfb-run -a python3 tools/check-transitions.py`。脚本使用独立用户目录和 GSettings 键文件，重复从标准切到柔和、染色、标准、海港晨潮、标准。每次对照管理器、命令行、引擎加载结果与首次应用前的设置。随后在另一个进程中应用个人主题，复测取消确认、清缓存、外部改色、切换明暗、保留草稿与恢复。

### 导入主题的验证

只读检查和解析单测可在构建前运行。命令从标准输入读取主题，输出[湖畔的继承结果](../docs/theme-definition.md)。导入版本 1 文件时会拒绝并保留原件。

```sh
python3 tools/check_theme_definition.py --variant water < tests/fixtures/lakeside.tbtheme
python3 -m unittest discover -s tests -p 'test_*definition*.py' -v
./bin/themebridge capabilities --effect button.background --json
```

能力查询的 `apiVersion` 应为 `2`，七个框架均列出 `button.background`。Kirigami 还提供 `card.background`、`card.radius`、`card.spacing` 和 `header.background`。此查询读取源码中的能力清单。核对已编译插件时请完成构建，再运行下面的检查。

```sh
python3 -m unittest discover -s tests -p test_theme_validation.py -v
python3 -m unittest discover -s tests -p test_packages.py -v
python3 -m unittest discover -s tests -p test_custom_gtk.py -v
tools/check-import-qt.sh
python3 tools/check-import-manager.py
python3 tools/check-reopen.py
```

第一项以同一批版本 2 样例核对 Python 与离屏 Qt 5/6 插件的校验结果和错误字段。个人主题的 `themebridge.json` 缺少版本号或仍为版本 1 时，Qt 应报告 `unsupported-version`，回退到 Adwaita 标准。修改[共享规则](../themebridge/rules.py)后，请重新生成参数并构建插件。[桌面恢复记录](../docs/architecture.md#文件和接口版本)仍使用版本 1。

接下来的两项验证旧文件的拒绝与保留、跨进程同步、部署恢复和 GTK 资源。Qt 检查在临时目录中运行离屏应用，核对湖畔普通按钮、海港、纸墨、Adwaita 三个变体及其导入副本，覆盖明暗、双缩放、高对比度和回退。

最后两项需要图形显示，可用 `xvfb-run -a`。导入检查模拟文件选择器返回结果，检查导入成功、取消和冲突提示，再预览、应用并恢复主题。还会同时移走 Qt 导入配置和 GTK 3 样式表、破坏 GTK 4 样式表，核对各框架报告的原因及修复后的结果。重新打开检查用另一个桌面集成实例切换变体和配色，核对管理器重新激活时的控件尺寸、样式导入、草稿和恢复。所有测试都使用隔离目录。

### 跨框架控件视觉回归

运行 `tools/check-visual.sh --output build/visual`，用独立 Xvfb 与 Qt 离屏窗口对照 GTK 3、GTK 4、原生 libadwaita、Qt 5/6 Widgets、Qt 6 Quick 和 Kirigami。只有未安装可选扩展时默认跳过 Kirigami，显式指定 `--framework kirigami` 则必须加载成功。打开 `build/visual/index.html` 按控件和交互状态查看差异。依赖、历史基线与回退场景见[视觉检查说明](visual/README.md)。

专门检查[普通按钮改色与还原](visual/button-cases.md)时，把 `--buttons` 放在首个参数位置，指定 `build/` 下尚不存在的目录。下面只改浅色字段，采集 1×，仍会复查深色模式。省略 `--scheme light --scale 1` 即覆盖两个改色字段和两种缩放。

```sh
tools/check-visual.sh --buttons --output build/buttons-light1 --scheme light --scale 1
```

先查看 `build/buttons-light1/summary.json` 中各阶段的 `errors` 和实测色值，再打开 `build/buttons-light1/light/after/index.html` 核对差异图。原始 `results.json` 会把预期改色也记为历史差异，详见[单字段影响检查](visual/impact.md)。整套主题在 API 切换前后的比对见[迁移基线](../docs/migration-baseline.md)。
