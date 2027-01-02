# 按需核实目标实例

[进程模块](../themebridge/processes.py)把 Linux 实例身份和受管插件来源交给[接管判定](takeover-diagnostics.md)。[常驻应用模块](../themebridge/resident.py)还可对当前会话中已注册的桌面应用核对 D-Bus 名称。只在用户请求时查询，不启动、重启或结束应用，不采集个人窗口。

## 调用顺序

1. 从已核对的部署记录取主题、变体和部署目录。会话标识由入口检查方提供，须能区分重新登录。不能确认会话就填 `None`，不能确认启动入口就填 `"unknown"`。父进程、映射和应用名称都不能证明入口。
2. 需要判断复用时，在用户打开应用前用 `launch_mark()` 记录对照。能确认之前的目标实例就同时提供其 PID 和启动刻度。升级或切换时可在操作前以原部署记录和原实例创建对照。对照只用于这次操作，不跨入口、会话或框架复用。直接检查运行中的进程可以省略对照，此时无法证明是新实例。
3. 打开后绑定目标。按 PID 调用 `bind_instance()`，或使用总线名称取得当前实例。每次绑定都会新建检查请求。只在绑定后为其采集配置、入口和其他证据，按同一请求交给 `check_instance()` 或 `check_registered()`。这些接口返回 `TakeoverReport`。桌面程序应在后台线程调用，显示结果前再次核对当前请求。切换或重新检查时丢弃旧请求，重新取证。

以下示例仅检查用户指定的进程，未提供的证据保持缺失。

```python
from themebridge.diagnostics import TakeoverTarget
from themebridge.processes import bind_instance, check_instance, launch_mark

base = TakeoverTarget(framework, entry, theme, variant, str(bundle), session)
before = launch_mark(base)
# 用户从同一入口打开应用，提供 PID 后才绑定实例。
target = bind_instance(base, pid)
report = check_instance(target, before=before)
```

对于当前登录会话中已注册的桌面应用，可将最后两行换成以下代码。总线查询只向总线自身发出，禁止自动激活。若界面已通过名称监听得到唯一所有者，可用 `owner=` 传入，以拒绝过期的点击。

```python
from dataclasses import replace
from themebridge.resident import check_registered, registered_instance

target = replace(base, instance=registered_instance(bus, name))
report = check_registered(bus, name, target, before=before)
```

若有同一请求的其他实测结果，用 `evidence=` 传入 `target.evidence(...)` 的序列。进程模块自行判定 `instance`，不接受外部指定的新旧结论。只有隔离验收环境才提供实窗和控件对照。日常检查缺少这些对照时，最多确认资源已加载。探针、预览与专用启动结果均不能证明普通入口生效。

## 逐项核实控件

在隔离实窗中，用 `target.control(控件名称, 效果标识, 结果, 说明)` 记录实际观察，再由 `report.component(控件名称, 效果标识)` 查询。名称应能在当前检查中唯一定位控件。例如，文件列表的 `row.selected` 通过，只说明该列表的选区通过。另一行、其他效果和先前窗口的观察不能补齐本次证据。

已配置和已加载分别说明入口文件和资源的核对进度。只有同一次普通入口启动的新实例、窗口变体和对应控件的交互证据齐全，才能判定实际受控。明确由应用绘制的内容标为应用自绘，超出引擎声明的效果标为能力缺失。证据矛盾、窗口不可测或缺少目标时保留无法确认。入口冲突和旧实例重开提示仍单独列出。

## 判断边界

- 实例身份是 PID 与启动时钟刻度的组合。按需读取本用户目标的 `stat` 和 `maps`，不读取环境、命令行或内存，不保存进程名、映射地址或无关文件名。用同一目录描述符核对映射读取前后的身份。权限不足、已退出、进程更换、部署文件在读取时被替换或无法确认框架时，丢弃该实例的结果。
- 进程启动刻度早于入口操作或与原实例相同表示驻留，晚于操作才判断为新实例，刻度重合且无原实例对照时无法区分。驻留本身不足以要求重启。仍映射已核实的旧插件，或同一旧实例实窗仍采用切换前的变体，且配置已核对时才提示保存工作后完全退出。新实例已确认的回退按冲突报告。
- 插件须有与目标部署文件设备号和 inode 相同的可执行映射。仅同名、混用新旧版本、来源不明或缺少插件时无法确认。只比较受管路径，不打开映射里的路径。插件映射不能证明窗口实际采用该样式。Quick 配色模块还需独立核实目标控件样式，Kirigami 另需核实平台插件。
- GTK 可以在读取后解除样式表映射。无论是否见到文件映射，仍需目标实例的样式来源证据。另行核对 GTK 3 的事件模块、GTK 4 和 libadwaita 的控件模块。仅发现 GIO 引导器时，控件模块的加载情况仍无法确认。libadwaita 标准变体保留原生绘制，按接管判定中的标准入口规则检查。
- 常驻应用列表只覆盖已注册并能关联桌面入口的名称。点击行才核对进程。关窗、托盘驻留、总线连接断开和进程退出是不同事件。总线所有者可能是后台服务，不能由此认定窗口归属。名称转交或进程变化后，旧结果失效。需要等待退出时仍使用已有的 `themebridge processes --pid PID --wait`，不会向应用发送信号。

## 复测

在临时用户目录和隔离 GSettings 中运行 `python3 -m unittest discover -s tests -p 'test_process*.py' -v`。模拟进程覆盖七个框架及身份变化。实窗测试另建临时目录、私有总线和 Xvfb，使用 GTK 4、libadwaita、Python GI、Cairo、XTest 和 Qt 6 Widgets。Qt 部分需已有本项目插件、C++ 编译器以及 Qt 6 Widgets 和 D-Bus 开发文件。跳过项须单列。

实窗测试核对 GTK 读完样式后无映射，Qt 保留托盘对象并关窗重开、按钮切回 Fusion 后原插件仍有映射、文件被替换、名称断开、进程权限受限及重新启动。Xvfb 未提供桌面托盘面板，仅验证托盘对象和进程驻留。这里没有验证日常入口继承或真实桌面托盘图标的显示效果。
