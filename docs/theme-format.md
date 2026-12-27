# ThemeBridge 主题文件

## 导入一套主题

在“主题库”标题栏左侧点击带加号的“导入主题”按钮，打开本地 `.tbtheme` 文件。主题库立即选中第一个变体。可在“外观”切换明暗，再到“控件预览”并排比较各框架。导入会保存主题，撤销只放弃桌面外观草稿。点击“应用”并确认后才会更新桌面。

![在主题库中导入海港](import.png)

可以直接试用以下两个文件，也可以复制其中一个，修改主题标识、名称和色值后另存。

| 示例 | 配色 | 变体 |
| --- | --- | --- |
| [海港](../examples/harbor.tbtheme) | 青绿与深海蓝，独立指定浅色和深色强调色 | 晨潮、涌浪 |
| [纸墨](../examples/paper.tbtheme) | 米色与暖灰，强调色跟随 GNOME | 阅读 |

从项目根目录也可以使用命令行。以下操作会把配置加入个人主题库，打开的预览使用临时设置。

```sh
./bin/themebridge import examples/harbor.tbtheme
./bin/themebridge styles
./bin/themebridge preview gtk4 --style user-harbor-daybreak
./bin/themebridge preview qt6 --style user-harbor-swell --scheme prefer-dark
```

使用已安装的新版管理器即可导入主题，无需安装编译工具。如果在引擎更名前用旧版应用过主题，请先用原管理器[恢复桌面集成](../README.md#应用和恢复)，再使用新版。引擎更名后自动安装的管理器副本可[单独迁移](../README.md#迁移旧版自动安装的副本)。

## 从内置 Adwaita 制作个人主题

[Adwaita](../builtins/adwaita.tbtheme) 和上面两个示例使用同一格式。复制文件，把顶层 `id` 改为 `my-adwaita`，`name` 改为“我的配色”，再编辑 `palette` 或 `variants`。在管理器中导入副本即可预览，无需重新构建。保留原有变体键时，命令行可用 `--style user-my-adwaita-soft` 选择“柔和”。

内置主题随程序提供。开发版定义位于项目的 `builtins/`，发行包的定义位于 `/usr/lib/themebridge/builtins/`。直接导入同名主题会提示冲突。请在其他位置编辑个人副本，保留安装目录中的受管文件。

## 编写版本 1 配置

文件是 UTF-8 JSON，扩展名为 `.tbtheme`，最大 64 KiB。一份文件定义一个独立主题和 1 到 12 个变体。只接受下表列出的字段，禁止重复键。配置中无需填写 CSS、脚本、路径或插件。控件的布局、行为和动画由各框架的引擎提供。

| 顶层字段 | 含义 |
| --- | --- |
| `format` | 固定字符串 `"ThemeBridge"` |
| `version` | 整数 `1` |
| `id` | 主题标识，如 `harbor`。导入后作为文件名 |
| `name` | 在主题库显示的名称，如“海港”。不可与内置或已导入主题重名 |
| `palette` | 包含 `light` 和 `dark` 两套色板，同一主题的变体共用 |
| `variants` | 以变体标识为键的对象。第一个变体作为初始选择 |

主题与变体标识均以小写英文字母开头，最多 32 个字符。可以包含小写英文字母、数字和分隔用的单个连字符。个人主题的命令行标识按 `user-主题标识-变体标识` 生成，须全局唯一。名称最多 40 个可显示字符，说明最多 240 个，首尾不留空格。

### 色板

浅色、深色色板各需七个 `#RRGGBB` 色值。建议在两种明暗模式下都检查正文、选区和按钮的可读性。

| 键 | 主要用途 |
| --- | --- |
| `window` | 窗口背景、侧栏底色 |
| `base` | 卡片、弹出面板和标题栏底色 |
| `view` | 文档、列表和内容区域 |
| `text` | 主要文字 |
| `muted` | 辅助文字 |
| `button` | 常规按钮和输入框 |
| `border` | 边框和分隔线 |

**跟随系统强调色**时，两套色板都省略 `accent` 和 `ink`。**固定强调色**时，两套色板都要加上这两个字段。`accent` 用于开关和选中背景等，建议选择搭配白字仍清晰的颜色。`ink` 用于强调文字。固定配色在管理器中显示色值，应用时保留 GNOME 原强调色。命令行显式给 `apply` 传入 `--accent` 仍会更改系统偏好。

### 变体

每个变体只需填写 `name`，同一主题中不能重名。可选的 `description` 用于悬停说明。`metrics` 和 `mix` 只需填写希望改变的值，其余继承 [基础参数](../tokens.json)。

| 分组 | 可用参数 | 取值 |
| --- | --- | --- |
| `metrics` | `radius` 控件圆角、`cardRadius` 卡片圆角、`controlHeight` 控件高度、`barHeight` 标题栏高度 | 逻辑像素，整数，最大 256 |
| `mix` | `surface` 表面染色、`hover` 悬停、`selected` 选区、`selectedHover` 选区悬停、`selectedText` 选中文字 | 整数百分比，0 到 100 |

控件圆角至少为 4，不超过卡片圆角及控件高度的一半。控件高度至少为 26，且不能超过标题栏高度。各框架会保留原生控件的最小尺寸和特殊绘制，个别控件的实际外观会有差异。

### 根据错误字段修改配置

例如，导入海港时出现 `variants.swell.metrics.radius`，请检查“涌浪”的控件圆角。写成 `16.0` 或 `1.6e1` 都会被拒绝，应写成整数 `16`。圆角还受卡片圆角与控件高度限制，省略的尺寸按继承值参与比较。任何一个变体出错，整份主题都不会写入主题库。

在 `./bin/themebridge status` 中，Qt 报告的字段来自已部署的 `themebridge.json`。该文件只包含一个变体，因此同一圆角会显示为 `metrics.radius`。色板路径与源文件相同，例如 `palette.dark.ink`。检查原始主题时，固定强调色须同时为两套色板提供 `accent` 和 `ink`。配置缺失或 JSON 无法解析时，诊断会说明原因，可能没有具体字段。

### 绘制风格和引擎能力

变体可用 `drawingStyle` 选择绘制模板。标识的格式与变体键相同。变体键决定命令行 `--style` 和部署目录，绘制标识决定画法。下面两个变体继承同一组尺寸、混色和色板。

```json
{
  "plain": {"name": "普通搜索框", "drawingStyle": "standard"},
  "tinted": {"name": "透色搜索框", "drawingStyle": "enhanced"}
}
```

| 绘制标识 | 规则 |
| --- | --- |
| `native` | 标准。继承系统按钮、搜索框、选区和焦点，保留显式调整 |
| `relaxed` | 柔和。按控件高度和圆角放宽独立按钮与输入框，普通分组列表行随高度增减留白 |
| `tinted` | 染色。标签栏跟随表面染色比例，导航、列表、标签页和切换按钮按状态叠色 |
| `standard` | 使用普通输入框底色 |
| `enhanced` | 以 10% 的文字色叠在下方背景上 |
| `soft` | 沿用透色底，在 GTK 和 libadwaita 中将图标向内移动 4 个逻辑像素。Qt 保留原有间距 |

复制内置 Adwaita 时，保留各变体的 `drawingStyle` 和 `mix` 即可沿用相应外观。前三种模板中，GTK 4 对照[内置色板](../builtins/adwaita.tbtheme)逐项处理，参考值跟随系统。只改深色 `window` 就只覆盖深色下使用该角色的背景，未改的文字、强调色等继续由系统提供。高对比度优先。染色按下态的强调色比例取 `2 × selectedHover - selected`，限制在 0% 到 100% 之间。

后三种模板保留旧版个人主题的绘制方式。内置变体标识 `enhanced` 现在显示为“染色”，使用 `tinted` 模板。Qt Quick 的 `SearchField` 自动使用对应模板。Qt Widgets 的 `QLineEdit` 需由应用[标记为搜索框](../engines/themebridge-qt/README.md#通用控件扩展)，普通输入框保持原样。

省略该字段时，尺寸、混色和色板与当前内置变体完全一致的副本沿用对应画法，其他旧主题使用普通输入框底色。若提供了合法但未知的标识，引擎保留原变体及其参数，改用 `enhanced` 模板，并给出 `unknown-drawing-style`。在 `status` 中，Qt 会分别说明已加载的主题和回退后的绘制模板。非法标识会在导入时指出错误字段。旧版管理器可能拒绝带新字段的文件，请先更新管理器和引擎。

```sh
./bin/themebridge capabilities --style user-harbor-daybreak
./bin/themebridge capabilities --framework gtk4 --effect button.hover --effect button.gradient
./bin/themebridge capabilities --style soft --framework quick --json
```

`--style` 在能力查询中默认选标准。`--drawing-style` 可模拟另一种模板，`--effect` 可重复指定要检查的效果。引擎 API 与主题文件分别编号，当前均为版本 1。查询描述本版引擎提供的效果，主题文件仍只接受本页列出的字段。高对比度和关闭动画等系统设置优先。

JSON 中的 `apiVersion` 是引擎接口版本，`styleId` 是变体标识。`requestedDrawingStyle`、`drawingStyle` 和 `drawingFallbackReason` 分别记录请求、选定模板和回退原因。`frameworks` 按 `gtk3`、`gtk4`、`libadwaita`、`qt5`、`qt6` 和 `quick` 列出结果。每项的 `effects` 是支持的效果，`unsupportedEffects` 列出不能实现的请求并标注 `unsupported-effect`，`fallback` 说明保留哪种默认画法。旧模板 `soft` 会自动检查 `search.inset`。不支持单个效果时，其他效果继续生效。

## 保存、冲突与恢复

- 导入的副本保存在 `$XDG_CONFIG_HOME/themebridge/themes/<id>.tbtheme`，默认使用 `~/.config/themebridge/themes/`。若配置和数据目录设为同一位置，副本改存到该目录下的 `themebridge-themes/`，与部署文件分开。原文件可以移走。重复导入相同配置会选中已有主题，不产生副本。
- 同一标识已对应不同内容时会停止导入。若要保留两个版本，给新版本设置不同的 `id` 和 `name`。格式错误不会覆盖已保存的主题。
- “恢复并移除桌面集成”会移除主题链接和生成的个人主题资源，保留程序、内置主题和导入的配置。若要从个人主题库移除某个主题，先切换到其他主题并应用，再关闭管理器，把对应配置移出上述目录后重新打开。
