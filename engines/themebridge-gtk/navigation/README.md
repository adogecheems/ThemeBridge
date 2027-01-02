# 隔离 GTK 设置导航

宿主选择 GTK 3 或 GTK 4，初始化图形显示后，在创建窗口前调用 `gtk_navigation.install(contract)`。也可以为已组装的窗口调用一次 `gtk_navigation.attach(window, contract)`。两种入口都接受 TB-158 已求值的同一份版本 1 导航输入。主题导入和桌面部署各用自己的入口。

自动回放只对子进程指定本目录的 `PYTHONPATH`、`THEMEBRIDGE_GTK_API=3` 或 `4` 以及 `THEMEBRIDGE_NAVIGATION` 的 JSON。普通 GTK 4 和 libadwaita 都使用 4。Python 的 `sitecustomize` 在该进程挂接公开的 `realize` 信号，页面晚于主窗口创建时也可生效。禁用 Python site 的宿主需显式调用接口。

## 识别范围

接管纵排的 `sidebar`、`navigation-sidebar` 和横排的 `linked` 图文切换组。单凭 `linked` 无法区分导航和普通工具栏，其所在布局另须包含可识别的设置表单。组内的直接子项必须全是切换按钮，每项内的盒子按另一方向依次排列图像和文字。任意一项不匹配时整组沿用原样。动态替换已经接管的组内结构、无语义标记的自绘和原生二进制应用的加载另测。

尺寸、圆角、描边、选区和焦点线来自输入表。外距和内缩都计入组内边距，每项分配给真实按钮，由按钮处理点击和键盘操作。图文间隔由内容盒执行，行距由按钮组执行。小尺寸、换行和最小自然宽由当前字体的 Pango 布局参与计算。GTK 3 的导航标签取与 GTK 4 相同的分数字体度量，其余标签沿用各自的排版器配置。GTK 4 手势抓取时会保留按下标志，使用窗口的实际指针位置复核按下着色。切换输入设备只改变焦点线显示，控件仍接收原生事件。

输入版本、尺寸和颜色在注册样式及事件之前检查。遇到缺字段或无效值，返回 `False` 并输出版本和原因，保留原生分配。图文结构不匹配的候选组只给出该组的诊断。专项检查的 `fallback.json` 保留缺少状态色、缺少设置行高和自定义子项的诊断，同时核对普通切换按钮和独立工具栏的原间距。

GTK 3 和 GTK 4 在已接管的导航和表单内收到鼠标主键按下时收起键盘焦点线，保留真实焦点。返回主窗口后，原来的键盘提示不会留在入口按钮上。再次用 Tab 导航时恢复提示。窗口中无关的按钮仍遵循正常焦点规则。隔离测试同时核对实际点击、焦点归属和提示可见性。

## GTK 4 表头拖动

普通 GTK 4 和 libadwaita 通过同一个 GIO 入口加载[原生列宽适配器](../src/gtk4_columns.h)。模块识别当前受管主题、样式标志和有效布局资源，再观察 `GtkColumnView` 表头已有的 `GtkGestureDrag`。原生参照、系统高对比度、结构不符或缺少资源时沿用 GTK 的结果。上面的 Python 导航入口仅供单独诊断设置页。

GTK 4 把窗口坐标变换到表头时，整数位置可能略小于原值。引擎按按下时的实际分配、窗口中的相对位移和文字方向计算列宽，只在控件已开始调整且相差一个逻辑像素时修正。排序、列重排、最小宽度与抓手命中沿用 GTK。移除列、禁用调整或滚动后结束校正。取消手势时，若当前列宽仍为这次拖动的请求，就恢复原请求和展开偏好。

构建后运行 `python3 -B -m unittest discover -s tests -p test_gtk_columns.py -v`。独立的双栏窗口用 Python 隔离模式启动，核实原生库已映射，在同一窗口先记录系统主题的分配，再切换到受管主题。真实指针检查左右方向、1 倍及 2 倍显示、反向拖回、最小宽度、排序、禁用调整、取消及应用在拖动期间改宽。

## 隔离复验

在集成工作树根目录生成标准输入。复用综合工作区的临时用户、隔离总线、Xvfb 和真实 XTest 输入。可通过 `--workspace` 指定固定的综合样例源码目录。

```sh
mkdir -p build/TB-155
python3 -m tools.visual.navigation_profile tests/fixtures/navigation.tbtheme > build/TB-155/standard.json
python3 engines/themebridge-gtk/navigation/check.py gtk3 build/TB-155/standard.json build/TB-155/gtk3
python3 engines/themebridge-gtk/navigation/check.py gtk4 build/TB-155/standard.json build/TB-155/gtk4
python3 engines/themebridge-gtk/navigation/check.py libadwaita build/TB-155/standard.json build/TB-155/libadwaita
```

将布局单独导出，并在检查器末尾增加 `--settings build/TB-155/form.json`，可再验一次单行设置和页脚。

```sh
python3 -m tools.visual.navigation_profile tests/fixtures/settings.tbtheme --settings-layout > build/TB-155/form.json
```

`THEMEBRIDGE_SETTINGS_LAYOUT` 仅在导航引擎启用时生效，对应显式接口的可选参数 `settings`。引擎沿识别出的导航组向上查找有操作栏的表单容器，在其中识别 GTK 3 带标题和控件的框架、GTK 4 盒装列表、libadwaita 的操作行。设置项用整行的最小请求，允许分隔线和内容同占一行，多行内容保留自然高度。独立文字按钮按 `controlHeight` 请求高度，页脚同组之间按 `buttonSpacing` 排列。在 libadwaita 上检查 `AdwActionRow` 的头部和后缀容器类型与样式角色，内部层级变动时给出 GTK 版本与原因并跳过该分组。

检查器验证标准、只改横排间隔、同时改图标尺寸及内距与行高、外加宿主样式四种条件。宿主对照要求普通浏览按钮受影响，受管的四项分配、文字、图标和基线全部稳定。标准条件还采集悬停、按住、移出释放、点击、键盘焦点四边及回到鼠标的画面，核验文件选择器打开、取消、路径与回焦。输出目录内的 `controls.json` 保留控件原始读数，子目录保留窗口图和状态。

GTK 4 的原生圆角命中在右边和下边包含上界，上边界也可能出现悬停与释放不一致。引擎在窗口捕获阶段读取真实分配和命中对象，只对已识别按钮采用半开矩形。按下和释放落在同一项时提交 GTK 原生点击信号。四边内外相邻像素的真实输入、选中结果和释放后的原图见 `standard/edges.json` 和同名 PNG。独立窗口还统计了普通点击、按下移出释放、次键点击分别触发的次数。

普通设置页的侧栏按内容请求自然宽度。间隔增加时，宿主可同时增加侧栏宽度。使用固定宽度且有剩余空间的容器单独核对文字起点、行宽和命中范围。
