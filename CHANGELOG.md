# ThemeBridge 变更记录

## 未发布

- 引擎更名为 ThemeBridge GTK 和 ThemeBridge Qt。Qt Widgets 与 Quick 统一使用 `ThemeBridgeQt`。本次 Alpha 版本不迁移旧安装，已应用旧版的用户请先用原管理器[恢复桌面集成](README.md#应用和恢复)。
- 内置 Adwaita 的标准、标准增强和柔和变体共用[一份主题文件](builtins/adwaita.tbtheme)。可复制后改名，按个人主题导入。
- 主题库、变体和外观页改用 GTK 4 与 libadwaita 控件生成预览。各框架仍可打开独立预览。
- 支持从独立的 `.tbtheme` 文件导入主题。导入后可先预览，确认应用才改变桌面设置。
