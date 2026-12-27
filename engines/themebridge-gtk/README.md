# ThemeBridge GTK

ThemeBridge 的 GTK 3 与 GTK 4 主题引擎。独立构建生成浅色 `themebridge-gtk` 和深色 `themebridge-gtk-dark`。通过[项目构建器](../../tools/BUILD.md)构建时，管理器为每个变体、强调色和明暗模式生成独立的 `ThemeBridge-*` 主题。

- [独立安装、预览和排查](README.zh-CN.md)
- [在隔离目录构建和验证](src/README.md)
- [ThemeBridge 管理器说明](../../README.md)

## 上游来源与署名

普通 GTK 4 的[基础样式](src/theme-light/gtk4/libadwaita.css)取自 GNOME libadwaita 1.10.0 的 `/org/gnome/Adwaita/styles/gtk.css`，沿用 [LGPL 2.1 或更新版本](LICENSE)。四处图标路径指向项目现有的符号图标。

本引擎基于 [lassekongo83 的 adw-gtk3](https://github.com/lassekongo83/adw-gtk3) 提交 `47922ed`，保留[上游版本记录](version)与[许可协议](LICENSE)。原项目把 [libadwaita](https://gnome.pages.gitlab.gnome.org/libadwaita/) 的外观移植到 GTK 3。GTK 3 的绘制能力与原生 libadwaita 有差异，尤其是圆角裁剪和表格选区。

[上游发布包](https://github.com/lassekongo83/adw-gtk3/releases/latest)、[Snap](https://snapcraft.io/gtk-theme-adw-gtk3)、[配色示例](https://github.com/lassekongo83/adw-colors)及[强调色工具](https://github.com/lassekongo83/adw-colors/tree/main/scripts/accent-color-change)属于原项目。要使用 ThemeBridge GTK，请从本仓库构建。

感谢上游贡献者 [@Pryka](https://github.com/Pryka)（Flatpak）、[@solopasha](https://github.com/solopasha)（Fedora）、[@dusansimic](https://github.com/dusansimic)（AUR）和 [@julianfairfax](https://github.com/julianfairfax)（[Debian 仓库](https://gitlab.com/julianfairfax/package-repo#how-to-add-repository-for-debian-based-linux-distributions)）。

| 上游示例 | 原始素材 |
|---|---|
| [浅色预览](images/preview-light.png) | [壁纸](https://i.imgur.com/kU8D1nV.png) |
| [深色预览](images/preview-dark.png) | [壁纸](https://old.reddit.com/r/wallpaper/comments/1f8hlcr/wavy_mountain_3840x2160/) |
| [自定义预览](images/preview-customized.png) | [壁纸](https://i.imgur.com/ZbyNlmh.png)、[Peninsula-dark 配色](https://github.com/lassekongo83/adw-colors/tree/main/themes/Peninsula-dark) |

上游的[历史问题](https://github.com/lassekongo83/adw-gtk3/issues?q=is%3Aissue)可用于追溯原始样式。本目录中的 [Snap 配置](snap/snapcraft.yaml) 从本地源码构建，供独立引擎测试使用。嵌套的 `.github/` 文件只适用于单独检出的引擎目录。
