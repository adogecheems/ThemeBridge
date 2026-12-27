# 检查版本 2 主题的继承结果

从项目根目录运行 [`check_theme_definition.py`](../tools/check_theme_definition.py)，可以在导入前查看每个变体的最终参数。它从标准输入读取 UTF-8 JSON，用与主题库相同的[解析器](../themebridge/definition.py)校验主题和继承关系。无需构建引擎，不写入主题库，不打开预览或更改桌面。

## 只改普通按钮的浅色底色

第一条命令输出[湖畔样例](../tests/fixtures/lakeside.tbtheme)的两个变体，第二条只输出“湖水”。`--variant` 接受文件中的变体键。即使只查看一个变体，命令也会校验整份文件。

```sh
python3 tools/check_theme_definition.py < tests/fixtures/lakeside.tbtheme
python3 tools/check_theme_definition.py --variant water < tests/fixtures/lakeside.tbtheme
```

“薄雾”和“湖水”共用色板。两者的外观参数只差 `variants.water.controls.button.background.light`。按[普通文字按钮底色的继承顺序](theme-format.md#普通文字按钮底色)，浅色各自取值，深色都继承 `defaults.controls.button.background.dark`。

| 解析后的字段 | 薄雾 `mist` | 湖水 `water` |
|---|---|---|
| `palette.light.button` | `#e6ebef` | `#e6ebef` |
| `controls.button.background.light` | `#e6ebef` | `#b9def5` |
| `palette.dark.button` | `#34404b` | `#34404b` |
| `controls.button.background.dark` | `#314b60` | `#314b60` |

## 删除覆盖并复查

下面的命令只在内存中删除“湖水”的浅色控件值，将修改后的主题传给检查工具。磁盘上的文件保持原样。

```sh
python3 - <<'PY' | python3 tools/check_theme_definition.py --variant water
import json
from pathlib import Path

theme = json.loads(Path("tests/fixtures/lakeside.tbtheme").read_text(encoding="utf-8"))
del theme["variants"]["water"]["controls"]["button"]["background"]["light"]
print(json.dumps(theme))
PY
```

“湖水”的浅色按钮恢复为 `#e6ebef`，深色仍为 `#314b60`。若要改为继承某个变体自己的色板，只需在该变体的 `palette.light.button` 指定色值，并确保两层 `controls` 都省略 `light`。这也会改变共用该底色的输入框。

## 从检查结果到实际画面

检查结果按变体键列出，补全两种模式的普通按钮底色。部署时只传递主题或变体显式指定的控件值。例如“薄雾”的部署配置只包含深色按钮覆盖，浅色由所选模板绘制。将检查结果中的两个值都写回 `controls` 会让两种模式都应用覆盖。请保留原始主题文件用于编辑和导入。

检查成功时退出码为 0。字段错误时退出码为 1，标准错误会指出路径，例如 `variants.water.controls.button.background.light`。请按[字段说明](theme-format.md#根据错误字段修改配置)修正。旧格式请按[升级步骤](theme-format.md#从版本-1-升级)另存副本。检查工具不核对个人主题库中的重名冲突，也不检测本机引擎是否已更新。

要核对实际控件，可用 [`--buttons` 测试](../tools/visual/button-cases.md)分别改动浅色和深色字段，检查六个框架中的预览、隔离应用与恢复。对照报告的判读方法见[单字段影响检查](../tools/visual/impact.md)。
