# TB-55 湖畔普通按钮改色用例

在工作树根目录运行，输出须用 `build/` 下的新目录，避开 `build/bundle/`。工具只读取[湖畔样例](../../tests/fixtures/lakeside.tbtheme)和项目参数，用 [TB-43 解析器](../../docs/theme-definition.md)核对数据，不导入或应用主题。

```sh
python3 -B tools/visual/button_cases.py --output build/TB-55/cases
python3 -B -m unittest discover -s tests -p 'test_button_cases.py' -v
```

每组按 `before`、`after`、`restored` 分目录保存同名文件，例如 `build/TB-55/cases/light/after/lakeside.tbtheme`。始终选湖畔 `lakeside` 的湖水 `water` 变体，每次只加载一个文件。

| 组 | 唯一新增的输入字段 | 修改前 | 修改后 | 删除后 |
|---|---|---|---|---|
| 浅色 | `variants.water.controls.button.background.light` | `#e6ebef` | `#b9def5` | `#e6ebef` |
| 深色 | `variants.water.controls.button.background.dark` | `#314b60` | `#604474` | `#314b60` |

浅色组沿用样例的改色值，删除后继承共享色板。深色组三个阶段都保留样例的浅色覆盖，删除深色字段后继承主题控件默认值，深色色板仍为 `#34404b`。每组分别检查原始输入和全部变体的解析值，另一模式、薄雾变体和共享色板均须不变。删除覆盖后两层都须完整还原。

## 后续交给 TB-56 的对照

引擎接入版本 2 后，在各自隔离的预览和应用环境中固定构建、强调色、字体和缩放，确认实际加载湖水。按[视觉回归流程](README.md)分别采集 1× 和 2×，同一模式下以 `before` 为基线。

- 比较 `after` 时，将对应模式的历史对照报告交给 `tools.visual.impact`，使用默认普通按钮规则。常态 `button-normal` 必须变化，另取样核对上表底色。允许同一按钮其他状态随底色变化。主按钮、输入框、选区等其他控件的各状态须不变。
- 比较 `restored` 或检查未修改的模式时，所有帧均须与基线一致。此时用完整历史对照，不要求按钮发生变化。

本阶段仅验证数据。六框架实际加载、控件截图和交互仍待联测。
