# ThemeBridge 变更记录

## 未发布

- “桌面集成”和 `status` 新增[主题诊断](README.md#检查主题是否生效)，可查看当前请求、引擎实际加载的风格和回退原因。高对比度覆盖单独说明。
- 主题库统一了单主题和多主题的卡片布局。预览使用中性背景，名称旁的小勾标示当前选择，描边指示键盘焦点。
- Adwaita 标准采用小圆角和淡选区，默认的标准增强突出工具栏与选中行，柔和改用淡彩和更大的控件。保留已有变体标识。
- GTK 和 Qt 统一了卡片选区、按钮悬停和阅读清单行高。Qt Quick 的默认窗口跟随应用字体。
- 引擎更名为 ThemeBridge GTK 和 ThemeBridge Qt。Qt Widgets 与 Quick 统一使用 `ThemeBridgeQt`。本次 Alpha 版本不迁移旧安装，已应用旧版的用户请先用原管理器[恢复桌面集成](README.md#应用和恢复)。
- 可用 `capabilities` 在应用前查询各框架的控件效果与回退。版本 1 主题可用 [drawingStyle](docs/theme-format.md#绘制风格和引擎能力) 指定绘制模板，旧主题继续可用。
- 内置 Adwaita 的标准、标准增强和柔和变体共用[一份主题文件](builtins/adwaita.tbtheme)。可复制后改名，按个人主题导入。
- 主题库、变体和外观页改用 GTK 4 与 libadwaita 控件生成预览。各框架仍可打开独立预览。
- 支持从独立的 `.tbtheme` 文件导入主题。导入后可先预览，确认应用才改变桌面设置。
