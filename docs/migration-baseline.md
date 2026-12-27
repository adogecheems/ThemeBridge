# TB-54 主题 API 迁移采集

当前只演练版本 1。Adwaita 重构验收后，再冻结迁移前的提交、构建和主题。默认变体切换由 TB-77 单独验收。

## 轻量预演

在项目根目录使用[已构建的主题包](../tools/BUILD.md)和[视觉检查依赖](../tools/visual/README.md)。每次指定 `build/` 下的新目录。工具拒绝覆盖、符号链接路径和 `build/bundle/`。只测耗时可加 `--skip-visual`。

```sh
python3 tools/migration_baseline.py --output build/TB-54/smoke --repeat 2
```

| 范围 | 计时 | 截图 |
|---|---|---|
| 默认预演 | 标准和改名副本，青色强调色、浅色模式 | `standard`，浅色 1× |
| `--matrix` | Adwaita 和改名副本各三种变体、海港晨潮和涌浪、纸墨阅读，明暗两种模式 | `copies contrast fallback`，明暗 1× 和 2× |

每次只用一种系统强调色，可用 `--accent` 改选。每个变体显式指定。每次计时新建进程和临时 HOME，独立设置 XDG 目录、GSettings 键文件，禁用会话总线和自动同步。按顺序记录以下调用的实际经过时间，进程启动和结果核对均在计时外。

1. `core.import_theme` 首次导入整份个人主题。内置主题省略此项。
2. `core.prepare_theme` 解析内置资源路径或生成单套个人预览资源。**不含窗口启动、引擎加载和可见首帧**。测量首帧需另行记录从启动预览到窗口首次呈现的时间。
3. `DesktopIntegration.apply` 在临时目录配置 GTK、Qt 和桌面设置。核对选中主题、链接、同步关闭及预览和应用的关键 CSS、个人主题配置。
4. `DesktopIntegration.restore` 恢复原有设置，核对受管文件和链接已移除、导入文件仍在。

查看 `report.json` 中的 `samplesMs` 和 `medianMs`。报告记录提交、工作区状态、源码和构建摘要、系统和库版本、实际主题标识及截图命令。`themes/` 保存输入文件，`--matrix` 还保存 `bundle/`。采集前后提交、源码或构建发生变化，以及截图失败，均使本次采集失败。只使用退出码为零且 `status` 为 `ok` 的结果。

## 正式切换前后

重构验收后，在干净提交上重新构建，固定机器、负载、字体、渲染器、强调色和重复次数。下例第一条在版本 1 上运行，审核并保留整个目录后再切换。第二条在版本 2 及其配套构建和主题上运行，`--baseline` 指向上次输出根目录。

```sh
python3 tools/migration_baseline.py --output build/TB-54/before --matrix --repeat 5
python3 tools/migration_baseline.py --output build/TB-54/after --matrix --repeat 5 --baseline build/TB-54/before
```

`--baseline` 只将历史截图交给 [tools/check-visual.sh](../tools/check-visual.sh) 对照。查看 `visual/index.html` 和 `visual/results.json`，逐项复核状态、回退、差异像素和容差。TB-65 按相同变体、配色和操作分别分析两份报告的分次耗时与中位数。

**当前截图缺口**　常规 `adw` 是原生参考。其余五个框架采集隔离预览控件。扩展场景覆盖海港晨潮及故障恢复，未覆盖涌浪、纸墨和加载主题的 libadwaita。计时中的隔离应用仅核对配置与资源。正式验收还需结合 TB-72、TB-56 的实际控件采集，补齐六框架预览与隔离应用的明暗双缩放截图，核对高对比度优先、关闭动画和恢复结果。
