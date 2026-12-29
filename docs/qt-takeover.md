# Qt 普通入口的接管与恢复

[Qt 适配器](../themebridge/qt_adapter.py)生成登录文件变更，写入、记录和回滚交给[部署事务](../themebridge/integration.py)。预检不会编辑登录脚本、第三方配置或已运行的会话。按[接管证据约定](takeover-diagnostics.md)复查每个实际入口。

## 部署事务如何调用

1. 在锁内调用 `qt_adapter.preflight(bundle, config, env, previous=old, manager=manager_env)`。前两项为主题包和 XDG 配置目录的绝对路径对象。`env` 为调用方当前环境，`manager_env` 为核实过的用户服务环境，无法核实时传 `None`。两者仅用于识别已有设置。上次部署含 Qt 时传完整旧记录，首次接管传 `None`。
2. `QtLoginPlan.issues` 逐项给出框架、来源、键名和动作。来源有当前环境 `session`、原登录配置 `existing`、候选文件被覆盖 `login`、用户服务管理器 `manager` 和本地组件 `component`。动作有改选样式 `confirm`、前置路径 `prepend`、调整加载顺序 `late` 以及可选组件未装 `absent`。若 `needs_confirmation` 为真，界面应解释样式变化，让用户选择是否继续。退出确认后重新预检，变更超出确认范围时保留原配置。
3. 新记录使用 `qt_login=plan.path.name` 和 `qt_hidpi=True`。把 `plan.changes` 中的 `(path, before, after)` 逐项交给 `change_file`，或在统一文件计划中用 `qt_login.managed_login(config, state)` 取得 `(path, text)`。只执行一种写入方式。旧记录不含 `qt_login` 时按原模板核对，包括早期没有高分屏参数的版本。
4. 恢复时从旧记录重建路径及内容，仍与当前文件逐字节相符才移除。其他配置留在原处。恢复后按需重登，核对原样式、第三方路径和实际新实例。

预检在临时配置目录运行系统的 `30-systemd-environment-d-generator`，不执行用户脚本或解析生成结果为命令。只写一个受管文件，优先使用 `environment.d/99-themebridge.conf`。若后续文件使样式或搜索路径不符，则改用 `zz-themebridge.conf` 并复验。若仍被覆盖、受管路径被占用或无法核对来源，保留原配置并报错。不会通过任意文件名绕过检查。Qt 6 可先查 `QML2_IMPORT_PATH`，原值非空时和 `QML_IMPORT_PATH` 一起前置受管模块。保留已有路径、平台和手动缩放设置。

## 入口复查和会话限制

`qt_login.entry_evidence(target, env, after_login=True)` 核对已重登入口真实继承的设置。未知入口或未取得该入口环境时传 `None` 作为环境。不能把生成器输出、管理器环境、预览或专用启动结果当作其他入口的实测。Widgets 检查对应插件路径和样式，Quick 检查两种导入路径和控件样式，Kirigami 另查 Qt 6 的平台插件路径。加载及实际绘制仍须独立核对。

如果后续脚本又强制覆盖设置，登录文件无法保证该入口生效。记录受影响的框架与键名，保留其他配置，按未通过跟进。当前 GNOME 的 `SessionManager.Setenv` 仅限会话初始化阶段，运行中的 Shell、终端和已驻留应用不能据此刷新。普通 D-Bus 的 `UpdateActivationEnvironment` 无法读回原值或撤销新增键，不用它强制覆盖。

仅对之后由 systemd 用户管理器激活的服务，可用 `qt_login.activation_plan(bundle, scope, current)` 准备变更。`scope` 应绑定会话、用户总线及管理器实例，`current` 来自该管理器的 `Environment`。它只保留五个 Qt 相关键中有变化的项。调用 `plan.parameters(scope, current)` 返回 `UnsetAndSetEnvironment` 的两个字符串数组。使用前重新读取并核对，变更后读回验证。撤回时使用首次变更的计划和 `restore=True`，只撤回仍匹配的键。已改选、身份不明或作用域变化时不能套用旧计划。接口只准备参数，不主动访问总线。[部署事务](takeover-transaction.md#快速重新登录)负责保存原值、核对归属和恢复，不能据此认定菜单、终端或其他 D-Bus 激活已生效。

## 验证

在临时用户目录和隔离 GSettings 下执行 `python3 -m unittest discover -s tests -p 'test_qt*.py' -v`。有完整构建和 `qml6` 时，测试将原登录配置、后加载的 QtAdwaita 和会抢先的旧 QML 模块放在隔离目录。直接用登录生成器输出启动四个 Qt 检查程序，核对所选变体和回退原因。此测试只验证配置继承和程序加载，完整 GNOME 登录与真实应用窗口另行验收。
