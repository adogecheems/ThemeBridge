// SPDX-License-Identifier: GPL-3.0-or-later
// A stock Widgets UI. All content lives in memory and all styling comes from the plugin.
#include "../common/tokens.h"
#include "../common/navigation.h"
#include <QAction>
#include <QApplication>
#include <QButtonGroup>
#include <QCheckBox>
#include <QComboBox>
#include <QDebug>
#include <QDialogButtonBox>
#include <QFormLayout>
#include <QGroupBox>
#include <QStackedWidget>
#include <QHeaderView>
#include <QLabel>
#include <QLineEdit>
#include <QListWidget>
#include <QItemDelegate>
#include <QMdiArea>
#include <QMouseEvent>
#include <QMdiSubWindow>
#include <QPointer>
#include <QPainter>
#include <QPaintEngine>
#include <QPushButton>
#include <QScrollArea>
#include <QScrollBar>
#include <QStyleOption>
#include <QMainWindow>
#include <QMenuBar>
#include <QProgressBar>
#include <QSlider>
#include <QSpinBox>
#include <QSplitter>
#include <QStatusBar>
#include <QStyle>
#include <QStyledItemDelegate>
#include <QTabBar>
#include <QTableWidget>
#include <QToolBar>
#include <QTreeWidget>
#include <QVBoxLayout>
#include <QtTest/QTest>
#include <cstdlib>

static void check(bool ok, const QString &message)
{
    if (!ok) {
        qCritical().noquote() << message;
        std::exit(1);
    }
}

static void checkFormHeight()
{
    const QJsonObject base{{"version", 2}, {"buttonPaddingY", 4},
                           {"controlHeight", 34}, {"actionHeight", 54}};
    QFont body("Adwaita Sans", 11);
    using ThemeBridgeNavigation::formLayout;
    check(formLayout(base, body) == base, "常规字号改变了表单高度");
    body.setPointSize(16);
    const auto large = formLayout(base, body);
    check(large.value("controlHeight").toInt() == 40 && large.value("actionHeight").toInt() == 60,
          "96 DPI 下 16 磅正文的控件和行高不一致");
    check(formLayout(large, body) == large, "宽松表单重复增加高度");
    body.setPixelSize(27);
    check(formLayout(base, body).value("controlHeight").toInt() == 49, "像素字号取整错误");
    auto legacy = base;
    legacy.insert("version", 1);
    check(formLayout(legacy, body) == legacy, "旧版表单尺寸改变");
    auto missing = base;
    missing.remove("buttonPaddingY");
    check(formLayout(missing, body) == missing, "未知内距时覆盖宿主尺寸");
}

// 从样式实际提交给画笔的文字读取字重，控件本身仍须保留应用的字体。
static void checkFormText()
{
    struct Ink : QPaintEngine {
        Ink() : QPaintEngine(AllFeatures) {}
        int weight = -1;
        QImage label;
        QRectF box;
        bool begin(QPaintDevice *) override { return true; }
        bool end() override { return true; }
        Type type() const override { return User; }
        void updateState(const QPaintEngineState &) override {}
        void drawPath(const QPainterPath &) override {}
        // Qt 5 默认的两种多边形绘制会互相转交。这里只记录文字和位图。
        void drawPolygon(const QPointF *, int, PolygonDrawMode) override {}
        void drawPolygon(const QPoint *, int, PolygonDrawMode) override {}
        void drawPixmap(const QRectF &, const QPixmap &, const QRectF &) override {}
        void drawImage(const QRectF &rect, const QImage &image, const QRectF &, Qt::ImageConversionFlags) override
        {
            weight = painter()->font().weight();
            label = image;
            box = rect;
        }
        void drawTextItem(const QPointF &, const QTextItem &item) override { weight = item.font().weight(); }
    };
    struct Probe : QImage {
        Probe() : QImage(200, 60, QImage::Format_ARGB32_Premultiplied) {}
        mutable Ink ink;
        QPaintEngine *paintEngine() const override { return &ink; }
    } target;
    QPainter painter(&target);
    QPushButton action;
    QGroupBox group;
    QComboBox combo;
    const auto caption = QStringLiteral("HTTPS");
    for (bool managed : {false, true}) {
        auto prepare = [&](QWidget &widget, QStyleOption &option) {
            widget.setProperty("_themeBridgeSettingsControl", managed);
            option.initFrom(&widget);
            option.rect = target.rect();
            painter.setFont(widget.font());
            target.ink.weight = -1;
            target.ink.label = {};
        };
#ifdef CHECK_FORM_GLYPHS
        const bool unified = managed;
#else
        const bool unified = false;
#endif
        QStyleOptionButton button;
        prepare(action, button);
        button.text = caption;
        action.style()->drawControl(QStyle::CE_PushButton, &button, &painter, &action);
        check(target.ink.weight == (managed ? QFont::Bold : QFont::DemiBold), "动作按钮实际字重错误");
        check(!target.ink.label.isNull() == unified, "动作按钮绘制路径错误");
        button.text = "&Settings";
        target.ink.label = {};
        action.style()->drawControl(QStyle::CE_PushButton, &button, &painter, &action);
        check(target.ink.label.isNull(), "带助记符的按钮丢失原生绘制");
        QStyleOptionGroupBox title;
        prepare(group, title);
        title.text = caption;
        title.subControls = QStyle::SC_GroupBoxLabel;
        group.style()->drawComplexControl(QStyle::CC_GroupBox, &title, &painter, &group);
        check(target.ink.weight == (managed ? QFont::Bold : QFont::DemiBold), "分组标题实际字重错误");
        check(!target.ink.label.isNull() == unified, "分组标题绘制路径错误");
        QStyleOptionComboBox label;
        prepare(combo, label);
        label.currentText = caption;
        combo.style()->drawControl(QStyle::CE_ComboBoxLabel, &label, &painter, &combo);
        check(target.ink.weight == (managed ? QFont::Bold : combo.font().weight()), "非编辑下拉文字实际字重错误");
        check(!target.ink.label.isNull() == unified, "非编辑下拉文字绘制路径错误");
        if (unified) {
            const auto latin = target.ink.label;
            const auto left = target.ink.box;
            label.direction = Qt::RightToLeft;
            combo.style()->drawControl(QStyle::CE_ComboBoxLabel, &label, &painter, &combo);
            check(target.ink.label == latin && target.ink.box.right() == label.rect.width() - left.left(),
                  "右向布局改变了文字内容或没有镜像位置");
            label.currentText += QStringLiteral(" 网络设置");
            combo.style()->drawControl(QStyle::CE_ComboBoxLabel, &label, &painter, &combo);
            check(target.ink.label.width() > latin.width(), "混排中文回退丢失");
            target.ink.label = {};
            label.rect.setWidth(40);
            combo.style()->drawControl(QStyle::CE_ComboBoxLabel, &label, &painter, &combo);
            check(target.ink.label.isNull(), "空间不足未交回原生省略");
            prepare(combo, label);
            QPixmap icon(8, 8);
            icon.fill(Qt::blue);
            label.currentIcon = QIcon(icon);
            label.currentText = caption;
            combo.style()->drawControl(QStyle::CE_ComboBoxLabel, &label, &painter, &combo);
            check(target.ink.label.isNull(), "带图标的下拉框被纯文字绘制覆盖");
            label.currentIcon = {};
            auto font = combo.font();
            font.setItalic(true);
            combo.setFont(font);
            prepare(combo, label);
            combo.style()->drawControl(QStyle::CE_ComboBoxLabel, &label, &painter, &combo);
            check(target.ink.label.isNull(), "显式字体的下拉框被纯文字绘制覆盖");
            combo.setFont(QFont());
        }
        combo.setEditable(true);
        check(combo.lineEdit()->font().weight() == QFont::Normal, "改变了下拉编辑框的字重");
        combo.setEditable(false);
    }
}

static void checkFormControls(int width)
{
    // 直接验证接管后的控件，页面识别与布局由独立实窗回放核对。
    for (const auto direction : {Qt::LeftToRight, Qt::RightToLeft}) {
        QSpinBox box;
        box.setProperty("_themeBridgeSettingsControl", true);
        box.setLayoutDirection(direction);
        box.setRange(0, 100);
        box.show();
        const auto x = [direction](int logical) { return direction == Qt::RightToLeft ? 135 - logical : logical; };
        const int step = width ? width : 34;
        for (int height : {34, 44}) {
            box.resize(136, height);
            box.setValue(50);
            const auto image = box.grab().toImage();
            const int scale = qRound(image.devicePixelRatio());
            for (int start : {136 - 2 * step, 136 - step}) {
                for (int i = -1; i <= 2; ++i) {
                    for (int j = 0; j < scale; ++j) {
                        const auto pixel = image.pixelColor(x(start + i) * scale + j, height * scale / 4);
                        check((pixel == QColor("#33ee55")) == (i == 0 || i == 1), "步进分隔线位置、宽度或颜色错误");
                    }
                }
                for (int logical : {start - 1, start}) {
                    box.setValue(50);
                    QTest::mouseClick(&box, Qt::LeftButton, Qt::NoModifier, QPoint(x(logical), height / 2));
                    const int delta = logical < 136 - 2 * step ? 0 : logical < 136 - step ? -1 : 1;
                    check(box.value() == 50 + delta, "步进按钮与分隔线命中不一致");
                }
            }
        }
        box.setButtonSymbols(QAbstractSpinBox::NoButtons);
        box.setValue(50);
        QTest::mouseClick(&box, Qt::LeftButton, Qt::NoModifier, QPoint(x(120), 20));
        check(box.value() == 50, "隐藏按钮仍然命中");
    }

    QSlider slider(Qt::Horizontal);
    slider.setProperty("_themeBridgeSettingsControl", true);
    slider.setRange(0, 100);
    slider.setValue(50);
    slider.resize(120, 34);
    const auto image = slider.grab().toImage();
    const int scale = qRound(image.devicePixelRatio());
    const auto pixel = [&](int y) { return image.pixelColor(60 * scale, y * scale); };
    check(pixel(17) == QColor("#831c43"), "高对比度手柄未使用表单强调色上的文字色");
    check(pixel(6).green() > 200 && pixel(7).green() < 80 && pixel(5) == pixel(1)
          && pixel(29) == pixel(1), "高对比度手柄外沿或阴影错误");
    const auto originalKnob = [&] {
        auto center = [&] {
            return slider.grab().toImage().pixelColor(QPoint(slider.width() / 2, slider.height() / 2) * scale);
        };
        const auto managed = center();
        slider.setProperty("_themeBridgeSettingsControl", false);
        check(managed == center(), "特殊滑块手柄被普通表单样式接管");
        slider.setProperty("_themeBridgeSettingsControl", true);
    };
    slider.setEnabled(false);
    originalKnob();
    slider.setEnabled(true);
    slider.setTickPosition(QSlider::TicksAbove);
    originalKnob();
    slider.setTickPosition(QSlider::NoTicks);
    slider.setOrientation(Qt::Vertical);
    slider.resize(34, 120);
    originalKnob();
}

static QIcon icon(const QString &name)
{
    auto result = QIcon::fromTheme(name + "-symbolic", QIcon::fromTheme(name));
    check(!result.pixmap(16, 16).isNull(), "Missing icon: " + name);
    return result;
}

static void checkControls(const QPalette &palette, bool dark)
{
    QSlider slider(Qt::Horizontal);
    slider.setRange(0, 100);
    slider.setValue(50);
    check(slider.sizeHint().height() == 34, "Slider height");
    slider.resize(120, 34);
    QCheckBox toggle;
    toggle.setProperty("themeBridgeSwitch", true);
    toggle.resize(toggle.sizeHint());
    check(toggle.width() == 46 && toggle.height() >= 32, "Switch shadow clipped by size hint");
    QPushButton primary;
    primary.setDefault(true);
    primary.resize(80, 34);
    const auto pixel = [](const QImage &image, int x, int dy = 0) {
        const qreal scale = image.devicePixelRatio();
        return image.pixelColor(qRound(x * scale), image.height() / 2 + qRound(dy * scale));
    };
    // 从外部请求焦点框，开关两端呈半圆，列表仅在卡片外缘保留圆角。
    const auto outline = [](QWidget &target, QRect rect) {
        QStyleOptionFocusRect focus;
        focus.initFrom(&target);
        focus.state |= QStyle::State_HasFocus | QStyle::State_KeyboardFocusChange;
        focus.rect = rect;
        QImage image(rect.size(), QImage::Format_ARGB32_Premultiplied);
        image.fill(Qt::transparent);
        QPainter painter(&image);
        painter.translate(-rect.topLeft());
        target.style()->drawPrimitive(QStyle::PE_FrameFocusRect, &focus, &painter);
        painter.end();
        return image;
    };
    const auto ring = outline(toggle, QRect(0, 0, 52, 32));
    check(!qAlpha(ring.pixel(9, 0)) && qAlpha(ring.pixel(26, 0)) && qAlpha(ring.pixel(0, 16)),
          "开关焦点框未沿两端弧线绘制");
    QWidget window;
    QListWidget list(&window);
    list.setProperty("themeBridgeCard", true);
    list.viewport()->setAutoFillBackground(false);
    list.ensurePolished();
    list.viewport()->resize(160, 134);
    for (int i = 0; i < 3; ++i) {
        const auto row = outline(list, QRect(0, 45 * i, 160, 44));
        check(bool(qAlpha(row.pixel(1, 1))) == (i != 0)
              && bool(qAlpha(row.pixel(1, 42))) == (i != 2)
              && qAlpha(row.pixel(80, 0)) && qAlpha(row.pixel(80, 43))
              && qAlpha(row.pixel(0, 22)) && qAlpha(row.pixel(159, 22)),
              "卡片行焦点框未沿选区绘制");
    }
    const auto normal = slider.grab().toImage();
    const auto off = toggle.grab().toImage();
    check(pixel(normal, 100) == pixel(off, 36), "Slider and switch troughs differ");
    check(pixel(normal, 60) == pixel(off, 13)
          && (pixel(normal, 60) == Qt::white) != dark, "Incorrect resting knob");
    check(pixel(normal, 60, 12).lightness() < palette.window().color().lightness(),
          "Missing slider shadow");
    // Beyond the 26px track the same shadow should be visible on both controls.
    check(pixel(normal, 60, 13) == pixel(off, 13, 13)
          && pixel(off, 13, 13) != palette.window().color(), "Clipped switch shadow");
    // Sample the falloff against the light Adwaita window, allowing for
    // 8-bit rounding. At 2x the first pixel in each row is closer to the disc.
    if (!dark && (normal.devicePixelRatio() == 1 || normal.devicePixelRatio() == 2)) {
        const bool doubled = normal.devicePixelRatio() == 2;
        check(qAbs(pixel(normal, 60, 12).red() - (doubled ? 229 : 233)) <= 1
              && qAbs(pixel(normal, 60, 13).red() - (doubled ? 239 : 243)) <= 1
              && qAbs(pixel(normal, 60, 15).red() - (doubled ? 249 : 250)) <= 1,
              "Slider shadow differs from Adwaita");
    }
    for (int end : {0, 100}) {
        slider.setValue(end);
        const auto edge = slider.grab().toImage();
        check(pixel(edge, end ? 106 : 14, 12) == pixel(normal, 60, 12),
              "Slider shadow missing at endpoint");
        check(pixel(edge, end ? 119 : 0, -4) == palette.window().color(),
              "Slider knob touches widget edge");
    }
    slider.setValue(50);
    auto buttonFill = [&](QStyle::State extra) {
        QStyleOptionButton option;
        option.initFrom(&primary);
        option.features = QStyleOptionButton::DefaultButton;
        option.state = QStyle::State_Enabled | extra;
        QImage image(primary.size(), QImage::Format_ARGB32_Premultiplied);
        image.fill(Qt::transparent);
        QPainter painter(&image);
        primary.style()->drawControl(QStyle::CE_PushButton, &option, &painter, &primary);
        return pixel(image, 10);
    };
    const auto base = buttonFill(QStyle::State_None);
    check(buttonFill(QStyle::State_MouseOver).lightness() > base.lightness()
          && buttonFill(QStyle::State_MouseOver | QStyle::State_Sunken).lightness() < base.lightness(),
          "Default button should brighten on hover and darken on press");
    toggle.setChecked(true);
    check(pixel(normal, 20) == palette.highlight().color()
          && pixel(normal, 20) == pixel(toggle.grab().toImage(), 10), "Active track color");
    slider.setEnabled(false);
    toggle.setEnabled(false);
    primary.setEnabled(false);
    const auto faded = pixel(slider.grab().toImage(), 20);
    check(faded != pixel(normal, 20) && faded == pixel(toggle.grab().toImage(), 10)
          && faded == pixel(primary.grab().toImage(), 10), "Disabled accent layered twice");
}

// 分栏整窗检查覆盖右侧嵌套。这里补同级、左侧嵌套、反向布局、
// 工具栏里的标签和应用明确指定背景的情况。
static void checkLayers(QApplication &app, bool dark)
{
    for (bool nested : {false, true}) {
        QSplitter outer;
        auto columns = nested ? new QSplitter : &outer;
        if (nested) outer.addWidget(columns);
        auto first = new QListWidget;
        columns->addWidget(first);
        auto pane = new QWidget;
        auto layout = new QVBoxLayout(pane);
        auto tools = new QToolBar;
        auto tabs = new QTabBar;
        tabs->setExpanding(false);
        tabs->addTab("工作");
        tabs->setMinimumWidth(150);
        tools->addWidget(tabs);
        auto second = new QListWidget;
        auto status = new QStatusBar;
        status->setSizeGripEnabled(false);
        auto raised = new QToolBar;
        raised->setProperty("themeBridgeFlat", false);
        auto custom = new QToolBar;
        custom->setStyleSheet("background-color: #567812");
        for (auto strip : {tools, raised, custom}) strip->setFixedHeight(42);
        layout->addWidget(tools);
        layout->addWidget(second);
        layout->addWidget(status);
        layout->addWidget(raised);
        layout->addWidget(custom);
        columns->addWidget(pane);
        auto content = new QListWidget;
        auto palette = content->palette();
        palette.setColor(QPalette::Base, QColor("#123456"));
        content->setPalette(palette);
        outer.addWidget(content);
        outer.resize(800, 400);
        outer.show();
        for (auto direction : {Qt::LeftToRight, Qt::RightToLeft}) {
            outer.setLayoutDirection(direction);
            app.processEvents();
            const auto image = outer.grab().toImage();
            const auto pixel = [&](QWidget *w, QPoint point) {
                return image.pixelColor(w->mapTo(&outer, point) * image.devicePixelRatio());
            };
            const auto primary = QColor(dark ? "#2e2e32" : "#ebebed");
            const auto secondary = QColor(dark ? "#28282c" : "#f3f3f5");
            check(pixel(first, first->rect().center()) == primary, "主侧栏颜色错误");
            check(pixel(second, second->rect().center()) == secondary, "次侧栏颜色错误");
            check(pixel(status, status->rect().center()) == secondary, "状态栏遮盖次侧栏");
            check(pixel(tabs, tabs->rect().center()) == secondary, "内嵌标签遮盖工具栏");
            check(pixel(raised, raised->rect().center()) == app.palette().window().color(), "独立工具栏底色丢失");
            check(pixel(custom, custom->rect().center()) == QColor("#567812"), "工具栏样式表被覆盖");
            check(pixel(content, content->rect().center()) == QColor("#123456"), "应用列表底色被覆盖");
        }
    }
}

// Check geometry with the real event handlers. A painted icon must still
// coincide with the hit target, even after padding, mirroring and elision.
// 覆盖真实程序中常见的图标导航、页面栈、嵌套分栏和自定义内容。
static void checkAppWidgets(QApplication &app, bool dark)
{
    QWidget host;
    auto outer = new QVBoxLayout(&host);
    auto content = new QWidget;
    auto form = new QFormLayout(content);
    outer->addWidget(content);
    auto box = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Apply);
    outer->addWidget(box);
    check(outer->contentsMargins() == QMargins(24, 24, 24, 24) && outer->spacing() == 12,
          "窗口留白或布局间距错误");
    check(form->contentsMargins() == QMargins(12, 12, 12, 12)
          && form->verticalSpacing() == 12 && form->horizontalSpacing() == 12, "表单间距错误");
    check(box->layout()->spacing() == 6, "对话框按钮间距错误");
    outer->setSpacing(3);
    form->setContentsMargins(3, 2, 1, 0);
    host.ensurePolished();
    check(outer->spacing() == 3 && form->contentsMargins() == QMargins(3, 2, 1, 0), "覆盖了应用布局");

    const auto sidebar = QColor(dark ? "#2e2e32" : "#ebebed");
    QSplitter settings;
    auto icons = new QListWidget;
    icons->setViewMode(QListView::IconMode);
    icons->setFlow(QListView::TopToBottom);
    icons->setWrapping(false);
    icons->setMovement(QListView::Static);
    icons->setIconSize(QSize(32, 32));
    auto pages = new QStackedWidget;
    settings.addWidget(icons);
    settings.addWidget(pages);
    QPixmap custom(32, 32);
    custom.fill(Qt::transparent);
    QPainter pen(&custom);
    const auto original = QColor("#1991ff");
    pen.fillRect(4, 4, 24, 24, original);
    pen.end();
    for (auto text : {"行为", "下载", "连接"}) {
        new QListWidgetItem(QIcon(custom), text, icons);
        pages->addWidget(new QWidget);
    }
    settings.resize(450, 350);
    settings.show();
    settings.activateWindow();
    app.processEvents();
    check(icons->viewport()->palette().base().color() == sidebar && icons->frameWidth() == 6,
          "单列图标导航没有采用侧栏背景或留白");
    icons->setCurrentRow(0);
    icons->setFocus(Qt::TabFocusReason);
    QTest::keyClick(icons, Qt::Key_Down);
    app.processEvents();
    const auto area = icons->visualItemRect(icons->item(1));
    const auto screenshot = icons->viewport()->grab().toImage();
    const auto sample = [&](int x, int y) {
        return screenshot.pixelColor(QPoint(x, y) * screenshot.devicePixelRatio());
    };
    const int center = area.center().x();
    const auto ring = sample(center, area.top());
    check(icons->currentRow() == 1 && ring != sidebar && sample(center, area.top()+1) == ring
          && sample(center, area.top()+2) != ring && sample(area.left(), area.center().y()) == ring
          && sample(center, area.bottom()-2) == ring, "图标和文字未共用两像素焦点框");
    check(sample(center, area.top()+18) == original, "应用自带彩色图标被改色");
    QTest::mouseClick(icons->viewport(), Qt::LeftButton, Qt::NoModifier, icons->visualItemRect(icons->item(0)).center());
    check(icons->currentRow() == 0, "鼠标选择图标导航失效");

    QSplitter columns;
    auto stacked = new QSplitter(Qt::Vertical);
    columns.addWidget(stacked);
    auto tree = new QTreeWidget;
    tree->setHeaderHidden(true);
    tree->setRootIsDecorated(false);
    tree->setFrameShape(QFrame::NoFrame);
    tree->viewport()->setAutoFillBackground(false);
    auto node = new QTreeWidgetItem(tree, {"资料"});
    stacked->addWidget(tree);
    stacked->addWidget(new QLabel("预览"));
    auto table = new QTreeWidget;
    table->setColumnCount(2);
    table->setRootIsDecorated(false);
    table->setSelectionBehavior(QAbstractItemView::SelectRows);
    table->setAllColumnsShowFocus(false);
    for (int n = 0; n < 3; ++n) new QTreeWidgetItem(table, {"内容", "状态"});
    columns.addWidget(table);
    columns.resize(500, 240);
    columns.show();
    columns.activateWindow();
    app.processEvents();
    check(tree->visualItemRect(node).height() == 38 && tree->viewport()->palette().base().color() == sidebar
          && tree->viewport()->autoFillBackground(), "嵌套导航行高或底色错误");
    check(table->allColumnsShowFocus(), "整行选择只显示单元格焦点");
    table->style()->unpolish(table);
    tree->style()->unpolish(tree);
    check(!table->allColumnsShowFocus() && !tree->viewport()->autoFillBackground(), "卸载样式后未恢复控件");
}

// 分组导航包在分栏的子容器中，应用关闭时会先读出宽度，再卸载样式。
static void checkPanelWidth(QApplication &app, bool dark)
{
    QSplitter split;
    auto sidebar = new QWidget;
    auto column = new QVBoxLayout(sidebar);
    column->setContentsMargins(0, 0, 0, 0);
    auto panel = new QScrollArea;
    panel->setFrameShape(QFrame::NoFrame);
    panel->setWidgetResizable(true);
    panel->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    panel->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOn);
    auto content = new QWidget;
    content->setMinimumWidth(156);
    auto groups = new QVBoxLayout(content);
    groups->setContentsMargins(0, 0, 0, 0);
    QListWidget *first = nullptr;
    for (auto title : {"设备", "收藏"}) {
        auto section = new QWidget;
        auto layout = new QVBoxLayout(section);
        layout->setContentsMargins(0, 0, 0, 0);
        layout->addWidget(new QCheckBox(title));
        auto list = new QListWidget;
        list->setFrameShape(QFrame::NoFrame);
        list->addItems({"项目", "文档"});
        layout->addWidget(list);
        groups->addWidget(section);
        if (!first) first = list;
    }
    panel->setWidget(content);
    column->addWidget(panel);
    split.addWidget(sidebar);
    split.addWidget(new QWidget);
    split.resize(600, 460);
    split.show();
    split.setSizes({120, split.width() - split.handleWidth() - 120});
    app.processEvents();
    check(!panel->minimumWidth() && panel->width() == 120 && split.sizes().first() == 120,
          "分组导航改写了应用保存的分栏宽度");
    const auto fill = QColor(dark ? "#2e2e32" : "#ebebed");
    check(panel->palette().window().color() == fill && first->viewport()->palette().base().color() == fill,
          "窄分栏或分组导航的底色丢失");
    const auto row = first->visualItemRect(first->item(1)).center();
    check(split.childAt(first->viewport()->mapTo(&split, row)) == first->viewport(), "侧栏圆角遮挡列表");
    QTest::mouseClick(first->viewport(), Qt::LeftButton, Qt::NoModifier, row);
    check(first->currentRow() == 1 && first->item(1)->isSelected(), "分组导航点击未选中目标行");
    for (auto direction : {Qt::RightToLeft, Qt::LeftToRight}) {
        panel->setLayoutDirection(direction);
        app.processEvents();
        QStyleOptionViewItem item;
        item.initFrom(first);
        item.features = QStyleOptionViewItem::HasDisplay;
        item.rect = first->visualItemRect(first->item(1));
        auto text = first->style()->subElementRect(QStyle::SE_ItemViewItemText, &item, first);
        auto viewport = panel->viewport();
        text.translate(first->viewport()->mapTo(viewport, QPoint()));
        check(text.width() > 0 && viewport->rect().contains(text), "分组导航文字超出可见范围");
        const auto image = viewport->grab().toImage();
        const auto sample = [&](int x) {
            return image.pixelColor(QPoint(x, text.center().y()) * image.devicePixelRatio());
        };
        check(sample(2) == fill && sample(viewport->width() - 3) == fill
              && sample(7) != fill && sample(viewport->width() - 8) != fill, "窄分栏选区的两侧被裁切");
    }

    auto handle = split.handle(1);
    const auto start = handle->rect().center();
    const auto end = start + QPoint(24, 0);
    QTest::mousePress(handle, Qt::LeftButton, Qt::NoModifier, start);
    QMouseEvent move(QEvent::MouseMove, end, handle->mapToGlobal(end),
                     Qt::NoButton, Qt::LeftButton, Qt::NoModifier);
    QApplication::sendEvent(handle, &move);
    QTest::mouseRelease(handle, Qt::LeftButton, Qt::NoModifier, start);
    app.processEvents();
    check(panel->width() == 144, "用户无法拖动到所需宽度");
    const auto saved = split.saveState();
    split.setSizes({250, 300});
    check(split.restoreState(saved) && split.sizes().first() == 144, "重载分栏后丢失用户拖动的宽度");
    panel->setMinimumWidth(134);
    panel->setMaximumWidth(152);
    auto style = panel->style();
    style->unpolish(panel);
    style->polish(panel);
    app.processEvents();
    split.setSizes({110, split.width()});
    check(panel->minimumWidth() == 134 && panel->maximumWidth() == 152 && split.sizes().first() == 134,
          "重新应用样式后未保留应用的显式尺寸限制");
}

static void checkPageButtons(QApplication &app)
{
    QWidget host;
    auto layout = new QVBoxLayout(&host);
    auto pages = new QStackedWidget;
    auto row = new QHBoxLayout;
    layout->addWidget(pages);
    layout->addLayout(row);
    const auto image = icon("folder-open");
    const QString title = "设备与连接";
    QButtonGroup group;
    for (int i = 0; i < 3; ++i) {
        pages->addWidget(new QWidget);
        auto button = new QPushButton(image, title);
        group.addButton(button, i);
        row->addWidget(button);
        QObject::connect(button, &QPushButton::clicked, pages, [pages, i] { pages->setCurrentIndex(i); });
    }
    QToolBar toolbar;
    auto command = new QPushButton(image, title);
    toolbar.addWidget(command);
    QPushButton ordinary(image, title);
    auto page = group.button(1);
    host.show();
    for (auto direction : {Qt::LeftToRight, Qt::RightToLeft}) {
        host.setLayoutDirection(direction);
        app.processEvents();
        const int label = page->iconSize().width() + 6 + page->fontMetrics().size(Qt::TextShowMnemonic, title).width();
        check(page->sizeHint().width() == label + 2 * 12 && page->width() >= label + 2 * 12,
              "页面导航的图文与标签栏留白不符");
        check(command->sizeHint().width() == label + 2 * 17 && ordinary.sizeHint().width() == label + 2 * 17,
              "普通按钮或工具栏命令误用了页面导航留白");
        pages->setCurrentIndex(0);
        QTest::mouseClick(page, Qt::LeftButton, Qt::NoModifier,
                          QPoint(direction == Qt::LeftToRight ? 1 : page->width() - 2, page->height() / 2));
        check(pages->currentIndex() == 1, "页面按钮边缘未响应点击");
    }
}

static void checkGridBands(bool dark)
{
    // 委托把单元格全部涂成独立颜色，便于发现与网格的重叠或空隙。
    struct Cells : QStyledItemDelegate {
        const QColor fill = QColor("#843e77");
        void paint(QPainter *p, const QStyleOptionViewItem &item, const QModelIndex &) const override
        {
            p->fillRect(item.rect, fill);
        }
    } cells;
    QTableWidget table;
    table.setItemDelegate(&cells);
    table.horizontalHeader()->hide();
    table.verticalHeader()->hide();
    table.setHorizontalScrollMode(QAbstractItemView::ScrollPerPixel);
    table.setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
    table.resize(298, 178);
    table.show();
    QApplication::processEvents();
    const auto &standard = ThemeBridgeTokens::styles[0];
    const auto border = QColor::fromRgb((dark ? standard.dark : standard.light).border);
    const auto image = [&] {
        QApplication::processEvents();
        check(table.itemDelegate() == &cells, "应用委托被替换");
        return table.viewport()->grab().toImage();
    };
    const auto empty = image();
    check(empty.pixelColor(20, 20) == table.viewport()->palette().base().color(), "空表出现网格");
    table.setColumnCount(8);
    table.setRowCount(10);
    table.horizontalHeader()->setDefaultSectionSize(76);
    table.verticalHeader()->setDefaultSectionSize(34);
    table.setSpan(1, 1, 2, 2);
    for (auto direction : {Qt::LeftToRight, Qt::RightToLeft}) {
        table.setLayoutDirection(direction);
        QApplication::processEvents();
        table.horizontalScrollBar()->setValue(13);
        table.verticalScrollBar()->setValue(17);
        const auto shot = image();
        const int scale = qRound(shot.devicePixelRatio());
        const bool rtl = direction == Qt::RightToLeft;
        const int x = table.columnViewportPosition(1) + table.columnWidth(1) / 2;
        const int y = table.rowViewportPosition(1) + table.rowHeight(1) / 2;
        const auto edge = [&](int col) {
            return table.columnViewportPosition(col) + (rtl ? 0 : table.columnWidth(col) - 1);
        };
        const auto bottom = [&](int row) { return table.rowViewportPosition(row) + table.rowHeight(row) - 1; };
        check(table.horizontalScrollBar()->value() == 13 && table.verticalScrollBar()->value() == 17,
              "测试未发生预期的双向滚动");
        for (int offset = 0; offset < scale; ++offset) {
            check(shot.pixelColor(x * scale, bottom(1) * scale + offset) == cells.fill
                  && shot.pixelColor(edge(1) * scale + offset, y * scale) == cells.fill,
                  "网格穿过合并的单元格");
            for (int section : {0, 2}) {
                check(shot.pixelColor(x * scale, bottom(section) * scale + offset) == border,
                      "横向分隔带没有填满主题边框色");
                check(shot.pixelColor(edge(section) * scale + offset, y * scale) == border,
                      "纵向分隔带没有填满主题边框色");
            }
        }
        check(shot.pixelColor(x * scale, bottom(0) * scale - 1) == cells.fill
              && shot.pixelColor(x * scale, (bottom(0) + 1) * scale) == cells.fill,
              "分隔带越过单元格边缘");
        table.setShowGrid(false);
        check(image().pixelColor(x * scale, bottom(0) * scale) == cells.fill, "关闭网格后仍有分隔线");
        table.setShowGrid(true);
        table.setGridStyle(Qt::DotLine);
        const auto dotted = image();
        check(table.gridStyle() == Qt::DotLine
              && dotted.pixelColor(x * scale, bottom(0) * scale) != border, "点线被替换为主题实线");
        table.setGridStyle(Qt::SolidLine);
        table.setStyleSheet("QTableView { gridline-color: #3cab65; }");
        check(image().pixelColor(x * scale, bottom(0) * scale) == QColor("#3cab65"), "应用网格色被覆盖");
        table.setStyleSheet({});
    }
    table.clearSpans();
    table.setViewport(new QWidget);
    table.horizontalHeader()->moveSection(0, 7);
    table.hideColumn(7);
    table.hideRow(8);
    QApplication::processEvents();
    table.horizontalScrollBar()->setValue(table.horizontalScrollBar()->maximum());
    table.verticalScrollBar()->setValue(table.verticalScrollBar()->maximum());
    const auto tail = image();
    const int scale = qRound(tail.devicePixelRatio());
    const int edge = table.columnViewportPosition(0);
    const int bottom = table.rowViewportPosition(9) + table.rowHeight(9) - 1;
    check(edge == 0 && bottom == table.viewport()->height() - 1, "移动并隐藏表头后没有滚动到末格");
    for (int offset = 0; offset < scale; ++offset)
        check(tail.pixelColor(edge * scale + offset, (bottom - 4) * scale) == border
              && tail.pixelColor((edge + 4) * scale, bottom * scale + offset) == border,
              "替换视口后末格边缘缺少网格线");
}

static void checkDetails(QApplication &app, bool dark)
{
    const auto palette = app.palette();
    checkControls(palette, dark);
    checkLayers(app, dark);
    checkAppWidgets(app, dark);
    checkPanelWidth(app, dark);
    checkPageButtons(app);
    check(palette.dark().color().lightness() < 116, "Dark headings lost contrast");
    QPushButton brief("应用"), full("新建文件夹");
    check(brief.sizeHint().width() < full.sizeHint().width()
          && brief.sizeHint().height() == full.sizeHint().height(), "Button label padding");
    QProgressBar meter;
    meter.setTextVisible(false);
    check(meter.sizeHint().height() == 8, "Horizontal unlabeled meter is too tall");
    meter.setOrientation(Qt::Vertical);
    check(meter.sizeHint().width() == 8, "Vertical unlabeled meter is too wide");

    QWidget host;
    auto layout = new QVBoxLayout(&host);
    QTreeWidget legacy;
    QItemDelegate delegate;
    legacy.setItemDelegate(&delegate);
    legacy.addTopLevelItem(new QTreeWidgetItem(QStringList{"Legacy"}));
    layout->addWidget(&legacy);
    QLineEdit field, custom;
    auto customColors = custom.palette();
    customColors.setColor(QPalette::Highlight, QColor("#247266"));
    custom.setPalette(customColors);
    layout->addWidget(&field);
    layout->addWidget(&custom);
    QTreeWidget view;
    view.setHeaderLabels({"A", "B", "C"});
    view.header()->setStretchLastSection(false);
    view.setRootIsDecorated(false);
    view.setSelectionBehavior(QAbstractItemView::SelectRows);
    view.setHorizontalScrollMode(QAbstractItemView::ScrollPerPixel);
    auto row = new QTreeWidgetItem(QStringList{"A very long label that needs elision", "2", "3"});
    row->setCheckState(0, Qt::Unchecked);
    row->setFlags(row->flags() | Qt::ItemIsEditable);
    view.addTopLevelItem(row);
    layout->addWidget(&view);
    host.resize(350, 300);
    host.show();
    app.processEvents();
    check(legacy.itemDelegate() == &delegate, "表格的应用委托被替换");
    // test-widgets.sh 固定标准变体和粉色 #d56199。表格按 mix.selected 混入 25%，
    // 正文按 30% 预乘叠色。分别在浅色 #ffffff 和深色 #1d1d20 上核对实际颜色。
    const auto cell = legacy.palette().color(QPalette::Active, QPalette::Highlight);
    const auto text = field.palette().color(QPalette::Active, QPalette::Highlight);
    check(cell == QColor(dark ? "#4b2e3e" : "#f5d8e6"), "表格选中色异常 " + cell.name());
    check(text == QColor(dark ? "#543144" : "#f3d0e1"), "正文选区色异常 " + text.name());
    check(custom.palette().highlight() == customColors.highlight(), "Explicit selection changed");
    for (auto direction : {Qt::LeftToRight, Qt::RightToLeft}) {
        view.setLayoutDirection(direction);
        view.setColumnWidth(0, 110);
        view.setColumnWidth(1, 28);
        view.setColumnWidth(2, 420);
        view.horizontalScrollBar()->setValue(0);
        app.processEvents();
        auto index = view.model()->index(0, 0);
        QStyleOptionViewItem opt;
        opt.initFrom(&view);
        opt.widget = &view;
        opt.index = index;
        opt.rect = view.visualRect(index);
        opt.features = QStyleOptionViewItem::HasCheckIndicator | QStyleOptionViewItem::HasDisplay;
        opt.text = row->text(0);
        const auto box = view.style()->subElementRect(QStyle::SE_ItemViewItemCheckIndicator, &opt, &view);
        check(!box.isEmpty() && opt.rect.contains(box), "Checkmark outside cell");
        const auto prior = row->checkState(0);
        QTest::mouseClick(view.viewport(), Qt::LeftButton, Qt::NoModifier, box.center());
        check(row->checkState(0) != prior, "Mirrored checkbox missed");
        view.editItem(row);
        app.processEvents();
        QLineEdit *editor = nullptr;
        for (auto candidate : view.viewport()->findChildren<QLineEdit *>())
            if (candidate->isVisible()) editor = candidate;
        check(editor && opt.rect.contains(direction == Qt::LeftToRight
                    ? editor->geometry().topLeft() : editor->geometry().topRight()), "Inline editor outside cell");
        QTest::keyClick(editor, Qt::Key_Escape);
        view.horizontalScrollBar()->setValue(view.horizontalScrollBar()->maximum());
        check(!view.grab().isNull() && row->text(0) == opt.text, "Scrolled long label changed");
    }

    QMdiArea area;
    area.resize(520, 280);
    auto child = area.addSubWindow(new QLabel("Document"), Qt::SubWindow | Qt::WindowTitleHint
        | Qt::WindowSystemMenuHint | Qt::WindowMinMaxButtonsHint | Qt::WindowCloseButtonHint);
    child->setWindowTitle(QString("Document ").repeated(28));
    child->resize(340, 170);
    child->show();
    area.show();
    app.processEvents();
    const auto workspace = area.background().color();
    check(dark ? workspace.lightness() < 80 : workspace.lightness() > 175,
          "Incorrect MDI workspace");
    QMdiArea customArea;
    customArea.setBackground(QColor("#475566"));
    customArea.ensurePolished();
    check(customArea.background().color() == QColor("#475566"), "Custom workspace changed");
    auto style = child->style();
    QStyleOptionTitleBar title;
    title.initFrom(child);
    title.titleBarFlags = child->windowFlags();
    title.titleBarState = child->windowState();
    title.rect.setHeight(style->pixelMetric(QStyle::PM_TitleBarHeight, &title, child));
    const auto clickTitle = [&](QStyle::SubControl sc) {
        const auto button = style->subControlRect(QStyle::CC_TitleBar, &title, sc, child);
        check(!button.isEmpty() && title.rect.contains(button.center()), "MDI caption geometry");
        // Several offscreen windows overlap. Send the hover event to the
        // document itself, as QMdiSubWindow caches its hovered subcontrol.
        QMouseEvent move(QEvent::MouseMove, button.center(), child->mapToGlobal(button.center()),
                         Qt::NoButton, Qt::NoButton, Qt::NoModifier);
        QApplication::sendEvent(child, &move);
        QTest::mouseClick(child, Qt::LeftButton, Qt::NoModifier, button.center());
        app.processEvents();
    };
    clickTitle(QStyle::SC_TitleBarMaxButton);
    check(child->isMaximized(), "MDI maximize missed");
    child->showNormal();
    app.processEvents();
    QPointer<QMdiSubWindow> guard(child);
    clickTitle(QStyle::SC_TitleBarCloseButton);
    check(!guard || !guard->isVisible(), "MDI close missed");
}

int main(int argc, char **argv)
{
    const bool form = argc == 3 && QByteArray(argv[1]) == "--form";
    const int width = form ? QByteArray(argv[2]).toInt() : 0;
    if (form) {
        auto layout = QJsonDocument::fromJson(qgetenv("THEMEBRIDGE_SETTINGS_LAYOUT")).object();
        auto paint = layout["paint"].toObject();
        paint["border"] = "#33ee55";
        paint["onAccent"] = "#831c43";
        layout["paint"] = paint;
        if (!width) layout.remove("spinStepWidth");
        else if (width != 33) layout["spinStepWidth"] = width;
        qputenv("THEMEBRIDGE_SETTINGS_LAYOUT", QJsonDocument(layout).toJson(QJsonDocument::Compact));
    }
    QApplication app(argc, argv);
    check(argc == 3 && app.platformName() == "offscreen", "Use test-widgets.sh");
    checkFormHeight();
    check(!app.style()->objectName().compare("ThemeBridgeQt", Qt::CaseInsensitive),
          "Wrong style: " + app.style()->objectName());
    if (form) {
        if (width == 33) checkFormText();
        checkFormControls(width);
        return 0;
    }
    const bool dark = QString(argv[1]) == "dark";
    check((app.palette().window().color().lightness() < 128) == dark, "Incorrect scheme");

    QMainWindow window;
    window.setWindowTitle("文件中心");
    window.resize(940, 566);
    auto files = window.menuBar()->addMenu("文件(&F)");
    auto edit = window.menuBar()->addMenu("编辑(&E)");
    auto view = window.menuBar()->addMenu("查看(&V)");
    auto help = window.menuBar()->addMenu("帮助(&H)");
    help->addAction(icon("help-about"), "关于文件中心(&A)");

    auto toolbar = window.addToolBar("文件");
    toolbar->setMovable(false);
    auto create = files->addAction(icon("folder-new"), "新建文件夹(&N)");
    auto createKey = create->icon().cacheKey();
    toolbar->addAction(create);
    toolbar->addAction(files->addAction(icon("document-open"), "打开(&O)"));
    toolbar->addSeparator();
    toolbar->addAction(edit->addAction(icon("edit-copy"), "复制(&C)"));
    toolbar->addAction(edit->addAction(icon("edit-delete"), "移到回收站(&D)"));
    toolbar->addSeparator();
    toolbar->addAction(view->addAction(icon("view-refresh"), "刷新(&R)"));
    auto spacer = new QWidget;
    spacer->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Preferred);
    toolbar->addWidget(spacer);
    auto search = new QLineEdit;
    search->setPlaceholderText("搜索文档");
    search->setMinimumWidth(220);
    auto searchAction = search->addAction(icon("edit-find"), QLineEdit::LeadingPosition);
    auto searchKey = searchAction->icon().cacheKey();
    toolbar->addWidget(search);
    edit->addSeparator();
    auto find = edit->addAction(icon("edit-find"), "查找(&F)");
    find->setShortcut(QKeySequence("Ctrl+F"));
    QObject::connect(find, &QAction::triggered, search, [search] { search->setFocus(); });
    auto scope = new QComboBox;
    scope->addItems({"所有类型", "文本文档", "电子表格", "图片"});
    toolbar->addWidget(scope);

    auto body = new QWidget;
    window.setCentralWidget(body);
    auto layout = new QVBoxLayout(body);
    auto splitter = new QSplitter(Qt::Horizontal);
    layout->addWidget(splitter);
    auto nav = new QListWidget;
    nav->setSelectionMode(QAbstractItemView::SingleSelection);
    for (const auto &entry : QStringList{"user-home 个人空间", "document-open-recent 最近使用",
             "starred 星标", "folder-documents 文档", "folder-pictures 图片", "folder-videos 视频",
             "folder-music 音乐", "folder-download 下载", "folder-publicshare 共享", "user-trash 回收站"}) {
        auto parts = entry.split(' ');
        new QListWidgetItem(icon(parts[0]), parts[1], nav);
    }
    nav->setCurrentRow(3);
    splitter->addWidget(nav);

    auto page = new QWidget;
    splitter->addWidget(page);
    splitter->setSizes({180, 740});
    auto content = new QVBoxLayout(page);
    content->setContentsMargins(0, 0, 0, 0);
    auto tabs = new QTabBar;
    tabs->setExpanding(false);
    tabs->addTab(icon("view-list"), "全部文件");
    tabs->addTab(icon("folder-remote"), "云端文件");
    tabs->addTab(icon("folder"), "离线可用");
    content->addWidget(tabs);

    auto table = new QTreeWidget;
    table->setRootIsDecorated(false);
    table->setHeaderLabels({"名称", "修改时间", "类型", "大小"});
    table->header()->setStretchLastSection(false);
    table->header()->setSectionResizeMode(0, QHeaderView::Stretch);
    table->setColumnWidth(1, 174);
    table->setColumnWidth(2, 116);
    table->setColumnWidth(3, 96);
    const QStringList rows{
        "项目简报.pdf 12月26日 15:32 PDF 1.8MB", "展览策划.odt 12月26日 14:05 文本文档 128KB",
        "宣传海报.png 12月26日 11:36 图片 3.1MB", "场地预算.ods 12月25日 17:10 电子表格 96KB",
        "嘉宾名单.ods 12月25日 16:25 电子表格 42KB", "活动流程.odt 12月25日 10:12 文本文档 84KB",
        "展厅平面图.pdf 12月24日 16:08 PDF 5.6MB", "参观指南.pdf 12月24日 15:42 PDF 720KB",
        "展品目录.ods 12月24日 14:15 电子表格 256KB", "邀请函.png 12月24日 13:26 图片 2.9MB",
        "场地照片.jpg 12月23日 12:40 图片 4.5MB", "日程安排.odt 12月23日 09:16 文本文档 64KB",
        "志愿者排班.ods 12月22日 15:45 电子表格 48KB", "设计规范.pdf 12月22日 11:20 PDF 2.8MB",
        "交通指南.pdf 12月21日 09:47 PDF 840KB", "会议记录.odt 12月20日 12:00 文本文档 57KB"
    };
    for (const auto &row : rows) {
        const auto parts = row.split(' ');
        auto item = new QTreeWidgetItem(table, {parts[0], parts[1] + "  " + parts[2], parts[3],
                                               parts[4].chopped(2) + " " + parts[4].right(2)});
        const auto type = parts[3];
        item->setIcon(0, icon(type == "图片" ? "image-x-generic" : type == "电子表格"
                             ? "x-office-spreadsheet" : type == "PDF" ? "text-x-generic" : "x-office-document"));
    }
    table->setSortingEnabled(true);
    table->sortItems(1, Qt::DescendingOrder);
    table->setCurrentItem(table->topLevelItem(2));
    content->addWidget(table);
    auto progress = new QProgressBar;
    progress->setTextVisible(false);
    progress->setValue(75);
    auto footer = new QHBoxLayout;
    footer->addWidget(new QLabel("同步进度"));
    footer->addWidget(progress, 1);
    footer->addWidget(new QLabel("75%"));
    content->addLayout(footer);
    window.statusBar()->showMessage(QString("文档中有 %1 个文件").arg(rows.size()));
    window.statusBar()->addPermanentWidget(new QLabel("已同步 12 个文件"));

    window.show();
    window.activateWindow();
    QTest::qWait(60);
    if (auto focus = app.focusWidget()) focus->clearFocus();
    const auto shot = window.grab();
    check(shot.save(QString::fromLocal8Bit(argv[2])), "Screenshot failed");

    // Old builds can render the very same fixture with these extra checks off.
    if (qEnvironmentVariableIntValue("CHECK_EXTENSIONS")) {
        check(nav->viewport()->palette().base() != app.palette().base(),
              "Plain splitter navigation did not receive a sidebar background");
        check(table->header()->height() >= 32, "Compact table header");
        check(table->frameWidth() > 1, "Missing table card inset");
        // The icon-only button uses a dark Adwaita SVG. It needs visible ink
        // in both schemes, without modifying the underlying QAction.
        const auto image = toolbar->widgetForAction(create)->grab().toImage();
        int visible = 0;
        for (int y = 0; y < image.height(); ++y)
            for (int x = 0; x < image.width(); ++x) {
                const QColor pixel = image.pixelColor(x, y);
                if (pixel.alpha() > 127 && (dark ? pixel.lightness() > 150 : pixel.lightness() < 105))
                    ++visible;
            }
        check(visible >= 10, "Low contrast toolbar symbol");
    }

    // Exercise normal input after the capture so keyboard focus outlines do
    // not depend on the test sequence.
    check(create->icon().cacheKey() == createKey && searchAction->icon().cacheKey() == searchKey,
          "Theme replaced a source icon");
    check(QKeySequence::mnemonic(files->title()) == QKeySequence("Alt+F"), "Mnemonic lost");
    table->setFocus();
    QTest::keyClick(table, Qt::Key_F, Qt::ControlModifier);
    check(search->hasFocus(), "Ctrl+F did not activate the search field");
    auto header = table->header();
    auto first = table->topLevelItem(0);
    QTest::mouseClick(header->viewport(), Qt::LeftButton, Qt::NoModifier,
                      QPoint(header->sectionViewportPosition(1) + 20, header->height() / 2));
    check(header->sortIndicatorOrder() == Qt::AscendingOrder
          && first == table->topLevelItem(table->topLevelItemCount()-1), "Header sorting failed");
    QTest::mouseClick(nav->viewport(), Qt::LeftButton, Qt::NoModifier, nav->visualItemRect(nav->item(1)).center());
    check(nav->currentRow() == 1 && nav->selectedItems().size() == 1, "Navigation click missed");
    QTest::mouseClick(tabs, Qt::LeftButton, Qt::NoModifier, tabs->tabRect(2).center());
    check(tabs->currentIndex() == 2, "Tab click missed");

    // A multi-select list beside a spreadsheet is a data pane, even in
    // the same splitter position. Neither part should be restyled as navigation.
    QSplitter editor;
    auto records = new QListWidget;
    records->setSelectionMode(QAbstractItemView::ExtendedSelection);
    editor.addWidget(records);
    auto grid = new QTableWidget(3, 2);
    editor.addWidget(grid);
    editor.show();
    app.processEvents();
    check(records->viewport()->palette().base() == app.palette().base(),
          "A multi-select list looks like navigation");
    check(grid->showGrid() && grid->frameWidth() <= 1, "Grid editor acquired card margins");
    if (qEnvironmentVariableIntValue("CHECK_EXTENSIONS")) {
        checkDetails(app, dark);
        checkGridBands(dark);
        QTableWidget tableRows(2, 2);
        tableRows.setHorizontalHeaderLabels({"名称", "状态"});
        tableRows.setSelectionBehavior(QAbstractItemView::SelectRows);
        tableRows.verticalHeader()->hide();
        tableRows.setShowGrid(false);
        tableRows.show();
        app.processEvents();
        const int span = ThemeBridgeVisual::controlHeight;
        check(tableRows.horizontalHeader()->height() >= span, "表头小于紧凑控件");
        check(tableRows.rowHeight(0) == span, "隐藏纵表头后默认行高错误");
        check(tableRows.indexAt(QPoint(2, span - 1)).row() == 0
              && tableRows.indexAt(QPoint(2, span)).row() == 1, "相邻行命中边界有误");
        tableRows.setShowGrid(true);
        app.processEvents();
        // 可视框扣去网格线，最后一像素仍属于当前行。用实际鼠标事件核对。
        const auto firstCell = tableRows.visualRect(tableRows.model()->index(0, 0));
        check(firstCell.height() + 1 == span && tableRows.rowHeight(0) == span, "网格线改变了行步距");
        for (int y : {span - 1, span}) {
            QTest::mouseClick(tableRows.viewport(), Qt::LeftButton, Qt::NoModifier, QPoint(2, y));
            check(tableRows.currentRow() == y / span, "网格线附近的选中行错位");
        }
        tableRows.setRowHeight(0, span + 11);
        tableRows.setShowGrid(false);
        app.processEvents();
        check(tableRows.rowHeight(0) == span + 11, "关闭网格后丢失应用指定的行高");
    }
    qInfo().nospace() << "PASS Qt " << qVersion() << " " << argv[1] << " " << shot.size()
                      << " icons, mnemonic, Ctrl+F, sort, selection, tab, grid";
}
