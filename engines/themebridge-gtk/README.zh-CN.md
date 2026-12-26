# ThemeBridge GTK 独立安装与预览

本引擎基于 [adw-gtk3](https://github.com/lassekongo83/adw-gtk3) 的 `47922ed`。普通 GTK 3 和 GTK 4 程序可使用浅色 `themebridge-gtk` 与深色 `themebridge-gtk-dark`。如需使用 ThemeBridge 管理器，按[项目说明](../../README.md)构建即可。仅验证引擎可使用[隔离构建步骤](src/README.md)。

## 独立安装与换色

以下命令从仓库根目录执行，将两个独立主题写入当前用户的 `~/.local/share/themes/`。安装脚本不会切换桌面主题。后续命令均在引擎目录下执行。

```sh
cd engines/themebridge-gtk
./scripts/install-local.sh
python3 scripts/check-theme.py
```

需要 Meson、Ninja 和 Dart Sass。如果没有系统 Sass，安装脚本会用 npm 把固定版本的 Sass 安装到项目内的 `.build-tools`。验证与预览需要 PyGObject 和对应的 GTK 运行库。

安装时读取 GNOME 强调色。更换强调色后重跑安装脚本，再重启应用。也可直接指定颜色，例如 `./scripts/install-local.sh purple`。可选值为 blue、teal、green、yellow、orange、red、pink、purple 和 slate。色板来自本机 libadwaita 1.10 的 AdwAccentColor，包括明暗模式分别使用的文字色。Meson 默认配置仍使用蓝色。

## 强调色与原生 GTK 4 应用

独立主题和默认的标准增强在标题栏、工具栏和侧栏混入 10% 强调色。通过管理器切换变体时，标准保留原色，柔和混入 5% 强调色。导航选中项、分组标题和标签页使用适配明暗模式的文字色。按钮、菜单、滚动条和进度条分别区分悬停、按下或选中等状态。普通滚动条使用 4 像素宽的中性滑块，悬停时加宽至 8 像素并使用强调色，保留完整的拖动区域。文档背景与警告、错误等状态色保持原样。

普通主操作按钮（`suggested-action`）单独调整底色，提升白字可读性。GTK 3 构建时预先计算底色，GTK 4 与 libadwaita 在绘制时读取强调色，都将常态底色的相对亮度限制在 0.134 以内，为悬停时叠加 10% 白色留出余量。按下时改为叠加 20% 近黑色。九种预设在浅色和深色下的常态、悬停和按下白字对比度均达到 4.5∶1。应用自绘按钮和自定义颜色不在这一保证范围内。

普通 GTK 4 主题已包含 `accent-widgets.css`。原生 libadwaita 应用会自行加载样式。若希望它们也使用这些配色，可在 `~/.config/gtk-4.0/gtk.css` 的开头加入下面这一行。路径相对于该文件，适用于默认的用户配置目录。保留原有的其他规则。

```css
@import url("../../.local/share/themes/themebridge-gtk/gtk-4.0/accent-widgets.css");
```

这条用户级导入对读取该文件的 GTK 4 程序都有效。它使用应用提供的强调色变量，在 GTK 4 高对比度模式下停用。若要关闭此覆盖或移走主题，先删除该导入行并重启应用。样式位于 `src/theme-light/gtk4/accent-widgets.css`，浅色和深色主题共用。

## 对比与排查

```sh
GTK_THEME=themebridge-gtk python3 scripts/preview.py
GTK_THEME=themebridge-gtk-dark python3 scripts/preview.py
```

预览是独立的 GTK 3 示例，使用模拟数据，不会读写同步配置。主要检查侧栏与设置卡片、表头与单元格进度条、开关、数字输入框和按钮。修改入口位于 `src/sass/widgets/`，libhandy 卡片位于 `src/sass/_libhandy.scss`，程序专用规则位于 `src/sass/_apps.scss`。

内置主题和自绘控件可以自行决定外观。GIMP 可在首选项中选择 System 主题来使用系统样式。用 GTK_THEME 测试时，先完全退出该应用，避免命令被已运行的实例接收。

## 移除独立主题

若在桌面设置中选用了这两个独立主题，先切换回原主题，并撤销手动添加的 CSS 导入。再将 `~/.local/share/themes/` 下的 `themebridge-gtk` 和 `themebridge-gtk-dark` 移到备份目录，重新打开应用。管理器部署的 `ThemeBridge-*` 主题请通过[恢复流程](../../README.md#应用和恢复)处理。

## 与原生 GTK 4 对照

`scripts/compare.py` 使用同一份布局和示例数据，分别加载 GTK 3 主题和 GTK 4 的 libadwaita。两边都可以加 `--dark`、`--details` 和 `--measure`，最后一个选项会打印控件尺寸。GTK 4 对照需要已安装 libadwaita 的 Python 绑定。

```sh
python3 scripts/compare.py 3 --measure
python3 scripts/compare.py 4 --measure
```

标准标题栏高 46 像素，普通按钮与输入框高 34 像素，菜单项高 32 像素。常驻滚动条占用 14 像素宽度，悬停时滑块加宽，内容区域保持原位。较大的字体和应用自己指定的尺寸可能改变控件高度。

普通浮动窗口使用 15 像素圆角，卡片、菜单和独立滚动区域使用 12 像素，按钮、输入框、侧栏选项与标签使用 9 像素。最大化、平铺、全屏和不支持透明的窗口保留直角。GTK 3 无法统一裁剪所有独立绘制的子窗口，直接绘制到边缘的程序仍可能出现方角。GTK 4 的标准 GtkColumnView 按整行绘制选中圆角。GTK 3 的 `GtkTreeView` 按单元格绘制。主题使用圆形渐变和矩形拼出选区，在相邻单元格的留白内补齐接缝，只在整行首尾显示 6 像素圆角。悬停、选中、非活动窗口及连续多选都保留整行轮廓。紧凑布局按实际留白缩小圆角。水平滚动时，滚出视口的行首或行尾会被裁切。使用独立样式的 `.source-list`、特殊渲染器和应用自绘背景可能保留自己的外观。

安装后可运行 `python3 scripts/check-tree-rows.py`，在浅色和深色中用 GTK 3 离屏窗口检查列重排、隐藏列以及首尾圆角和列间衔接。测试需要可用的图形显示环境，也可在 Xvfb 下运行。
