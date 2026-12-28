# 检查单个主题字段的影响

在同一构建、配色、字体和缩放下，只改一个主题字段。先按[视觉回归说明](README.md)保留修改前的结果，修改后用 `--baseline` 指向该目录。采集器会把预期内的历史差异也标为失败。保留完整报告，在项目根目录用以下命令复核修改后的 `results.json`。

```sh
python3 -m tools.visual.impact build/after/results.json \
    --case teal/light/1x/enhanced --framework gtk3 gtk4 qt5 qt6 quick kirigami
```

- `--case` 填报告内的完整场景名，可列出多个。每个场景与每个指定框架都要有完整的历史对照。示例检查六个可独立预览的框架。省略 `--framework` 时检查七个框架，包含加载叠加样式的 `libadwaita`，仅跳过报告的 `uninstalledFrameworks` 中标为未安装的可选框架。复核旧报告时请显式指定当时的框架。原生 `adw` 是应保持不变的参考，不能代替它。
- 以普通按钮底色为例，默认要求 `button-normal` 有超出报告容差的像素，允许同一按钮其他状态变化。其余控件的任何状态变化都算失败。加上 `--control button --state pressed` 则只允许按下态变化，且该状态必须变化。
- 退出码 0 表示所选范围通过，1 表示目标未生效或有无关变化，2 表示输入无效、缺测、探针异常或其他对照失败。按输出的场景、框架、控件和状态在原报告查看差异图。

工具只读历史像素统计，按当前采集器的常规帧清单检查。高对比度、故障回退、只采常态或搜索框的场景不适用。它不能证明源文件只改了一处或底色符合指定色值，仍需核对源文件和截图。运行 `python3 -m unittest discover -s tests -p 'test_visual_impact.py' -v` 可用临时报告复现成功与故障，不涉及版本 2 主题的实际应用。

## 实测湖畔改色与还原

构建后从项目根目录启动。使用一次完整命令，或用多个新目录分批执行。下例第二条只改浅色字段，只采集 1×。

```sh
tools/check-visual.sh --buttons --output build/TB-56/full
tools/check-visual.sh --buttons --output build/TB-56/light1 --scheme light --scale 1
```

入口使用与常规视觉回归相同的临时用户目录、Xvfb 和离屏插件。先用[湖畔用例](button-cases.md)核对单个字段，再以相同的主题和变体标识分次导入修改前、修改后、删除后的文件。每阶段重新生成预览资源，实际应用后检查恢复结果和导入文件。每次仅改一个明暗字段，另一模式也需复测。

- 改动模式下的普通按钮常态必须变化。按钮左右两侧各取 8 × 8 个逻辑像素，常态底色必须与该阶段的解析值完全一致。悬停、按下和焦点反馈可随底色变化，禁用态须与改色前逐像素一致。
- 校验各框架的控件尺寸。Kirigami 还需核对平台插件加载和选区卡片记录。主按钮、输入框、选中行和其他无关控件逐像素对比。另一明暗模式、改动模式的高对比度和删除覆盖后的所有控件都须保持原样。隔离应用与同次预览始终逐像素一致。
- 查看 `summary.json` 中的提交、目标色、各框架取样、目标变化、恢复记录及异常。分阶段查看 `light/after/index.html` 等报告，按字段要求标记失败。`results.json` 和 `capture.log` 保留原采集器把所有历史差异记为超限的统计，供 `tools.visual.impact` 独立复核。

```sh
python3 -m tools.visual.impact build/TB-56/full/light/after/results.json \
    --case teal/light/1x/lakeside teal/light/1x/applied-lakeside
```
