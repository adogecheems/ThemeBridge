# ThemeBridge 主题文件

[设置导航的离线定义](navigation.md)复用此格式。含 `controls.navigation` 的文件当前可用命令行检查，桌面导入暂不支持。

## 导入一套主题

在“主题库”标题栏左侧点击带加号的“导入主题”按钮，打开本地 `.tbtheme` 文件。主题库立即选中第一个变体。点击“预览控件”可并排比较各框架，配色跟随 GNOME。撤销会放弃当前选择，保留导入的主题。点击“应用”并确认后才会更新桌面。

![在主题库中导入海港](import.png)

可以直接试用以下文件，也可以复制其中一个，修改主题标识、名称和色值后另存。

| 示例 | 配色 | 变体 |
| --- | --- | --- |
| [海港](../examples/harbor.tbtheme) | 青绿与深海蓝，独立指定浅色和深色强调色 | 晨潮、涌浪 |
| [纸墨](../examples/paper.tbtheme) | 米色与暖灰，强调色跟随 GNOME | 阅读 |
| [湖畔](../tests/fixtures/lakeside.tbtheme) | 只给湖水的浅色普通文字按钮换色，两个变体共用深色按钮底色 | 薄雾、湖水 |

从项目根目录也可以使用命令行。以下操作会把配置加入个人主题库，打开的预览使用临时设置。

```sh
./bin/themebridge import examples/harbor.tbtheme
./bin/themebridge styles
./bin/themebridge preview gtk4 --style user-harbor-daybreak
./bin/themebridge preview qt6 --style user-harbor-swell --scheme prefer-dark
```

使用已安装的新版管理器即可导入主题，无需安装编译工具。如果在引擎更名前用旧版应用过主题，请先用原管理器[恢复桌面集成](../README.md#应用和恢复)，再使用新版。引擎更名后自动安装的管理器副本可[单独迁移](../README.md#迁移旧版桌面集成)。

## 从版本 1 升级

**版本 2 直接替换版本 1。** 导入旧文件会提示“version 不受支持，请使用整数 2”，原文件保持不变。加载主题库时会跳过个人目录中的旧文件，其他有效主题仍可用。已应用的旧资源不会随导入自动更新。仍可按原有[桌面集成记录](architecture.md#文件和接口版本)恢复受管设置。

1. 在[个人主题目录](#保存冲突与恢复)外另存一份副本，保留原件。若目录内已有同一 `id` 的旧文件，请为副本选择新的 `id` 和 `name`，避免占用同一路径。
2. 在副本中把 `version` 改为整数 `2`，将原顶层 `palette` 移到 `defaults.palette`，去掉原来的顶层键。保留变体键和各自的参数。旧副本若依赖自动识别内置画法，请明确填写[绘制模板](#绘制风格和引擎能力)。
3. 更新管理器和引擎。开发版请[重新构建](../tools/BUILD.md)，也可在导入前[只读检查](theme-definition.md)。导入副本并预览，确认后重新应用，生成与新版引擎匹配的个人主题资源。

`migrate` 只处理旧版自动安装的程序和桌面集成，不会转换主题文件。无需编辑桌面恢复记录或生成的 `themebridge.json`。

## 从内置 Adwaita 制作个人主题

[Adwaita](../builtins/adwaita.tbtheme) 和上面三个示例使用同一格式。复制文件，把顶层 `id` 改为 `my-adwaita`，`name` 改为“我的配色”，再编辑 `defaults` 或 `variants`。在管理器中导入副本即可预览，无需重新构建。保留原有变体键时，命令行可用 `--style user-my-adwaita-soft` 选择“柔和”。

内置主题随程序提供。开发版定义位于项目的 `builtins/`，发行包的定义位于 `/usr/lib/themebridge/builtins/`。直接导入同名主题会提示冲突。请在其他位置编辑个人副本，保留安装目录中的受管文件。

## 编写版本 2 配置

使用扩展名为 `.tbtheme` 的普通文件，内容为 UTF-8 JSON，最大 64 KiB。每份文件定义一套主题和 1 到 12 个变体。以下六个顶层字段全部必填。各层均拒绝重复键和未知字段。主题只包含数据，控件绘制由各框架的引擎提供。

| 顶层字段 | 含义 |
| --- | --- |
| `format` | 固定字符串 `"ThemeBridge"` |
| `version` | 整数 `2` |
| `id` | 主题标识，如 `harbor`。导入后作为文件名 |
| `name` | 在主题库显示的名称，如“海港”。不可与内置或已导入主题重名 |
| `defaults` | 主题默认值，必须包含完整的 `palette`。可选填 `drawingStyle`、`metrics`、`mix` 和 `controls` |
| `variants` | 以变体标识为键的对象。第一个变体作为初始选择 |

主题与变体标识均以小写英文字母开头，最多 32 个字符。可以包含小写英文字母、数字和分隔用的单个连字符。个人主题的命令行标识按 `user-主题标识-变体标识` 生成，须全局唯一。名称为 1 到 40 个可显示字符，说明为 1 到 240 个，首尾不留空格。

下面是一份可直接导入的主题。“清晨”只改浅色普通文字按钮，“夜读”只改深色内容区。未指定的模式和字段沿用默认值。

```json
{
  "format": "ThemeBridge",
  "version": 2,
  "id": "desk",
  "name": "书桌",
  "defaults": {
    "palette": {
      "light": {
        "window": "#f6f8fa", "base": "#ffffff", "view": "#ffffff",
        "text": "#172430", "muted": "#586675", "button": "#e6ebef", "border": "#ccd5dc"
      },
      "dark": {
        "window": "#1e262e", "base": "#29343f", "view": "#192128",
        "text": "#f1f5f9", "muted": "#b6c2cc", "button": "#34404b", "border": "#465361"
      }
    },
    "controls": {"button": {"background": {"dark": "#314b60"}}}
  },
  "variants": {
    "morning": {
      "name": "清晨",
      "controls": {"button": {"background": {"light": "#b9def5"}}}
    },
    "reading": {
      "name": "夜读",
      "palette": {"dark": {"view": "#131a20"}}
    }
  }
}
```

### 色板

`defaults.palette.light` 和 `defaults.palette.dark` 各需七个 `#RRGGBB` 色值。变体的 `palette` 按模式、按字段覆盖。上例的 `variants.reading.palette.dark.view` 保留了其他深色色值和整套浅色色板。

| 键 | 主要用途 |
| --- | --- |
| `window` | 窗口背景、侧栏底色 |
| `base` | 卡片、弹出面板和标题栏底色 |
| `view` | 文档、列表和内容区域 |
| `text` | 主要文字 |
| `muted` | 辅助文字 |
| `button` | 按钮和输入框等控件共享的底色 |
| `border` | 边框和分隔线 |

**跟随系统强调色**时，两套色板都省略 `accent` 和 `ink`。**固定强调色**时，两套色板都要包含这两个字段。主题默认值和各变体合并后的色板都要满足这一规则。若默认跟随系统，可在某个变体中一次补齐四个色值。若默认已固定，变体可单改一个色值，其余继承。

`accent` 用于开关和选中背景等，建议选择搭配白字仍清晰的颜色。`ink` 用于强调文字。这类主题在管理器中标为“固定配色”，只跟随系统明暗模式。

### 变体

每个变体只需填写 `name`，同一主题中不能重名。可选的 `description` 用于悬停说明。其余可选字段与 `defaults` 相同。`metrics` 和 `mix` 按字段先取[基础参数](../tokens.json)，再用主题默认值和变体值依次覆盖。删除某个字段即恢复继承，不能用 `null` 清空。

| 分组 | 可用参数 | 取值 |
| --- | --- | --- |
| `metrics` | `radius` 控件圆角、`cardRadius` 卡片圆角、`controlHeight` 控件高度（[单行表单](settings-navigation.md#运行边界)按字号取下限）、`barHeight` 标题栏高度 | 逻辑像素，整数，最大 256 |
| `mix` | `surface` 表面染色、`hover` 悬停、`selected` 选区、`selectedHover` 选区悬停、`selectedText` 选中文字 | 整数百分比，0 到 100 |

控件圆角至少为 4，不超过卡片圆角及控件高度的一半。控件高度至少为 26，且不能超过标题栏高度。各框架会保留原生控件的最小尺寸和特殊绘制，个别控件的实际外观会有差异。

### 普通文字按钮底色

`controls.button.background` 可只写 `light`、只写 `dark` 或两者都写，色值为 `#RRGGBB`。每种模式独立取值，按下列顺序使用第一个已指定的值。

1. `variants.<变体>.controls.button.background.<模式>`
2. `defaults.controls.button.background.<模式>`
3. 该变体合并后的 `palette.<模式>.button`

上例中“清晨”的浅色普通按钮为 `#b9def5`，删除 `light` 后继承 `#e6ebef`。两种变体的深色按钮都用 `#314b60`，共享深色底色仍为 `#34404b`。只想改普通按钮时请用 `controls`，这样输入框、主按钮和选区保持原样。

只有启用的独立普通文字按钮使用这项覆盖。引擎在底色中分别混入 6% 和 22% 的前景色，生成悬停和按下反馈。支持过渡的按钮悬停时采用 200 毫秒的缓出动画，系统关闭动画时直接显示终态。禁用、纯图标、扁平、切换和窗口控制按钮保留各自的样式。高对比度优先。

未指定控件色时，[只读检查](theme-definition.md)会列出继承色，引擎仍可沿用原生绘制。显式写入与共享底色相同的值仍算覆盖。

### 普通文字按钮渐变、外阴影与输入框内阴影

在 `defaults` 或变体中加入 `controls`。以下示例为浅色按钮叠加从上向下的渐变和外阴影，为浅色单行输入框添加内阴影。

```json
{
  "controls": {
    "button": {
      "gradient": {
        "light": {"direction": "down", "from": "#ffffff", "to": "#9bbadc", "opacity": 80}
      },
      "outerShadow": {
        "light": {"x": 0, "y": 2, "blur": 4, "color": "#14273e", "opacity": 35}
      }
    },
    "entry": {
      "innerShadow": {
        "light": {"x": 0, "y": 1, "blur": 3, "color": "#14273e", "opacity": 30}
      }
    }
  }
}
```

三项可单独声明。每项至少指定 `light` 或 `dark` 之一。同项同模式由变体整组替换默认值，另一模式独立继承。每组的示例字段均为必填。颜色使用 `#RRGGBB`，`opacity` 是 0 到 100 的整数百分比，设为 0 可关闭继承的效果。缺省沿用原画法。

- `gradient.direction` 的取值为 `down`、`up`、`right` 或 `left`。沿该方向从 `from` 过渡到 `to`，叠在普通按钮底色上。悬停时叠加前景反馈，按下时反转渐变并收起外阴影，松开后恢复。
- `x` 和 `y` 控制阴影偏移，向右和向下为正，范围均为 −8 到 8。`blur` 为 0 到 12 的模糊半径。三项都用整数逻辑像素。外阴影受可绘制区域限制。输入框的内阴影留在圆角内，焦点线在其上方。
- 高对比度、禁用控件、主按钮、切换按钮和搜索框保留原绘制。

### 普通按钮与开关的过渡

在 `defaults` 或某个变体中声明时长。版本 2 的字段值均为 0 到 2000 的整数毫秒，两种明暗模式共用，按控件独立继承。显式的 0 关闭对应过渡，省略时沿用默认模板。系统关闭动画优先于主题。

```json
{"controls": {"button": {"transition": 240}, "switch": {"transition": 120}}}
```

`button.transition` 设置普通文字按钮的悬停底色过渡。`switch.transition` 控制 Qt 中由引擎绘制的开关滑块，在 GTK 中控制轨道底色。GTK 的滑块位移由原生控件计时。查询时分别使用同名效果。系统关闭动画或控件缺少相应能力时保留终态颜色、焦点和光影。

Qt Widgets 的普通开关采用引擎提供的 `themeBridgeSwitch` 结构标记。普通复选框、工具条按钮、滚动条与进度提示保留原时序。能力查询中的 `switch.animation` 报告现有开关反馈，`switch.transition` 报告可配置的部分。JSON 的 `transitionLimits` 列出框架限制，`transitionFallback` 说明关闭后的静态反馈。

### 根据错误字段修改配置

先校验 `defaults`，再校验每个变体。即使所有变体都覆盖了某个错误的默认值，整份文件也会被拒绝。导入海港时若出现 `variants.swell.metrics.radius`，请检查“涌浪”的控件圆角。写成 `16.0` 或 `1.6e1` 都会被拒绝，应写成整数 `16`。圆角还受卡片圆角与控件高度限制，省略的尺寸按继承值参与比较。

在 `./bin/themebridge status` 中，Qt 报告的字段来自已应用记录里的 `selection.profile`，只包含一个变体。同一圆角会显示为 `metrics.radius`，深色强调文字会显示为 `palette.dark.ink`。请回到源文件的变体或 `defaults` 中查找对应字段。部署配置缺失或 JSON 无法解析时，诊断可能没有具体字段。缺少版本号或版本不受支持时，Qt 报告 `unsupported-version`，回退到 Adwaita 标准。

### 绘制风格和引擎能力

`variants.<变体>.drawingStyle` 优先于 `defaults.drawingStyle`，标识的格式与变体键相同。变体键决定命令行 `--style` 和部署目录，绘制标识决定画法。内置变体 `standard`、`soft`、`enhanced` 分别使用 `native`、`relaxed`、`tinted`。

| 绘制标识 | 规则 |
| --- | --- |
| `native` | 标准。继承系统按钮、搜索框、选区和焦点，保留显式调整 |
| `relaxed` | 柔和。按控件高度和圆角放宽独立按钮与输入框，普通分组列表行随高度增减留白。工具栏沿用紧凑尺寸，悬停使用中性前景 |
| `tinted` | 染色。浏览区、卡片、标签栏和侧栏按区域分级染色，导航、列表、标签页和切换按钮按状态叠色 |
| `standard` | 搜索框使用普通输入框底色 |
| `enhanced` | 搜索框以 10% 的文字色叠在下方背景上 |
| `soft` | 搜索框沿用透色底，在 GTK 和 libadwaita 中将图标向内移动 4 个逻辑像素。Qt 保留原有间距 |

要沿用内置 Adwaita 的外观，请保留相应变体的 `drawingStyle`、尺寸和混色参数。使用前三种模板时，GTK 和 Qt 按明暗模式、颜色角色分别对照[原生参考色板](../themebridge/visual.py)。与基准相同的值跟随系统，修改内置主题不会重设这个基准。例如，只改深色 `window` 就只覆盖深色下使用该角色的背景，未改的文字、强调色等继续由系统提供。

在 `relaxed` 和 `tinted` 中，交互比例取自 `mix`。未选中项按下时使用 `hover` 与 `selected` 的平均值，取整时半数向上。选中项按下时取 `2 × selectedHover - selected`，限制在 0% 到 100% 之间。

`mix.surface` 控制区域染色强度。窗口底色取其四成，浏览区、卡片、独立栏、侧栏和活动标签按[共享比例](../themebridge/visual.py)分别计算。结果按整数百分比四舍五入，上限 100%。例如使用 15% 时，窗口和浏览区各混入 6%，侧栏混入 18%。各区域从自己的原始底色开始混合。文档和编辑控件继续使用正文底色。某个明暗模式下显式改动 `palette.window`、`palette.view` 或 `palette.base`，对应的窗口、浏览区或卡片优先采用所设底色。参见[内置变体的区域配色](architecture.md)。

Qt Quick 的 `SearchField` 自动使用对应模板。Qt Widgets 的 `QLineEdit` 需由应用[标记为搜索框](../engines/themebridge-qt/README.md#通用控件扩展)，普通输入框保持原样。

- 两层都省略时使用 `standard` 模板，搜索框使用普通输入框底色。即使参数与内置变体完全相同，也不会自动推断模板。
- 标识合法但未知时，保留变体和主题参数，使用 `enhanced` 模板，报告 `unknown-drawing-style`。`status` 中的 Qt 诊断会分别说明已加载的主题和回退后的模板。
- 标识格式非法时，导入失败并指出错误字段。

在项目根目录运行以下命令。第一条使用上文导入的海港，第二条同时查询支持和不支持的效果，第三条模拟未知模板，第四条只检查 Kirigami 的卡片间距。

```sh
./bin/themebridge capabilities --style user-harbor-daybreak
./bin/themebridge capabilities --framework gtk4 --effect button.gradient --effect button.innerShadow
./bin/themebridge capabilities --drawing-style future --framework quick --json
./bin/themebridge capabilities --framework kirigami --effect card.spacing --json
```

能力查询省略 `--style` 时选中内置 Adwaita 标准，模板为 `native`。`--drawing-style` 可模拟另一种模板，`--effect` 可重复指定。当前 `apiVersion` 为 `2`。查询列出引擎提供的效果，主题文件只能填写本页开放的字段。例如 `button.hover` 表示支持悬停反馈，当前不能在 `controls` 中单独指定悬停色。高对比度和关闭动画等系统设置优先。

JSON 中的 `apiVersion` 是引擎接口版本，`styleId` 是变体标识。`requestedDrawingStyle`、`drawingStyle` 和 `drawingFallbackReason` 分别记录请求、选定模板和回退原因。`frameworks` 按 `gtk3`、`gtk4`、`libadwaita`、`qt5`、`qt6`、`quick` 和 `kirigami` 列出结果。每项的 `effects` 是支持的效果，`unsupportedEffects` 列出不能实现的请求并标注 `unsupported-effect`，`fallback` 说明保留哪种默认画法。旧模板 `soft` 会自动检查 `search.inset`。不支持单个效果时，其他效果继续生效。

Kirigami 继承普通 Quick 控件的效果，另提供卡片底色 `card.background`、圆角 `card.radius`、间距 `card.spacing` 和标题栏底色 `header.background`。这些名称仅用于能力查询。卡片间距随控件高度变化，应用指定的颜色和贴边卡片的形状由应用或组件决定。未安装扩展时仍可查询设计能力，实际可用操作以 `frameworks` 为准。

## 保存、冲突与恢复

- 导入的副本保存在 `$XDG_CONFIG_HOME/themebridge/themes/<id>.tbtheme`，默认使用 `~/.config/themebridge/themes/`。若配置和数据目录设为同一位置，副本改存到该目录下的 `themebridge-themes/`，与部署文件分开。原文件可以移走。重复导入相同配置会选中已有主题，不产生副本。
- 同一标识已对应不同内容时会停止导入。若要保留两个版本，给新版本设置不同的 `id` 和 `name`。格式错误不会覆盖已保存的主题。
- “恢复并移除桌面集成”会移除主题链接和生成的个人主题资源，保留程序、内置主题和导入的配置。若要从个人主题库移除某个主题，先切换到其他主题并应用，再关闭管理器，把对应配置移出上述目录后重新打开。
