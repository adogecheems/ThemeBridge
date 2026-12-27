# 检查单个主题字段的影响

在同一构建、配色、字体和缩放下，只改一个主题字段。先按[视觉回归说明](README.md)保留修改前的结果，修改后用 `--baseline` 指向该目录。采集器会把预期内的历史差异也标为失败。保留完整报告，在项目根目录用以下命令复核修改后的 `results.json`。

```sh
python3 -m tools.visual.impact build/after/results.json \
    --case teal/light/1x/enhanced --framework gtk3 gtk4 qt5 qt6 quick
```

- `--case` 填报告内的完整场景名，可列出多个。每个场景与每个指定框架都要有完整的历史对照。示例限定 TB-42 的五个主题后端。省略 `--framework` 时还要求有加载叠加样式的 `libadwaita`。原生 `adw` 是应保持不变的参考，不能代替它。
- 以普通按钮底色为例，默认要求 `button-normal` 有超出报告容差的像素，允许同一按钮其他状态变化。其余控件的任何状态变化都算失败。加上 `--control button --state pressed` 则只允许按下态变化，且该状态必须变化。
- 退出码 0 表示所选范围通过，1 表示目标未生效或有无关变化，2 表示输入无效、缺测、探针异常或其他对照失败。按输出的场景、框架、控件和状态在原报告查看差异图。

工具只读历史像素统计，按当前采集器的常规帧清单检查。高对比度、故障回退、只采常态或搜索框的场景不适用。它不能证明源文件只改了一处或底色符合指定色值，仍需核对源文件和截图。运行 `python3 -m unittest discover -s tests -p 'test_visual_impact.py' -v` 可用临时报告复现成功与故障，不涉及版本 2 主题的实际应用。
