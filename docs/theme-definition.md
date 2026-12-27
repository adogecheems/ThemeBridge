# 主题文件版本 2 草案

在 TB-43 任务分支，可以检查主题字段并查看每个变体最终继承的值。检查命令只读标准输入，不写入主题库，也不触发预览或应用。现行管理器和命令行仍使用[版本 1](theme-format.md)。

## 只改普通按钮的浅色底色

在任务工作树根目录运行以下命令。第一条输出[湖畔样例](../tests/fixtures/lakeside.tbtheme)的两个变体，第二条只输出“湖水”。两条命令都会先校验整份文件。

```sh
python3 tools/check_theme_definition.py < tests/fixtures/lakeside.tbtheme
python3 tools/check_theme_definition.py --variant water < tests/fixtures/lakeside.tbtheme
```

“薄雾”和“湖水”共用色板。两者的外观参数只差 `variants.water.controls.button.background.light` 这一个字段。

| 解析后的字段 | 薄雾 `mist` | 湖水 `water` |
|---|---|---|
| 浅色共享底色 `palette.light.button` | `#e6ebef` | `#e6ebef` |
| 浅色普通按钮 `controls.button.background.light` | `#e6ebef` | `#b9def5` |
| 深色普通按钮 `controls.button.background.dark` | `#314b60` | `#314b60` |

在副本中删除“湖水”的 `light` 字段并重新检查，浅色普通按钮会恢复为 `#e6ebef`。深色仍使用主题指定的 `#314b60`。当前命令展示解析值，控件像素和交互留给接入引擎后的对照测试。

## 字段与继承

文件使用 UTF-8 JSON，最大 64 KiB。顶层必须填写以下六项。禁止重复键和未列出的字段。

| 字段 | 内容 |
|---|---|
| `format` | 固定字符串 `"ThemeBridge"` |
| `version` | 整数 `2` |
| `id`、`name` | 主题标识和显示名称 |
| `defaults` | 主题共享设置，必须提供完整的 `palette` |
| `variants` | 1 至 12 个以标识为键的变体，各有唯一的 `name`，可选填 `description` |

标识以小写英文字母开头，最多 32 个字符，可含小写字母、数字和分隔用的单个连字符。名称最多 40 个可显示字符，说明最多 240 个，首尾不留空格。

主题和变体可以设置下列参数。先校验主题默认值，再逐个合并和校验变体。省略字段即继承，`null` 不能用来删除值。

- `metrics` 和 `mix` 逐字段采用[项目基础参数](../tokens.json)、主题默认值、变体覆盖值中最后指定的值。继续使用[尺寸与比例约束](theme-format.md#变体)，例如圆角不能大于控件高度的一半。
- `defaults.palette` 的 `light` 和 `dark` 都要包含 `window`、`base`、`view`、`text`、`muted`、`button`、`border`。变体可以只填写一个模式的某个色值。采用固定强调色时，合并后的两种模式都要有 `accent` 和 `ink`，全部省略则跟随系统。所有色值用 `#RRGGBB`。
- `drawingStyle` 指定绘制模板，变体可覆盖主题默认标识。检查命令只校验标识格式，保留未知模板供引擎诊断。
- `controls.button.background` 可以只指定 `light` 或 `dark`。每个模式依次查找变体控件值、主题控件值、该变体合并后的 `palette` 中的 `button`。普通按钮的覆盖不会回写色板。当前草案只开放这一项控件属性。

写错色值时，命令返回非零退出码，并在标准错误中指出字段，例如 `variants.water.controls.button.background.light`。版本 1 文件会收到版本错误，原文件保持不变。

## 接入条件

Adwaita 重构验收后，先按 TB-54 保存六框架的提交、构建、截图和耗时。随后将解析逻辑接入 Catalog、校验、生成器及 GTK 和 Qt 引擎，同步更换内置主题和示例。只保留一套主题格式。接入时保留作者显式指定的字段，避免把解析器补齐的底色当成对原生绘制的强制覆盖。

切换时同步更新版本故障样例，分别核对主题文件、部署配置、引擎能力和桌面集成记录的版本用途。TB-55 和 TB-56 还需通过实际预览、隔离应用和恢复来验证普通按钮以外的控件保持原样。
