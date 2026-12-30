# 离线定义设置页的导航项

从项目根目录运行下列命令。输入是完整的[设置导航主题](../tests/fixtures/navigation.tbtheme)，不会导入主题或启动桌面。

```sh
python3 tools/check_theme_definition.py --variant wide < tests/fixtures/navigation.tbtheme
```

设置侧栏中的每个导航项包含图标和文字。两者共用整项的背景、选区、轮廓与命中区。水平排列让图标靠近文字的起始边，纵向排列让图标在文字上方。布局方向和状态由实际控件提供。主题没有应用名、框架选择器或绘制脚本。

## 只改一个间隔

在版本 2 的 `defaults.controls` 中设置以下内容，两种排列都使用 8 个逻辑像素的间隔。

```json
{"navigation": {"base": "adwaita-1", "gap": 8}}
```

在 `variants.wide.controls` 中只覆盖水平排列，纵向仍用 8。删除覆盖即可恢复继承。

```json
{"navigation": {"horizontal": {"gap": 12}}}
```

当前基础样式为 `adwaita-1`。按基础样式、默认层通用项、默认层排列、变体通用项、变体排列依次合并。每层可省略任意尺寸，明确写 0 时保留 0。可用 `"gap": "@inset"` 引用同一排列中最终的内缩量。解析器拒绝未知字段、循环引用或越界的结果。`values` 给出最终值，`sources` 从声明路径追到所引用的字段。基础样式来源见[基础尺寸](../themebridge/visual.py)和[排列规则](../themebridge/navigation.py)。

| 字段 | 水平 | 纵向 | 作用 |
|---|---:|---:|---|
| margin / inset | 0 / 6 | 24 / 6 | 容器外距、列表内缩，各计一次 |
| minWidth / minHeight | 0 / 36 | 0 / 36 | 选区的最小宽度和高度 |
| paddingX / paddingY | 14 / 0 | 6 / 6 | 整项内部横向、纵向留白 |
| gap / rowGap | 8 / 2 | 8 / 2 | 图文间隔、相邻项的净距 |
| iconSize | 16 | 16 | 图标框边长 |
| stroke / radius | 0 / 6 | 0 / 6 | 普通描边宽度和选区圆角 |
| focusWidth / focusInset | 2 / 0 | 2 / 0 | 整项内侧的焦点线宽和内缩 |

长度使用 0 至 4096 的整数逻辑像素。`iconSize`、`focusWidth` 和 `minHeight` 至少为 1。可见区域受可用宽度和内容度量共同约束。

## 与既有主题的关系

沿用版本 2 的标识、变体、色板、普通按钮和严格字段检查。新增可选的 `controls.navigation`、按排列覆盖和尺寸引用。现有主题无需迁移，未声明导航的主题保持原有解析结果。导航定义当前用于离线验收。桌面引擎尚未消费该字段，导入时明确拒绝并保留原件，避免把未执行的规则显示为已应用。
