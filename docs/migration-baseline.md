# TB-54 主题 API 迁移采集

在相同环境对照两次采集，分别冻结各自的提交、构建和主题。默认变体切换由 TB-77 单独验收。

## 轻量预演

在项目根目录使用[已构建的主题包](../tools/BUILD.md)和[视觉检查依赖](../tools/visual/README.md)。每次指定 `build/` 下的新目录。工具拒绝覆盖、符号链接路径和 `build/bundle/`。只测耗时可加 `--skip-visual`。

```sh
python3 tools/migration_baseline.py --output build/TB-54/smoke --repeat 2
```

| 范围 | 计时 | 截图 |
|---|---|---|
| 默认预演 | 标准和改名副本，青色强调色、浅色模式 | `standard`，浅色 1× |
| `--matrix` | Adwaita 和改名副本各三种变体、海港晨潮和涌浪、纸墨阅读，明暗两种模式 | `copies contrast examples examples-contrast fallback`，各框架明暗 1× 和 2×，预览与隔离应用 |

每次只用一种系统强调色，可用 `--accent` 改选。每个变体显式指定。每次计时新建进程和临时 HOME，独立设置 XDG 目录、GSettings 键文件，隔离会话总线，配置同步启动项但不运行监听进程。按顺序记录以下调用的实际经过时间，进程启动和结果核对均在计时外。

1. `core.import_theme` 首次导入整份个人主题。内置主题省略此项。
2. `core.prepare_theme` 解析内置资源路径或生成单套个人预览资源。**不含窗口启动、引擎加载和可见首帧**。测量首帧需另行记录从启动预览到窗口首次呈现的时间。
3. `DesktopIntegration.apply` 在临时目录配置 GTK、Qt 和桌面设置。核对选中主题、链接、同步启动项及预览和应用的关键 CSS、个人主题配置。
4. `DesktopIntegration.restore` 恢复原有设置，核对受管文件和链接已移除、导入文件仍在。

查看 `report.json` 中的 `samplesMs` 和 `medianMs`。报告记录提交、工作区状态、源码和构建摘要、系统和库版本、实际主题标识及截图命令。`themes/` 保存输入文件，`--matrix` 还保存 `bundle/`。采集前后提交、源码或构建发生变化，以及截图失败，均使本次采集失败。只使用退出码为零且 `status` 为 `ok` 的结果。

## 正式切换前后

首次采集和对照时请保持框架范围相同。复核只有六个框架的历史基线时，使用 `--kirigami off` 构建。七框架对照需要包含 Kirigami 的新基线。

在干净提交上使用对应构建，固定机器、负载、字体、渲染器、强调色和重复次数。下例第一条在版本 1 上运行，审核并保留整个目录后再切换。第二条在版本 2 及其配套构建和主题上运行，`--baseline` 指向上次输出根目录。

```sh
python3 tools/migration_baseline.py --output build/TB-54/before --matrix --repeat 5
python3 tools/migration_baseline.py --output build/TB-54/after --matrix --repeat 5 --baseline build/TB-54/before
```

`--baseline` 只将历史截图交给 [tools/check-visual.sh](../tools/check-visual.sh) 对照。查看 `visual/index.html` 和 `visual/results.json`，逐项复核状态、回退、差异像素和容差。TB-65 按相同变体、配色和操作分别分析两份报告的分次耗时与中位数。

正式矩阵覆盖九个变体及其高对比度场景。每个场景都采集各框架的预览与隔离应用，恢复后核对配置，再测下一个场景。海港缺失配置的故障只在预览中注入，恢复配置后再次核对预览和应用。检查工具强制通道容差为零，逐像素检查同一环境下的迁移、预览与应用、改名副本及官方参考。跨框架的原生差异仍单独记录。

需要分组采集时，在同一份冻结构建上先执行 `--matrix --skip-visual` 保留主题、构建和计时，再按明暗与缩放拆成四组。每组都使用独立输出目录与隔离显示。下例为浅色 1×，切换后在相同命令中追加 `--baseline build/TB-54/before/light1`，输出改为 `build/TB-54/after/light1`。检查每组提交与计时报告一致，所有 `deployments` 记录都齐备，且无失败或缺图。

```sh
tools/check-visual.sh --output build/TB-54/before/light1 --accent teal --scheme light --scale 1 \
  --case copies contrast examples examples-contrast fallback --apply --tolerance 0
```
