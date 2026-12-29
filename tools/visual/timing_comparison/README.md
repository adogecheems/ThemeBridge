# 同机交替对照与独立复测

先读[采集规程](../workspace/benchmark/README.md)和[性能预算](../../../docs/visual-roadmap.md#性能预算)。准备两个可信、预先构建好的本地项目目录。旧版可用独立源码副本，不依赖 Git 元数据。两个目录都要有 `build/bundle`，Qt 宿主须有与当前源码、编译器和可执行文件匹配的矩阵构建记录。停止并行构建、截图和其他采集。

## 用法

先在旧项目中用 `python3 -m tools.visual.workspace.benchmark --output build/old-time` 完成两批基线。另用 `--paint --output build/old-paint` 单独采应用帧，两种量法分别对照。从包含本命令的项目根目录运行，按实际位置修改路径。

```sh
old="$PWD/build/old-source"
new="$PWD"
baseline="$old/build/old-time"
out=build/time-v1
compare_workspace_timing() {
    python3 -m tools.visual.timing_comparison --old "$old" --new "$new" \
        --baseline "$baseline" --output "$out" "$@"
}
compare_workspace_timing
```

- 检查入口时，先改用单独的输出目录，再运行 `compare_workspace_timing --smoke`。每组仅交替一次，允许使用单次试跑基线或相同构建。只验证证据，不生成预算结论。
- 初测或复测中断后用 `compare_workspace_timing --resume`。失败时立即停止，保留日志和尝试目录。续跑重读已有成功记录，只从中断处补采。已有的成功记录不跳过复核，不能选取其中较快的尝试。
- 初测报告的 `needsRepeat` 列出需要复测的组合。排除干扰后运行一次 `compare_workspace_timing --repeat`，只对这些组合另采一批新旧交替数据。复测中两版构建和方法都要与初测一致。更换构建须另开目录。
- 离线复核用 `python3 -m tools.visual.timing_comparison --baseline "$baseline" --output "$out" --report`。保留原始基线和对照目录即可，无需两棵受测树。只读复算，并与保存的报告比较。
- 测绘制时，分别将 `baseline` 和 `out` 换成 `"$old/build/old-paint"` 和 `build/paint-v1`，重复上述步骤。选端、布局、变体、动作长度、倍率和批内次数均沿用各自基线。

## 核对与判定

旧版原始两批 A、B 每组各至少五次。每轮按框架、布局先运行旧版再运行新版，初测 C 和独立复测 D 各按基线次数执行。每次从相应项目调用原采集器，使用新临时用户、总线和 Xvfb。计时前核对计划，整批前后及续跑时复核机器、工具、样例、引擎源码、宿主与资源。部署适配器和引擎构建可因版本不同，两版要用相同的样例源码、宿主程序、共享数据和采集方法。计划只锁定实际文件，构建来源仍由维护者核对。

`plan.json` 保存基线摘要和两版指纹。`comparison/` 和 `repeat/` 下分别按 `old/`、`new/` 存放原始配对。两批的 `report.json` 独立封存，包含计划与收尾摘要、运行编号、时间、尝试序号、原文件摘要、各指标中位数及预算差异。每次复核从 `accepted.json` 找到成功退出的尝试，按原请求检查进程、活动样式和插件映射，从 `run.json` 重算。运行编号重复、时间重叠、对照乱序、缺少原始记录或环境变化均停止。

- `scopeStatus` 仅针对本批可测指标。未插桩时判断启动和内存，开启绘制计时后判断三个操作的应用帧间隔和重绘时长。若有操作未稳定、少于两帧或输入迟到至少一个刷新周期，该操作待验证。刷新周期来自本次实测的 XRandR 模式。逐项复核系统负载、调度误差和计时开销。
- `status` 覆盖全部预算指标。XDamage 只能观察首次和末次窗口更新，截图也无法证明绘制起止。两种量法都无法单独确认所有预算通过。旧版波动超限、精度不足、缺测及初测与复测矛盾均待验证。可测且旧版稳定的项目首次超限需复测，复测仍超限判失败。
- 退出码 0 表示试跑完成或所有指标通过，1 表示命令失败或记录不完整，2 表示待验证或参数错误，3 表示确认超限。试跑的 `status` 是 `smoke`。正式对照即使本批可测项均在预算内，仍会因切换精度不足返回 2。
