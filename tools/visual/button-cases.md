# 湖畔普通按钮改色与还原

用[湖畔](../../tests/fixtures/lakeside.tbtheme)的“湖水”变体检查 `controls.button.background`。每次只增加一个明暗模式的字段，再删除它。所有命令在项目根目录执行，输出请使用 `build/` 下尚不存在的新目录，避开 `build/bundle/` 和符号链接。

| 改动的字段 | 修改前 `before` | 修改后 `after` | 删除后 `restored` |
|---|---|---|---|
| `variants.water.controls.button.background.light` | `#e6ebef` | `#b9def5` | `#e6ebef` |
| `variants.water.controls.button.background.dark` | `#314b60` | `#604474` | `#314b60` |

浅色组删除覆盖后继承共享色板。深色组三个阶段都保留样例的浅色覆盖，删除深色字段后继承主题的控件默认值，深色色板仍为 `#34404b`。详见[继承结果](../../docs/theme-definition.md)。

## 只核对数据

无需编译引擎。第一条命令生成六份同名主题，按模式和阶段分目录保存，例如 `build/button-inputs/light/after/lakeside.tbtheme`。它会比较源数据和全部变体的解析值，确认另一模式、“薄雾”和共享色板均未改变，删除覆盖后完整还原。第二条运行生成工具的单元测试。两者都不会导入或应用主题。

```sh
python3 -B tools/visual/button_cases.py --output build/button-inputs
python3 -B -m unittest discover -s tests -p 'test_button_cases.py' -v
```

## 实测七个框架

完成[构建](../BUILD.md)并准备[视觉检查依赖](README.md)后，可任选一条命令。`--buttons` 须放在首位。第一条只改浅色字段，采集 1×。第二条分别改浅色和深色字段，采集 1× 和 2×。两条命令都会生成自己的 `inputs/`，可以跳过前面的数据生成步骤。

```sh
tools/check-visual.sh --buttons --output build/buttons-light1 --scheme light --scale 1
tools/check-visual.sh --buttons --output build/buttons-full
```

默认包含已安装的 Kirigami，未安装时检查其余六个框架。每个阶段都在临时用户目录里导入 `user-lakeside-water` 对应的主题，固定青色强调色，分别采集预览与隔离应用，恢复后核对导入文件。`--scheme` 选择要改动的字段。每组都会复查未改动的模式，以及改动模式下的高对比度。

- 普通文字按钮常态底色须与表中数值一致，改色时须有像素变化。工具从按钮两侧各取样 8 × 8 个逻辑像素，避开文字、焦点线和圆角。
- 同一按钮的悬停和按下等反馈可随底色变化。主按钮、输入框、选区等其他控件逐像素保持一致，各控件尺寸不变。
- 未改动的模式、高对比度和删除覆盖后的画面须与改色前一致。各阶段的隔离应用和预览也须逐像素一致。

## 复核报告

以第一条命令为例，先看 `build/buttons-light1/summary.json` 中各阶段的 `errors`、`colors`、`changes` 和 `deployments`，再打开 `build/buttons-light1/light/after/index.html` 查看差异图。原始 `results.json` 与 `capture.log` 保留采集器按历史基线统计的差异，包含预期的按钮改色。

可用以下命令单独复查改色后的预览和应用。它要求普通按钮常态发生变化，因此只用于改动模式的 `after` 阶段。检查删除覆盖后的结果时，请查看 `restored` 阶段的完整对照。更多选项与退出码见[单字段影响检查](impact.md)。

```sh
python3 -m tools.visual.impact build/buttons-light1/light/after/results.json \
    --case teal/light/1x/lakeside teal/light/1x/applied-lakeside
```
