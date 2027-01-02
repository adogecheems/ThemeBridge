# 设置导航的状态和键鼠反馈

[设置导航](navigation.md)的水平与纵向排列共用一份状态声明。把下面的对象放到 `defaults.controls.navigation` 中的 `states` 字段。在 `variants.wide.controls.navigation.states` 中可按同样的结构单独改写字段。可离线检查，也可在[七端隔离设置页](settings-navigation.md)核对实际交互反馈。日常桌面尚未启用该字段。

```json
{
  "pressed": {"fill": "#345678", "text": "#ffffff"},
  "selected+pressed": {"fill": "#234567"},
  "focus": {"focus": "@ink"},
  "disabled": {"text": "@muted"}
}
```

## 同一项同时命中几条规则

每条规则可写填充 `fill`、文字 `text`、符号图标 `icon`、描边 `border` 与焦点颜色 `focus`。可以填 `#RRGGBB` 或引用最终明暗色板的 `@window`、`@base`、`@view`、`@text`、`@muted`、`@button`、`@border`、`@accent`、`@ink`。色板未固定强调色时，最后两项使用输入强调色的 `fill` 和当前明暗模式对应的颜色。

1. `normal` 只匹配常态。其他规则按名称中列出的全部条件匹配，顺序不限。同一层不能同时声明 `selected+pressed` 和 `pressed+selected`。
2. 先按相同条件逐字段合并，变体覆盖默认层。然后每个字段采用匹配条件最多的规则。例如上例的选中按下项使用 `#234567` 和白字，加上键盘焦点后保留两者。
3. 条件数相同且同一字段值不同，检查会列出冲突路径。比如为 `selected.fill` 和 `pressed.fill` 指定不同值，需写明 `selected+pressed.fill`。不依赖文件顺序。
4. 未改写的颜色取自最终色板和 `mix`。基底为窗口色，悬停、选中与选中悬停按同名权重混入强调色。柔和模板的未选中悬停混入文字色。两种按下权重由[共享计算](../themebridge/visual.py)给出。选中文字按 `selectedText` 混入强调文字色。失活或禁用时默认使用次要文字色。
5. 普通描边由 `stroke` 决定是否显示，焦点只在含 `focus` 的状态下显示，覆盖整项。高对比度优先使用明暗两套黑白配色，选中时反相，悬停和按下按 12% 和 25% 调整底色，忽略作者配色和额外染色。这是离线规则，原生画面和七端可读性仍需独立复核。

## 分别指定图标与文字

例如在 `defaults.controls.navigation` 中写入以下规则，选中时使用深蓝色图标，按住选中项时额外改变文字颜色。两种前景色都先从最终色板和选中、禁用等状态求值，再按各自的字段覆盖。省略任一字段时，该字段仍使用其原有状态色。高对比度会同时覆盖这两项。多色图像和用户内容保留原色。

```json
{
  "states": {
    "selected": {"icon": "#135e91"},
    "selected+pressed": {"text": "#60356d"}
  }
}
```

主题文件仍为版本 2。进程内部的导航参数在两个前景色完全相同时使用原有四色结构，出现不同颜色时改用含 `icon` 的五色结构。旧引擎遇到不支持的结构应明确报告回退。

## 复算 18 种状态

以下读数取自未修改的[导航样例](../tests/fixtures/navigation.tbtheme)的 `standard` 变体、浅色与蓝色强调色。每格依次为填充和文字。右侧状态名为 `selected` 或在左侧状态前加 `selected+`。可见焦点色为 `#0461be`，普通描边关闭。

| 未选中状态 | 未选中 | 已选中 | 焦点可见 |
|---|---|---|---|
| normal | #fafafb #2e2e32 | #cfe0f6 #164c83 | 否 |
| hover | #e2ecf8 #2e2e32 | #c3d9f5 #164c83 | 否 |
| pressed | #d9e6f7 #2e2e32 | #b7d2f3 #164c83 | 否 |
| focus | #fafafb #2e2e32 | #cfe0f6 #164c83 | 是 |
| hover+focus | #e2ecf8 #2e2e32 | #c3d9f5 #164c83 | 是 |
| pressed+focus | #d9e6f7 #2e2e32 | #b7d2f3 #164c83 | 是 |
| disabled | #fafafb #606066 | #cfe0f6 #606066 | 否 |
| inactive | #fafafb #606066 | #cfe0f6 #606066 | 否 |
| disabled+inactive | #fafafb #606066 | #cfe0f6 #606066 | 否 |

在项目根目录执行以下命令。每个排列的 `states` 列出作者覆盖项。求值结果的 `values`、`sources`、`visible` 分别给出最终色值、字段来源和可见性。色板和混色路径指向已合并的变体。事件记录中的 `activated` 表示该步是否触发操作。

```sh
python3 - <<'PY'
from pathlib import Path
from themebridge.definition import resolve_theme
from themebridge.navigation_states import STATES, evaluate, replay
from themebridge.rules import parse_json

tokens = parse_json(Path("tokens.json").read_text())
data = parse_json(Path("tests/fixtures/navigation.tbtheme").read_text())
variant = resolve_theme(data, tokens)["standard"]
row = variant["controls"]["navigation"]["horizontal"]
for state in STATES:
    print(evaluate(row, variant, tokens["accents"]["blue"], state))
for step in replay("enter press leave release keyboard key-down key-up pointer".split()):
    print(step)
PY
```

## 复验输入顺序

| 输入序列 | 应观察到的结果 |
|---|---|
| `enter press leave release` | 悬停、按下、恢复常态、保持常态。移出释放不选中 |
| `enter press leave enter release` | 移回后恢复按下，松开时选中并保留悬停 |
| `keyboard key-down key-up pointer keyboard` | 显示焦点、按下保留焦点、选中保留焦点、只留选区、恢复焦点 |
| `keyboard deactivate activate` | 窗口失活时隐藏焦点，重新激活时恢复 |
| `enter press disable release enable` | 禁用撤销按下，松开无效，启用后恢复悬停 |

`keyboard` 表示键盘焦点移入，`pointer` 表示切回鼠标且指针位置未改变。按下期间切换输入方式、收到 `cancel`、失去焦点 `blur` 或窗口失活都会撤销按下。`blur` 另会清除键盘焦点。可传 `selected=True` 从已有选区开始。该回放针对单个导航项，其他项之间的焦点路由由调用方提供。

## 七端单项颜色对照

在[已构建的真实设置页](settings-navigation.md)依次执行以下检查。每组包含原始主题、只改选中图标、只改选中文字。每种布局下的横排焦点、纵排焦点和鼠标选中状态分别保留原图、图文区域摘要与基线。正常模式下目标区域须出现指定前景色，另一部分的原始像素不应改变。高对比度下，两项覆盖都应被系统配色接替。

```sh
python3 -m tools.visual.navigation_ink build/ink-light
python3 -m tools.visual.navigation_ink build/ink-dark --dark --scale 2 --rtl --large-text
python3 -m tools.visual.navigation_ink build/ink-contrast --high-contrast
python3 -m tools.visual.navigation_ink build/ink-light --audit
```

单次试跑可加 `--framework qt6 --layout classic`。输出的 `ink.json` 会单列缺帧、回退或其他错误。此处只核对样例中可着色的单色符号，其他原色图像需独立复核。


## 独立导航预览与回退边界

在可导入设置导航的版本中，导入包含 `controls.navigation` 的个人主题后选择预览。阅读清单上方的导航展示当前清单和禁用的归档项。图标与标签属于同一控件。可单独在 `disabled.icon` 或 `disabled.text` 覆盖其前景。系统高对比度优先。libadwaita 沿用独立叠加样式，没有对应的单独预览窗口，需另开实际应用核实。

`capabilities --effect navigation.icon --effect navigation.text --effect navigation.font --json` 逐端列出识别范围、预览入口与字体回退。前两项适用于引擎可识别的导航标签和单色图标。字体族仍由系统或应用提供。Qt 共享排版只处理普通单行，显式多字体顺序、禁用字体合并、特殊字距或装饰、排版后仍缺字、多行和超过 1024 个 UTF-16 单元的文字交回原控件排版。缺少首选字体时，仍可用系统字体补齐。字形和图标资源可能随桌面变化。离线报告的 `navigationSupport` 给出上述范围，`engineSupport` 继续独立说明整套布局能力。

对照禁用颜色时，在独立显示中生成默认、只改图标和只改文字三份截图。以 `<框架>-base.png`、`<框架>-icon.png`、`<框架>-text.png` 放在同一目录。固定 1×、浅色、LTR，图标和文字基准色均为 `#303030`，分别仅将对应字段改成 `#b90038`。默认符号尺寸 16。运行 `python3 -m tools.visual.navigation_preview build/TB-60/preview/one`，逐框架读取整窗变化边界和实色像素。检查完整窗口，避免漏掉其他控件的颜色变化。
