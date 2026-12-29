# 综合样例的测量与性能复核

TB-170 提供 Python 函数，供回放和联合报告在核实加载、页面、对象及状态后调用。这里的手工标注只用于验证量法。真实的设计预期需单独复核，旧引擎截图仅作现状记录。

在仓库根目录用已有的 PyCairo 运行独立测试，无需显示服务器。

```sh
python3 -m unittest discover -s tests -p test_workspace_measure.py -v
```

## 几何和事件

所有矩形用窗口内逻辑坐标 `[x, y, width, height]`，右边和下边不包含在内。弹窗单独使用自己的原图和原点。调用者在步骤记录中保留运行、构建、框架、场景、步骤、对象、原图路径、倍率及窗口原点。

```python
from tools.visual.workspace import measure

# obj 和 container 分别取自回放实测的 objects 对象和容器外框。
obj = {"rect": [6, 8, 120, 36], "icon": [20, 18, 16, 16],
       "text": [44, 18, 40, 16], "baseline": 30}
container = [0, 0, 132, 80]
actual = measure.layout_metrics(obj, container)
expected = {"outer.left": 6, "padding.left": 14, "gap": 8,
            "rect.height": 36, "text.left": 44, "baseline": 30}
geometry = measure.check_geometry(expected, actual)
plan = {"icon": {"hit": [21, 20], "target": "row"}}
observed = {"icon": {"hit": [21, 20], "target": "row"}}
events = measure.check_hits(plan, observed)
```

- `layout_metrics` 输出 `rect`、`icon`、`text`、`clip`、`focusRect` 的 `left/top/right/bottom/width/height`，还有 `hit.x`、`hit.y` 与 `baseline`。缺少的输入不会补写。可分别量取嵌套容器和底部按钮的外距。
- `outer` 从容器量到选区，`padding` 从选区量到图文联合框，`focusPadding` 从焦点外框量到图文联合框。负值说明内容越界。图文间隔 `gap` 随 `direction="ltr"`、`"rtl"` 或 `"vertical"` 沿相应方向测量。
- `check_geometry` 对全部预期字段严格比较，固定偏移 1 像素也会报错。`check_hits` 同时核对实际点击位置和接收对象。为内沿、外沿、图标、文字和子操作各列一个点。实测无接收者用 `target=None`，未采到事件则省略该项。样例返回的建议点击点不能替代事件记录。
- 各检查返回 `status` 与 `checks`。逐项有 `expected`、`actual`、`delta` 和 `status`，差值为实测减预期。总状态按缺测 `missing`、视觉或事件偏差 `difference`、通过 `pass` 的顺序汇总。缺测时差值为空，其他项继续保留。缺图、空白图、错误倍率、越界、无效输入和空检查计划会抛出异常，回放须记录为采集失败。

## 原图

```python
samples = {"sidebar.blank": {"point": [12.5, 56], "rgb": [200, 220, 240]}}
colors = measure.check_colors("focused.png", (132, 80), 2, samples)
focus = measure.check_focus("before.png", "focused.png", (132, 80), 2, [6, 8, 120, 36], 2)
```

两个函数复用现有 PNG 读取检查。画布传逻辑宽高，1× 与 2× 分开调用。纯色取样用包含该逻辑点的物理像素，任一 RGB 通道差大于 1 即报偏差。侧栏上、中、下和空白处分别标注，避开文字、圆角与阴影。官方原生图的逐像素零差异检查仍单独执行。

`check_focus` 的最后两个参数为独立标注的焦点外框和逻辑线宽。两帧须固定滚动、选中、动画和鼠标状态，只改变键盘焦点。四边各取 1/4、1/2、3/4 三条截线，从预期外沿再向外 1 个逻辑像素处向中心扫描。沿用现有 `consistency.focus_span` 的通道变化阈值 12，记录首段变化的外沿和线宽。例子中的 `left.2` 为左边中线上的外沿，`left.2.width` 为对应线宽。未见色带属于已采图中的视觉偏差。单独核对焦点框是否包住图文。这种量法适用于直边实线和稳定的帧对。虚线、圆角穿过截线、低对比度变化或其他动画干扰时须另附原图人工复核。

仅截图推断的边缘可用 `check_edges({"left": 20}, {"left": 41}, 2, reasons={"left": "半透明边缘取整到下一个物理像素"})`。保留物理原值、逻辑偏差与逐项说明。解释过且绝对偏差不超过 1 逻辑像素的项标为 `explained`，其余差异照常报错。`check_focus` 支持相同的 `reasons` 参数。复核者要确认说明有原图佐证，不能用截图解释消除真实布局偏差。

## 性能

按[试行预算](../../../../docs/visual-roadmap.md#性能预算)在独立计时回放中采集，排除构建、截图与测试工具开销。每次运行以唯一标识关联原始日志，下面是函数接收的单次数据示例。时间单位为毫秒，内存为字节，系统负载用同一口径的非负数。

```python
run = {
    "id": "cold-warm-001", "version": "旧版提交", "load": 0.5,
    "environment": {"machine": "机器一", "framework": "gtk3", "layout": "classic",
                    "scenario": "settings", "renderer": "cairo", "refreshHz": 60,
                    "font": "Sans 11", "scale": 2, "data": "v1", "actionCount": 3},
    "coldMs": 120, "warmMs": 70, "feedbackMs": 7, "completeMs": 45,
    "idleBytes": 60000000, "peakBytes": 80000000,
    "scroll": {"intervalsMs": [16, 18, 16], "repaintsMs": [5, 6, 5]},
    "resize": {"intervalsMs": [16, 16, 16], "repaintsMs": [6, 7, 7]},
    "selection": {"intervalsMs": [16, 16, 16], "repaintsMs": [4, 3, 5]},
}
```

`summarize_batch(runs)` 统计同一环境、同版的运行列表。每次分别计算超过刷新周期的帧占比和重绘耗时 P95（最近秩），再对每项取各次中位数。缺值、无正耗时或无有效序列时保留缺项，原始记录和按次结果都可查看。短样本只验证统计逻辑，正式对照须检查计时精度和采样长度能否分辨预算。

`assess_performance(old_a, old_b, comparison, repeat=None, *, precision_ok)` 先比较旧版两批，再检查交替运行新旧版本的对照批次。传入原始运行列表，复测使用新的运行标识。各批每版每项至少五次，缺测、精度不足、旧版波动超限、初次超限待复测或两次结论冲突均为 `pending`。慢帧比例上限为增加 1 个百分点，其他指标上限为增加 10%。独立复测确认超限才记 `fail`。通过记 `pass`。结果中的 `batches` 保留原始值和交替顺序，`checks` 逐项列出波动、对照、复测和判定原因。
