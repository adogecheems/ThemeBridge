# 独立构建 ThemeBridge GTK

需要 Meson 1.3.2 或更新版本、Ninja 和 [Dart Sass](https://github.com/sass/dart-sass/releases)。可使用仓库根目录的 [Sass 副本](../../../tools/BUILD.md)。运行检查还需 PyGObject、GTK 3 和 GTK 4 的类型库以及图形显示。

在仓库根目录执行。所有产物写入 `build/` 下的临时目录，检查程序读取临时数据目录，使用内存设置。

```sh
(
  set -eu
  mkdir -p build
  work=$(mktemp -d "$PWD/build/gtk-XXXXXXXX")
  export PATH="$PWD/.build-tools/node_modules/.bin:$PATH"
  engine=engines/themebridge-gtk
  meson setup "$work/obj" "$engine" --prefix=/usr --datadir=share -Daccent=blue
  meson compile -C "$work/obj"
  meson install -C "$work/obj" --no-rebuild --destdir "$work/stage"
  export HOME="$work" XDG_CONFIG_HOME="$work/config" XDG_CACHE_HOME="$work/cache"
  export XDG_DATA_HOME="$work/stage/usr/share" GSETTINGS_BACKEND=memory
  unset GTK_THEME
  python3 "$engine/scripts/check-theme.py"
  for scale in 1 2; do
    GDK_SCALE="$scale" python3 "$engine/scripts/check-tree-rows.py"
  done
)
```

`check-theme.py` 解析 `themebridge-gtk` 和 `themebridge-gtk-dark` 的 GTK 3、GTK 4 明暗样式入口。`check-tree-rows.py` 在 GTK 3 离屏窗口中检查选区，以 Pycairo 按设备缩放绘制，保留 2× 下的实际像素。无图形会话时，可在 Xvfb 中执行检查。运行独立安装脚本及对照原生控件的方法见[安装说明](../README.zh-CN.md)。

## 源文件

- [sass/](sass/) 保存 GTK 样式。[theme-light/](theme-light/) 和 [theme-dark/](theme-dark/) 分别组织浅色和深色构建。
- [index.theme.in](index.theme.in) 的主题标识取自 Meson 项目名，深色追加 `-dark`。项目构建器按变体替换该标识。
- [GTK 4 控件样式](theme-light/gtk4/accent-widgets.css) 使用 `--themebridge-gtk-token-*` 变量。修改共享设计参数后在仓库根目录运行 `python3 tools/tokens.py`，同步提交生成文件。
- [assets.svg](assets.svg) 保存图形源文件，[assets.txt](assets.txt) 列出导出的对象 ID。预生成图形位于 [assets/](assets/)。安装了 Inkscape Flatpak 时，可在 [scripts/](../scripts/) 下运行 [render-assets.sh](../scripts/render-assets.sh) 生成缺失的资源。
